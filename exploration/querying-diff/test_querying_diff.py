"""Offline tests of the benchmarks (fakes of backend/tests, no services).

    cd exploration/querying-diff && ../../backend/.venv/bin/python -m pytest -q
"""

import importlib.util
import json
import os
import sys
from pathlib import Path

BACKEND_TESTS = Path(__file__).resolve().parents[2] / "backend" / "tests"
os.environ["ONSET_CONFIG"] = str(BACKEND_TESTS / "data" / "config.json")
sys.path[:0] = [str(Path(__file__).parent), str(BACKEND_TESTS)]

import bench_common
import diff_ops
import diffgen
import networkx as nx
import pytest
import qald_common
from agent.session import AgentSession
from assistant.assistant_model import EnrichedEntitiesRelations as ERL
from assistant.assistant_model import EnrichedEntity, EnrichedRelation, QueryGraph, SubjectSubQuery
from eval_config import AgentConfig
from fakes import FakeManMan, ResponseDone, ScriptedLLM, dbo, final_answer, function_call


def script(name: str):
    path = Path(__file__).parent / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def manman():
    man = FakeManMan()

    def build(session_id):
        config = AgentConfig(max_steps=8, constraint_tools=False)
        return AgentSession(session_id, man.llm, man.ontology_manager, man.guidance_man, config)

    man.build_agent_session = build
    return man


@pytest.fixture
def full(manman):
    """ship 1 -homeport-> country, ship 1 -commander-> person, ship 2 -homeport-> country"""
    subject, link = manman.guidance_man.subject, manman.guidance_man.link

    def entity(identifier, cls):
        return EnrichedEntity(identifier=identifier, type=cls.lower(), subject=subject(cls))

    def relation(source, name, target):
        return EnrichedRelation(entity=source, relation=name, target=target, link=link(name))

    return ERL(
        entities=[entity("ship 1", "Ship"), entity("country", "Country"), entity("person", "Person"), entity("ship 2", "Ship")],
        relations=[
            relation("ship 1", "homeport", "country"),
            relation("ship 1", "commander", "person"),
            relation("ship 2", "homeport", "country"),
        ],
    )


CLASSES = {"Ship": ["homeport", "commander"], "Country": ["capital"], "Person": ["birthPlace"], "City": ["country"]}


def random_tree(manman, seed: int, n: int) -> ERL:
    """A tree grown one node + link at a time, like choose_graph, with repeated classes."""
    import numpy as np

    subject, link = manman.guidance_man.subject, manman.guidance_man.link
    rs = np.random.RandomState(seed)
    names = list(CLASSES)
    entities, relations, counts = [], [], {}
    for i in range(n):
        cls = names[rs.randint(len(names))]
        counts[cls] = counts.get(cls, 0) + 1
        identifier = f"{cls.lower()} {counts[cls]}"
        entities.append(EnrichedEntity(identifier=identifier, type=cls.lower(), subject=subject(cls)))
        if i:
            other = entities[rs.randint(i)]
            prop = CLASSES[cls][rs.randint(len(CLASSES[cls]))]
            source, target = (identifier, other.identifier) if rs.rand() < 0.5 else (other.identifier, identifier)
            relations.append(EnrichedRelation(entity=source, relation=prop, target=target, link=link(prop)))
    return ERL(entities=entities, relations=relations)


@pytest.fixture
def trees(manman):
    return [random_tree(manman, seed, 10) for seed in range(40)]


def as_result(erl: ERL, ids: dict) -> ERL:
    """``erl`` as the agent's graph would come back (identifiers are graph ids)."""
    return ERL(
        entities=[e.model_copy(update={"identifier": ids[e.identifier]}) for e in erl.entities],
        relations=[r.model_copy(update={"entity": ids[r.entity], "target": ids[r.target]}) for r in erl.relations],
    )


def test_pure_edits_are_nested_and_sized(full):
    for op in ("add", "remove"):
        steps = []
        for k_diff in (1, 2):
            k_query = 2 if op == "add" else 4
            edit = diff_ops.make_edit(op, full, k_query, k_diff, seed=0)
            sign = 1 if op == "add" else -1
            assert len(edit.start.entities) == k_query
            assert len(edit.target.entities) == k_query + sign * k_diff
            assert len(edit.target.relations) == len(edit.target.entities) - 1
            assert edit.steps[: len(steps)] == steps
            steps = edit.steps
    assert diff_ops.add_edit(full, 3, 2) is None
    assert diff_ops.remove_edit(full, 2, 2, 0) is None


