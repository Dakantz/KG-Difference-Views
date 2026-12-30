"""Phrasing of the edits (bench/diff/phrasing.py): template, generator prompt, LLM calls."""

import hashlib
import json
from types import SimpleNamespace

import pytest

from bench.diff import edits
from bench.diff import phrasing

# sha256 of the json.dumps(..., sort_keys=True) of the generator messages of commit d7f0836
# (before mixed edits; the UniProt add/remove queries were phrased with it) and of f38ca5b
PURE_MESSAGES_SHA256 = "c8615f39e9c7524d2e8543f80c226390973084ff4786314aec992a32127101d6"
MIXED_MESSAGES_SHA256 = "7e29459c62f5e21981255ee3d09d76e3a711a44c82a79948754c9f92ad5d096e"


def sha256(messages: list[dict]) -> str:
    return hashlib.sha256(json.dumps(messages, sort_keys=True).encode()).hexdigest()


def test_templated_text(full):
    assert (
        phrasing.templated_text(edits.add_edit(full, 2, 2))
        == "extend the query so that the ship 1 has a commander with a new person,"
        " and a new ship 2 has a homeport with the country"
    )
    text = phrasing.templated_text(edits.remove_edit(full, 2, 1, 0))
    assert text.startswith("remove the ") and text.endswith("where the ship 1 has a homeport with the country")
    edit = edits.mixed_edit(full, 3, 2, 0)
    texts = {
        ("remove", "add"): "remove the person, where the ship 1 has a commander with the person, and extend the query"
        " so that a new ship 2 has a homeport with the country",
        ("add", "remove"): "extend the query so that a new ship 2 has a homeport with the country, and remove the"
        " person, where the ship 1 has a commander with the person",
    }
    assert phrasing.templated_text(edit) == texts[tuple(edit.step_ops)]


def test_edit_prompt(full):
    edit = edits.mixed_edit(full, 3, 2, 0)
    change = json.loads(phrasing.edit_prompt(edit))["change"]
    assert change["operation"] == "mixed" and [s["operation"] for s in change["steps"]] == edit.step_ops
    assert change["steps"][edit.step_ops.index("add")] == {
        "operation": "add",
        "entity": "ship 2",
        "relation": {"entity": "ship 2", "relation": "homeport", "target": "country"},
    }
    prompt = json.loads(phrasing.edit_prompt(edits.add_edit(full, 2, 1)))
    assert prompt == {
        "current_query": {
            "entities": ["ship 1", "country"],
            "relations": [{"entity": "ship 1", "relation": "homeport", "target": "country"}],
        },
        "change": {
            "operation": "add",
            "entities": ["person"],
            "relations": [{"entity": "ship 1", "relation": "commander", "target": "person"}],
        },
    }


def test_add_and_remove_keep_the_prompt_without_mixed_edits(full):
    assert sha256(phrasing.PURE_MESSAGES) == PURE_MESSAGES_SHA256
    assert sha256(phrasing.MIXED_MESSAGES) == MIXED_MESSAGES_SHA256
    for edit in (edits.add_edit(full, 2, 1), edits.remove_edit(full, 3, 1, 0)):
        messages = phrasing.generator_messages(edit)
        assert messages[:-1] == phrasing.PURE_MESSAGES
        assert "mixed" not in json.dumps(messages)
    mixed = phrasing.generator_messages(edits.mixed_edit(full, 3, 2, 0))
    assert mixed[:-1] == phrasing.MIXED_MESSAGES
    assert mixed[-1] == {"role": "user", "content": phrasing.edit_prompt(edits.mixed_edit(full, 3, 2, 0))}


class FakeResponses:
    def __init__(self, texts):
        self.texts = list(texts)
        self.calls = []

    def create(self, **request):
        self.calls.append(request)
        return SimpleNamespace(output_text=self.texts.pop(0))


def test_phrase(full, monkeypatch):
    monkeypatch.setattr(phrasing.time, "sleep", lambda s: None)
    responses = FakeResponses(["<think>hm</think>  ", '<think>ok</think> "add the person" '])
    client = SimpleNamespace(responses=responses)
    edit = edits.add_edit(full, 2, 1)
    assert phrasing.phrase(client, "m", edit, 0.3) == "add the person"
    assert len(responses.calls) == 2
    assert responses.calls[0] == {"model": "m", "input": phrasing.generator_messages(edit), "temperature": 0.3}
    with pytest.raises(RuntimeError, match="no text"):
        phrasing.phrase(SimpleNamespace(responses=FakeResponses(["", "", ""])), "m", edit, 0.3)
