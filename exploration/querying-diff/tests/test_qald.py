"""QALD-9-plus gold data and scoring (bench/qald/gold.py, bench/qald/scoring.py)."""

import dataclasses
import json

import pytest

from bench.diff import edits
from bench.qald import gold as qald_gold
from bench.qald import scoring as qald_scoring
from assistant.assistant_model import QueryGraph, SubjectSubQuery
from conftest import script, services_up, up
from bench.graphs import erl_to_graph
from bench.services import ServiceDown, Services

ENGLAND = "http://dbpedia.org/resource/England"


def test_standard_sparql():
    fixed = qald_gold.standard_sparql("SELECT COUNT(DISTINCT ?y AS ?y) WHERE { dbr:A dbo:child ?y }")
    assert "SELECT (COUNT(DISTINCT ?y) AS ?count) WHERE" in fixed
    gold = qald_gold.gold_structure(fixed)
    assert gold.qtype == "count" and gold.properties == ["http://dbpedia.org/ontology/child"]
    assert gold.entities == ["http://dbpedia.org/resource/A"]
    fixed = qald_gold.standard_sparql("SELECT DISTINCT xsd:date(?d) WHERE { res:A dbo:deathDate ?d }")
    assert "(xsd:date(?d) AS ?value)" in fixed
    # a namespace declared under another prefix keeps it
    fixed = qald_gold.standard_sparql("PREFIX onto: <http://dbpedia.org/ontology/> SELECT ?x WHERE { ?x dbo:a ?y }")
    assert "onto:a" in fixed and "PREFIX dbo:" not in fixed


@pytest.mark.parametrize("split", qald_gold.SPLITS)
def test_stored_questions_have_their_gold_structure(split):
    """prepare_qald.py's columns follow from the stored gold queries."""
    questions = qald_gold.load_questions(split)
    for row in questions.to_dict("records"):
        gold = dataclasses.asdict(qald_gold.gold_structure(row["sparql"]))
        stored = {k: json.loads(row[k]) if k in ("classes", "properties", "entities") else row[k] for k in gold}
        assert gold == stored, row["row_id"]


def test_answers():
    result = {"head": {"vars": ["x", "n"]}, "results": {"bindings": [
        {"x": {"value": "5.0"}}, {"x": {"value": "5"}}, {"x": {"value": "2001-02-03T00:00:00Z"}}]}}
    assert qald_gold.answer_set(result) == ["2001-02-03", "5"]
    assert qald_gold.answer_set({"head": {}, "boolean": True}) == ["true"]
    assert qald_gold.answer_set({"head": {"vars": []}, "results": {"bindings": []}}) == []
    with pytest.raises(ValueError, match="Not a SPARQL JSON result"):
        qald_gold.answer_set({"error": "timeout"})
    scores = qald_scoring.score_answers(["a", "b"], ["b", "c", "d", "e"])
    assert (scores["precision"], scores["recall"]) == (0.25, 0.5)
    assert qald_scoring.score_answers(["a"], None) == {"f1": 0, "precision": 0, "recall": 0, "precision_qald": 1}
    assert qald_scoring.score_answers([], [])["f1"] == 1
    assert qald_scoring.stated_answer("Done.\n**ANSWER: ship_1**", {"ship_1": []}) == "ship_1"
    assert qald_scoring.stated_answer("ANSWER: gone", {"ship_1": []}) is None


@pytest.fixture
def kg(manman, monkeypatch):
    """The fake ManMan answering SPARQL from its in-memory KG."""
    onto = manman.ontology_manager.onto

    def local(endpoint, query, timeout):
        if "BROKEN" in query:
            raise ValueError("bad query")
        return json.loads(onto.query(query).serialize(format="json"))

    monkeypatch.setattr(qald_scoring, "sparql_json", local)
    manman.db_config.sparql_endpoint = ""
    manman.ontology_manager.config.multimodal_config = manman.config.multimodal_config
    return manman


@pytest.fixture
def ship_graph(full):
    """Ships with the homeport England."""
    graph = erl_to_graph(edits.prefix(full, 2))
    graph.subjects[1].subqueries.append(SubjectSubQuery(id="i1", instance_id=ENGLAND))
    return graph


ROW = {
    "qtype": "single",
    "sparql": f"SELECT ?s WHERE {{ ?s <http://dbpedia.org/ontology/homeport> <{ENGLAND}> }}",
    "answers": json.dumps(["http://dbpedia.org/resource/Bounty"]),
    "classes": "[]",
    "properties": json.dumps(["http://dbpedia.org/ontology/homeport"]),
    "entities": json.dumps([ENGLAND]),
}