def test_mixed_edits(trees):
    filled = set()
    for seed, full in enumerate(trees):
        for k_query in diff_ops.K_QUERY:
            for k_diff in diff_ops.K_DIFF:
                edit = diff_ops.make_edit("mixed", full, k_query, k_diff, seed)
                if k_diff == 1:
                    assert edit is None
                if edit is None:
                    continue
                filled.add((k_query, k_diff))
                assert edit == diff_ops.make_edit("mixed", full, k_query, k_diff, seed), "not reproducible"
                n_add = edit.step_ops.count("add")
                assert len(edit.steps) == k_diff and 0 < n_add < k_diff
                assert edit.start == diff_ops.prefix(full, k_query)
                assert len(edit.target.entities) == k_query + 2 * n_add - k_diff
                start_ids = [e.identifier for e in edit.start.entities]
                target_ids = [e.identifier for e in edit.target.entities]
                for (node, rel), op in zip(edit.steps, edit.step_ops):
                    if op == "add":
                        # the next sampled nodes, in order, on nodes that stay
                        assert node not in start_ids and node in target_ids
                        assert {rel.entity, rel.target} <= set(target_ids)
                    else:
                        assert node in start_ids and node not in target_ids
                added = [n for (n, _), op in zip(edit.steps, edit.step_ops) if op == "add"]
                assert added == [e.identifier for e in full.entities[k_query : k_query + n_add]]
                # both are trees
                for g in (edit.start, edit.target):
                    known = {e.identifier for e in g.entities}
                    graph = nx.Graph([(r.entity, r.target) for r in g.relations])
                    graph.add_nodes_from(known)
                    assert nx.is_tree(graph) and set(graph) == known
                assert set(start_ids) & set(target_ids)
    # every condition with k_diff >= 2 is reached, k_query = 2 too
    assert filled == {(q, d) for q in diff_ops.K_QUERY for d in (2, 3)}
    orders = {tuple(diff_ops.mixed_order(q, 3, s)) for s in range(50) for q in (3, 5)}
    assert len(orders) == 6
    assert all(o.count("remove") == 1 for o in (diff_ops.mixed_order(2, 3, s) for s in range(50)))


def test_mixed_skips_cancelling_steps(manman):
    """Removing a node and adding one of the same class at the same place changes nothing."""
    subject, link = manman.guidance_man.subject, manman.guidance_man.link
    entity = lambda i, c: EnrichedEntity(identifier=i, type=c.lower(), subject=subject(c))
    full = ERL(
        entities=[entity("country", "Country"), entity("ship 1", "Ship"), entity("ship 2", "Ship"), entity("ship 3", "Ship")],
        relations=[EnrichedRelation(entity=f"ship {i}", relation="homeport", target="country", link=link("homeport")) for i in (1, 2, 3)],
    )
    assert all(diff_ops.make_edit("mixed", full, 3, 2, seed) is None for seed in range(20))


def test_edit_graph_ids(trees, full):
    for seed, tree in enumerate(trees + [full]):
        for op, k_query, k_diff in diff_ops.conditions():
            edit = diff_ops.make_edit(op, tree, k_query, k_diff, seed)
            if edit is None:
                continue
            ids = bench_common.edit_graph_ids(edit.start, edit.target)
            if op == "mixed":
                assert set(ids) == {e.identifier for e in edit.start.entities + edit.target.entities}
                assert list(ids.values())[: k_query] == list(bench_common.graph_ids(edit.start).values())
            else:
                # the ids the add/remove runs were made with
                larger = edit.start if len(edit.start.entities) >= len(edit.target.entities) else edit.target
                assert ids == bench_common.graph_ids(larger)


