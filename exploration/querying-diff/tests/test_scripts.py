"""The scripts' main() with fakes of the services: arguments, files, failures, exit status."""

import sys
from types import SimpleNamespace

import pandas as pd
import pytest

import agent.llm
import eval_config
from bench.diff import edits
from conftest import script
from eval_config import AgentConfig
from fakes import ScriptedLLM, final_answer


class FakeClient:
    """The parts of an OpenAI client that diffgen and the probes use."""

    def __init__(self, texts, up=True):
        self.texts = texts
        self.up = up
        self.responses = self
        self.models = self

    def create(self, model, input, temperature):
        if not self.up:
            raise ConnectionError("down")
        return SimpleNamespace(output_text=self.texts(input[-1]["content"]))

    def with_options(self, **options):
        return self

    def list(self):
        if not self.up:
            raise ConnectionError("down")


def fake_setup(name="Test KG"):
    return SimpleNamespace(name=name, agent=AgentConfig(), sparql_endpoint="http://kg", model_id="local")


@pytest.fixture
def diffgen(monkeypatch, tmp_path, trees):
    module = script("diffgen")
    monkeypatch.setattr(eval_config, "get_config", lambda *a: fake_setup())
    monkeypatch.setattr(module, "open_manman", lambda *a: SimpleNamespace(guidance_man=None))
    monkeypatch.setattr(module, "choose", lambda guidance, seed, k: trees[seed % len(trees)])
    monkeypatch.setattr(module, "queries_path", lambda name: tmp_path / f"diff_queries_{name}.csv")
    module.client = FakeClient(lambda prompt: f"please {len(prompt)}")

    class FakeLLM:
        def __init__(self, config):
            self.client, self.model = module.client, "gen-model"

    monkeypatch.setattr(agent.llm, "AgentLLM", FakeLLM)
    return module


def run_main(module, monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", [module.__name__, *args])
    module.main()


def test_diffgen_extends_the_queries_file(diffgen, monkeypatch, tmp_path):
    args = ["--n_examples", "2", "--workers", "2", "--generator_agent", "0"]
    run_main(diffgen, monkeypatch, *args, "--ops", "add", "remove")
    path = tmp_path / "diff_queries_Test KG.csv"
    first = path.read_text()
    table = pd.read_csv(path)
    assert set(table["op"]) == {"add", "remove"} and len(table) == 21 * 2 * 2
    assert set(table.loc[table["generator"] == "llm", "generator_model"]) == {"gen-model"}
    run_main(diffgen, monkeypatch, *args)
    assert path.read_text().startswith(first)
    table = pd.read_csv(path)
    assert (table["op"] == "mixed").sum() == 8 * 2 * 2
    # the file is valid input of the runs
    from bench.diff.queries import load_queries

    assert len(load_queries(path)) == len(table)


def test_diffgen_failures(diffgen, monkeypatch, tmp_path):
    texts = iter(["   "] * 3 + ["fine"] * 1000)
    diffgen.client.texts = lambda prompt: next(texts)
    monkeypatch.setattr("bench.diff.phrasing.time.sleep", lambda s: None)
    with pytest.raises(SystemExit, match="1 edits are not phrased"):
        run_main(diffgen, monkeypatch, "--n_examples", "1", "--ops", "add", "--generator_agent", "0")
    path = tmp_path / "diff_queries_Test KG.csv"
    table = pd.read_csv(path)
    assert (table["generator"] == "templated").sum() == 12 and (table["generator"] == "llm").sum() == 11
    # a second start phrases the missing one
    run_main(diffgen, monkeypatch, "--n_examples", "1", "--ops", "add", "--generator_agent", "0")
    assert len(pd.read_csv(path)) == 24
    # a down server stops the run
    path.unlink()
    diffgen.client.up = False
    with pytest.raises(SystemExit, match="LLM server down"):
        run_main(diffgen, monkeypatch, "--n_examples", "1", "--ops", "add", "--generator_agent", "0")
    with pytest.raises(SystemExit):
        run_main(diffgen, monkeypatch, "--workers", "0")


def test_diff_eval_runs_and_resumes(manman, full, monkeypatch, tmp_path):
    module = script("diff-eval-agent")
    queries = tmp_path / "q.csv"
    from bench.diff.queries import QueryFile, query_row
    from bench.diff.edits import Sample
    from bench.diff.phrasing import templated_text

    samples = [Sample(0, 2, 1, edits.add_edit(full, 2, 1)), Sample(0, 3, 1, edits.remove_edit(full, 3, 1, 0))]
    QueryFile(queries).add([query_row(s, "templated", templated_text(s.edit), "") for s in samples])
    monkeypatch.setattr(eval_config, "get_config", lambda *a: fake_setup())
    monkeypatch.setattr(module, "queries_path", lambda name: queries)
    monkeypatch.setattr(module, "RESULTS", tmp_path)
    manman.llm = ScriptedLLM([], fallback=final_answer("nothing to do"))
    manman.agent_llm = SimpleNamespace(model="/gguf/Agent 1.gguf", client=FakeClient(None))
    monkeypatch.setattr(module, "open_manman", lambda *a: manman)
    run_main(module, monkeypatch, "--workers", "2")
    results = pd.read_csv(tmp_path / "diff_results_Test_KG_agent_gguf_Agent_1.gguf.csv")
    assert sorted(results["row_id"]) == sorted(s["row_id"] for s in pd.read_csv(queries).to_dict("records"))
    assert set(results["done_reason"]) == {"completed"} and set(results["agent_model"]) == {"/gguf/Agent 1.gguf"}
    assert (tmp_path / "diff_history_Test_KG_agent_gguf_Agent_1.gguf.jsonl").read_text().count("\n") == 2
    # a second start has nothing left
    manman.llm = ScriptedLLM([])
    run_main(module, monkeypatch)


def test_qald_eval_runs(manman, monkeypatch, tmp_path):
    import json

    from bench.qald import scoring as qald_scoring

    module = script("qald-eval")
    onto = manman.ontology_manager.onto

    def local(endpoint, query, timeout):
        return json.loads(onto.query("ASK {}").serialize(format="json")) if "ASK" in query else {
            "head": {"vars": ["x"]}, "results": {"bindings": []}}

    monkeypatch.setattr(qald_scoring, "sparql_json", local)
    monkeypatch.setattr(eval_config, "get_config", lambda *a: fake_setup("DBpedia"))
    monkeypatch.setattr(module, "RESULTS", tmp_path)
    manman.db_config.sparql_endpoint = "http://kg"
    manman.ontology_manager.config.multimodal_config = manman.config.multimodal_config
    manman.llm = ScriptedLLM([], fallback=final_answer("I cannot answer that."))
    manman.agent_llm = SimpleNamespace(model="agent-model", client=FakeClient(None))
    monkeypatch.setattr(module, "open_manman", lambda *a: manman)
    run_main(module, monkeypatch, "--system", "agent", "--n_samples", "3", "--workers", "3")
    results = pd.read_csv(tmp_path / "qald_results_test_agent_agent-model.csv")
    assert len(results) == 3 and set(results["system"]) == {"agent"}
    assert (results["f1_dataset"].notna()).all() and set(results["answer_stated"]) == {False}
    with pytest.raises(SystemExit):
        run_main(module, monkeypatch, "--timeout", "0")