def test_qald_scoring_on_the_fake_kg(kg, ship_graph):
    """Which ship has the homeport England? on the in-memory KG."""
    scores = qald_scoring.score_graph(ROW, ship_graph, "ANSWER: ship_1", kg, 1, services_up())
    assert json.loads(scores["query_errors"]) == [] and scores["gold_error"] is None
    assert scores["f1_endpoint"] == 1 and scores["f1_property"] == scores["f1_entity"] == 1
    assert scores["precision_dataset"] == 0.5 and scores["recall_dataset"] == 1
    assert scores["answer_stated"] and scores["n_answers"] == 2
    # the wrong output is not rescued, only the upper bound sees the other one
    scores = qald_scoring.score_graph(ROW, ship_graph, "ANSWER: country", kg, 1, services_up())
    assert scores["f1_endpoint"] == 0 and scores["best_f1_endpoint"] == 1
    # without a stated answer, the first subject not fixed to an instance
    scores = qald_scoring.score_graph(ROW, ship_graph, "", kg, 1, services_up())
    assert scores["answer_id"] == "ship_1" and not scores["answer_stated"]
    # yes/no: whether the graph matches
    ask_ship = "ASK { ?s a <http://dbpedia.org/ontology/Ship> }"
    ask = {**ROW, "qtype": "boolean", "sparql": ask_ship, "answers": '["true"]'}
    assert qald_scoring.score_graph(ask, ship_graph, "", kg, 1, services_up())["f1_endpoint"] == 1
    # nothing built, nothing answered
    empty = qald_scoring.score_graph(ROW, QueryGraph(subjects=[], links=[]), "", kg, 1, services_up())
    assert empty["f1_endpoint"] == 0 and empty["precision_qald_endpoint"] == 1


def test_failing_queries_are_errors_unless_the_endpoint_is_down(kg, ship_graph):
    broken = {**ROW, "sparql": "BROKEN"}
    scores = qald_scoring.score_graph(broken, ship_graph, "ANSWER: ship_1", kg, 1, services_up())
    assert scores["gold_error"] == "ValueError: bad query" and "f1_endpoint" not in scores
    assert scores["f1_dataset"] == pytest.approx(2 / 3)

    def down():
        raise ConnectionRefusedError("refused")

    with pytest.raises(ServiceDown, match="SPARQL endpoint down"):
        qald_scoring.score_graph(broken, ship_graph, "", kg, 1, Services(probe_endpoint=down, probe_llm=up))


def test_qald_agent_row(kg, monkeypatch):
    """A question through the agent: its final message names the answer."""
    from fakes import ScriptedLLM, final_answer

    qald_eval = script("qald-eval")
    kg.llm = ScriptedLLM([final_answer("Nothing to build.\nANSWER: ship_1")])
    system = qald_eval.AgentSystem(kg, services_up())
    row = {**ROW, "row_id": 1, "response": "Which ship has the homeport England?"}
    result, history = qald_eval.evaluate(row, system, kg, {"split": "test"}, 1, services_up())
    assert result["done_reason"] == "completed" and result["answer_id"] is None
    assert result["f1_endpoint"] == 0 and result["split"] == "test"
    assert history[-1]["type"] == "message"


def test_refused_queries_leave_the_question_unscored(kg, ship_graph, monkeypatch):
    """A rate-limited query says nothing about the prediction (results of the first QALD run
    had questions scored 0 after three HTTP 429)."""
    import urllib.error

    from bench import services

    def refused(endpoint, query, timeout):
        error = urllib.error.HTTPError(endpoint, 429, "Too Many Requests", {}, None)
        services.SPARQL_FAILURES.add(error)
        raise error

    monkeypatch.setattr(qald_scoring, "sparql_json", refused)
    qald_eval = script("qald-eval")

    class Fixed:
        def predict(self, row):
            return qald_eval.Prediction(ship_graph, "ANSWER: ship_1", {})

    with pytest.raises(services.EndpointBusy):
        qald_eval.evaluate({**ROW, "row_id": 1}, Fixed(), kg, {}, 1, services_up())


def test_graph_without_sparql_is_an_error_of_the_prediction(kg, ship_graph, monkeypatch):
    def fails(self, options):
        raise NotImplementedError("no SPARQL for this graph")

    monkeypatch.setattr(QueryGraph, "sparql", fails)
    scores = qald_scoring.score_graph(ROW, ship_graph, "ANSWER: ship_1", kg, 1, services_up())
    assert scores["f1_endpoint"] == 0 and scores["answer_id"] is None
    assert "NotImplementedError: no SPARQL for this graph" in json.loads(scores["query_errors"])[0]