def test_templated_text(full):
    assert (
        diff_ops.templated_text(diff_ops.add_edit(full, 2, 2))
        == "extend the query so that the ship 1 has a commander with a new person, and a new ship 2 has a homeport with the country"
    )
    text = diff_ops.templated_text(diff_ops.remove_edit(full, 2, 1, 0))
    assert text.startswith("remove the ") and text.endswith("where the ship 1 has a homeport with the country")
    edit = diff_ops.mixed_edit(full, 3, 2, 0)
    texts = {
        ("remove", "add"): "remove the person, where the ship 1 has a commander with the person, and extend the query"
        " so that a new ship 2 has a homeport with the country",
        ("add", "remove"): "extend the query so that a new ship 2 has a homeport with the country, and remove the"
        " person, where the ship 1 has a commander with the person",
    }
    assert diff_ops.templated_text(edit) == texts[tuple(edit.step_ops)]
    prompt = json.loads(diff_ops.edit_prompt(edit))["change"]
    assert prompt["operation"] == "mixed" and [s["operation"] for s in prompt["steps"]] == edit.step_ops
    assert prompt["steps"][edit.step_ops.index("add")] == {
        "operation": "add", "entity": "ship 2", "relation": {"entity": "ship 2", "relation": "homeport", "target": "country"}}


@pytest.mark.parametrize(
    "op,k_query,k_diff,seed",
    [("add", 2, 1, 0), ("add", 2, 2, 0), ("remove", 4, 2, 0), ("remove", 2, 1, 0), ("mixed", 3, 2, 0), ("mixed", 3, 3, 0),
     ("mixed", 2, 2, 0), ("mixed", 5, 3, 1)],
)
def test_scores_of_target_and_noop(full, manman, op, k_query, k_diff, seed):
    norm = manman.ontology_manager.to_prefix
    tree = full if k_query + k_diff <= 4 else random_tree(manman, seed, 10)
    edit = diff_ops.make_edit(op, tree, k_query, k_diff, seed)
    assert edit is not None
    ids = bench_common.edit_graph_ids(edit.start, edit.target)
    # new nodes get other ids than the target's
    added = [n for (n, _), o in zip(edit.steps, edit.step_ops) if o == "add"]
    renamed = {**ids, **{n: f"x_{i}" for i, n in enumerate(added)}}
    perfect = diff_ops.score_edit(edit.start, edit.target, as_result(edit.target, renamed), norm)
    for metric in ("edit_f1", "exact", "preserved", "normed_ged", "f1_score", "f1_score_rel", "changed"):
        assert perfect[metric] == 1, metric
    noop = diff_ops.score_edit(edit.start, edit.target, as_result(edit.start, ids), norm)
    assert noop["edit_f1"] == noop["exact"] == noop["changed"] == 0 and noop["preserved"] == 1
    assert noop["normed_ged"] == pytest.approx(noop["noop_normed_ged"])
    assert noop["f1_score"] == pytest.approx(noop["noop_f1_score"])
    assert noop["f1_score_rel"] == pytest.approx(noop["noop_f1_score_rel"])


def test_rebuilt_node_costs_edit_f1_but_not_the_graph(full, manman):
    """Removing and re-adding a node to be kept reaches the target, but not by the asked edit."""
    edit = diff_ops.add_edit(full, 2, 1)
    ids = {**bench_common.graph_ids(full), "country": "country_9"}
    scores = diff_ops.score_edit(edit.start, edit.target, as_result(edit.target, ids), manman.ontology_manager.to_prefix)
    assert scores["exact"] == 1 and scores["edit_recall"] == 1
    assert scores["edit_f1"] < 1 and scores["preserved"] == pytest.approx(1 / 3)


def test_agent_run_end_to_end(full, manman, tmp_path):
    evaluate = script("diff-eval-agent").evaluate
    edit = diff_ops.add_edit(full, 2, 1)
    row = next(iter(diffgen.rows_for(0, 2, 1, edit, {"templated": diff_ops.templated_text(edit)})))

    def add_link(history):
        out = [json.loads(m["output"]) for m in history if m.get("type") == "function_call_output"]
        return [ResponseDone(output=[function_call("c2", "add_link", from_id="ship_1", to_id=out[-1]["id"], uri=dbo("commander"))])]

    manman.llm = ScriptedLLM(
        [[ResponseDone(output=[function_call("c1", "add_subject", uri=dbo("Person"))], usage={"total_tokens": 7})], add_link, final_answer("done")]
    )
    result, history = evaluate(row, manman, {"cfg_name": "DBpedia"})
    assert result["exact"] == result["edit_f1"] == result["preserved"] == 1
    assert result["done_reason"] == "completed" and result["n_tool_calls"] == 2 and result["n_total_tokens"] == 7
    # the model saw the base graph
    assert '"ship_1"' in manman.llm.calls[0][1]["content"]

    # rows are resumed by id, failing ones are left for the next start
    out = tmp_path / "r.csv"
    calls = []

    def run(r):
        calls.append(r["row_id"])
        if r["row_id"] == "b" and calls.count("b") == 1:
            raise RuntimeError("down")
        return {"row_id": r["row_id"], "x": 1}, [{"role": "user"}]

    rows = [{"row_id": "a"}, {"row_id": "b"}]
    assert bench_common.run_rows(rows, run, out, tmp_path / "h.jsonl") == 1
    assert bench_common.run_rows(rows, run, out, tmp_path / "h.jsonl") == 0
    assert calls == ["a", "b", "b"]


def test_sample_fills_every_condition(full):
    edits = list(diffgen.sample(lambda seed, k: full, n_examples=1, max_seeds=3, ops=["add", "remove"]))
    # 4 nodes: add on 2 (1, 2) and 3 (1), remove from 2 (1) and 3 (1, 2)
    assert {(e.op, q, d) for _, q, d, e in edits} == {
        ("add", 2, 1), ("add", 2, 2), ("add", 3, 1), ("remove", 2, 1), ("remove", 3, 1), ("remove", 3, 2)
    }
    assert len(edits) == 6
    assert len(diff_ops.conditions()) == 21 + 8


def test_ops_are_sampled_independently(trees):
    """Sampling mixed edits as well leaves the add and remove edits of every seed as they were."""
    choose = lambda seed, k: trees[seed % len(trees)]
    key = lambda item: (item[0], item[1], item[2], item[3].op, item[3].start, item[3].target, item[3].steps)
    pure = [key(i) for i in diffgen.sample(choose, 4, 60, ops=["add", "remove"])]
    every = [key(i) for i in diffgen.sample(choose, 4, 60)]
    assert sorted(map(repr, pure)) == sorted(map(repr, [k for k in every if k[3] != "mixed"]))
    mixed = [k for k in every if k[3] == "mixed"]
    assert sorted(map(repr, mixed)) == sorted(map(repr, (key(i) for i in diffgen.sample(choose, 4, 60, ops=["mixed"]))))
    assert len(mixed) == 8 * 4


def test_query_file_keeps_existing_rows(full, tmp_path):
    path = tmp_path / "q.csv"
    queries = diffgen.QueryFile(path)
    edit = diff_ops.add_edit(full, 2, 1)
    rows = [{**r, "generator_model": ""} for r in diffgen.rows_for(0, 2, 1, edit, {"templated": "a, \"b\"", "llm": "c"})]
    queries.add(rows)
    before = path.read_text()
    again = diffgen.QueryFile(path)
    assert again.known == {r["row_id"] for r in rows}
    mixed = diff_ops.mixed_edit(full, 3, 2, 0)
    again.add([{**r, "generator_model": "m"} for r in diffgen.rows_for(0, 3, 2, mixed, {"llm": "d"})])
    assert path.read_text().startswith(before)
    import pandas as pd

    table = pd.read_csv(path)
    assert list(table["row_id"]) == [r["row_id"] for r in rows] + ["mixed-q3-d2-s0-llm"]
    assert list(table.columns) == diffgen.COLUMNS


def test_retries(monkeypatch):
    import urllib.error

    monkeypatch.setattr(bench_common.time, "sleep", lambda s: None)

    def failing(code, times):
        errors = [urllib.error.HTTPError("", code, "", {}, None)] * times

        def send():
            if errors:
                raise errors.pop()
            return "ok"

        return bench_common.retried(send, tries=3)

    assert failing(429, 2)() == "ok"
    for code, times in ((503, 3), (400, 1)):
        with pytest.raises(urllib.error.HTTPError):
            failing(code, times)()


# --- QALD ---


def test_standard_sparql():
    fixed = qald_common.standard_sparql("SELECT COUNT(DISTINCT ?y AS ?y) WHERE { dbr:A dbo:child ?y }")
    assert "SELECT (COUNT(DISTINCT ?y) AS ?count) WHERE" in fixed
    gold = qald_common.gold_structure(fixed)
    assert gold.qtype == "count" and gold.properties == ["http://dbpedia.org/ontology/child"]
    assert gold.entities == ["http://dbpedia.org/resource/A"]
    fixed = qald_common.standard_sparql("SELECT DISTINCT xsd:date(?d) WHERE { res:A dbo:deathDate ?d }")
    assert "(xsd:date(?d) AS ?value)" in fixed


def test_answers():
    result = {"head": {"vars": ["x", "n"]}, "results": {"bindings": [{"x": {"value": "5.0"}}, {"x": {"value": "5"}}, {"x": {"value": "2001-02-03T00:00:00Z"}}]}}
    assert qald_common.answer_set(result) == ["2001-02-03", "5"]
    assert qald_common.answer_set({"head": {}, "boolean": True}) == ["true"]
    scores = qald_common.score_answers(["a", "b"], ["b", "c", "d", "e"])
    assert (scores["precision"], scores["recall"]) == (0.25, 0.5)
    assert qald_common.score_answers(["a"], None) == {"f1": 0, "precision": 0, "recall": 0, "precision_qald": 1}
    assert qald_common.score_answers([], [])["f1"] == 1
    assert qald_common.stated_answer("Done.\n**ANSWER: ship_1**", {"ship_1": []}) == "ship_1"
    assert qald_common.stated_answer("ANSWER: gone", {"ship_1": []}) is None


def test_qald_scoring_on_the_fake_kg(manman, full, monkeypatch):
    """Which ship has the homeport England? on the in-memory KG."""
    qald_eval = script("qald-eval")
    onto = manman.ontology_manager.onto

    def local(endpoint, query, timeout):
        return json.loads(onto.query(query).serialize(format="json"))

    monkeypatch.setattr(qald_common, "sparql_json", local)
    monkeypatch.setattr(qald_eval, "sparql_json", local)
    manman.db_config.sparql_endpoint = ""
    manman.ontology_manager.config.multimodal_config = manman.config.multimodal_config
    england = "http://dbpedia.org/resource/England"
    graph = bench_common.erl_to_graph(diff_ops.prefix(full, 2))
    graph.subjects[1].subqueries.append(SubjectSubQuery(id="i1", instance_id=england))
    row = {
        "qtype": "single",
        "sparql": f"SELECT ?s WHERE {{ ?s <http://dbpedia.org/ontology/homeport> <{england}> }}",
        "answers": json.dumps(["http://dbpedia.org/resource/Bounty"]),
        "classes": "[]",
        "properties": json.dumps(["http://dbpedia.org/ontology/homeport"]),
        "entities": json.dumps([england]),
    }
    scores = qald_eval.score_graph(row, graph, "ANSWER: ship_1", manman, 1)
    assert json.loads(scores["query_errors"]) == []
    assert scores["f1_endpoint"] == 1 and scores["f1_property"] == scores["f1_entity"] == 1
    assert scores["precision_dataset"] == 0.5 and scores["recall_dataset"] == 1
    assert scores["answer_stated"] and scores["n_answers"] == 2
    # the wrong output is not rescued, only the upper bound sees the other one
    scores = qald_eval.score_graph(row, graph, "ANSWER: country", manman, 1)
    assert scores["f1_endpoint"] == 0 and scores["best_f1_endpoint"] == 1
    # yes/no: whether the graph matches
    ask = {**row, "qtype": "boolean", "sparql": "ASK { ?s a <http://dbpedia.org/ontology/Ship> }", "answers": '["true"]'}
    assert qald_eval.score_graph(ask, graph, "", manman, 1)["f1_endpoint"] == 1
    # nothing built, nothing answered
    empty = qald_eval.score_graph(row, QueryGraph(subjects=[], links=[]), "", manman, 1)
    assert empty["f1_endpoint"] == 0 and empty["precision_qald_endpoint"] == 1
