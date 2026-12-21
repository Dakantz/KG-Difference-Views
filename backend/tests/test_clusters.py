"""Clusters of projections: suggestions (explorative/clustering.py), the cluster search
(assistant/progressive/clusters.py), the attribute projection and optional query props."""

import json

import numpy as np
import pytest

from assistant.assistant_model import (
    AssistantSubject,
    Operation,
    QueryGraph,
    QueryPropSubQuery,
    SubjectSubQuery,
)
from assistant.progressive import CancelToken, SamplingCancelled
from assistant.progressive.clusters import (
    ClusterSearchRequest,
    ClusterSearchRules,
    ClusterSearchStart,
    search_clusters,
)
from eval_config import ProgressiveConfig
from explorative.attribute_features import attribute_features
from explorative.clustering import ClusterMethod, ClusterSuggestRequest, suggest_clusters
from explorative.dim_reduction import DimensionalityReducer
from fakes import ONTOLOGY_TTL, FakeManMan, dbo, make_ontology, make_sampler
from assistant.progressive.runners import Term

RES = "http://dbpedia.org/resource/"
XSD = "http://www.w3.org/2001/XMLSchema#"

# a fleet: long English ships (built late) and short French ones, plus one in between
FLEET = [
    ("Long1", 120.0, "England", "1900-01-01"),
    ("Long2", 130.0, "England", "1910-01-01"),
    ("Long3", 140.0, "England", "1920-01-01"),
    ("Long4", 150.0, "England", "1930-01-01"),
    ("Short1", 20.0, "France", "1700-01-01"),
    ("Short2", 25.0, "France", "1710-01-01"),
    ("Short3", 30.0, "France", "1720-01-01"),
    ("Mid", 80.0, "France", "1800-01-01"),
]
FLEET_TTL = (
    ONTOLOGY_TTL
    + """
dbo:launched a owl:DatatypeProperty ; rdfs:label "launched"@en ; rdfs:domain dbo:Ship ; rdfs:range xsd:date .
dbr:France a dbo:Country ; rdfs:label "France"@en .
dbo:leader a owl:ObjectProperty ; rdfs:label "leader"@en ; rdfs:domain dbo:Country ; rdfs:range dbo:Person .
dbr:England dbo:leader dbr:Bligh .
"""
    + "\n".join(
        f'dbr:{name} a dbo:Ship ; rdfs:label "{name}"@en ; dbo:length "{length}"^^xsd:double ; '
        f'dbo:homeport dbr:{port} ; dbo:launched "{launched}"^^xsd:date .'
        for name, length, port, launched in FLEET
    )
)


@pytest.fixture
def fleet():
    ontology = make_ontology(FLEET_TTL)
    return ontology, make_sampler(ontology, config=ProgressiveConfig(parallelism=2))


def ship_graph() -> QueryGraph:
    return QueryGraph(subjects=[AssistantSubject(id="ship", uri=dbo("Ship"), label="ship")])


def assignments(clusters: dict[str, int]) -> dict[str, int]:
    # the frontend sends the instances as the query results give them (n3)
    return {f"<{RES}{name}>": clusters.get(name, -1) for name, *_ in FLEET}


def kept(ontology, graph: QueryGraph, operations: list[Operation]) -> set[str]:
    """Instances of the ship subject in the graph with the operations applied."""
    graph = graph.model_copy(deep=True)
    for operation in operations:
        graph.apply(operation)
    query = graph.to_sparql(projection=["ship"], labels=False, order=False)
    return {str(row[0]).removeprefix(RES) for row in ontology.q_rows(query)}


# --- suggestions ---


def blobs(seed=0):
    rng = np.random.default_rng(seed)
    return np.vstack([rng.normal((0, 0), 0.3, (30, 2)), rng.normal((10, 10), 0.3, (20, 2))])


@pytest.mark.parametrize("method", list(ClusterMethod))
def test_suggestions_separate_blobs(method):
    points = blobs()
    request = ClusterSuggestRequest(points=points.tolist(), method=method, n_clusters=2 if method != "dbscan" else None)
    suggestion = suggest_clusters(request)
    labels = np.array(suggestion.labels)
    assert suggestion.n_clusters == 2
    # numbered by size: the larger blob first; density methods may leave noise (-1)
    assert set(labels[:30]) - {-1} == {0} and set(labels[30:]) - {-1} == {1}
    assert (labels == -1).sum() <= 5


def test_suggestion_picks_k_by_silhouette():
    suggestion = suggest_clusters(ClusterSuggestRequest(points=blobs().tolist()))
    assert suggestion.params["n_clusters"] == 2


def test_suggest_endpoint(client):
    resp = client.post("/dbpedia/clusters/suggest", json={"points": blobs().tolist(), "method": "dbscan"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["n_clusters"] == 2 and resp.json()["params"]["eps"] > 0


# --- dimensionality reduction ---


@pytest.mark.parametrize("method", ["pca", "mds", "isomap", "tsne", "umap"])
def test_reducer_methods(method):
    X = np.random.default_rng(0).normal(size=(12, 4))
    coords = DimensionalityReducer(oman=None, method=method).fit_transform(X)
    assert coords.shape == (12, 2)


def test_reducer_few_points_and_one_feature():
    reducer = DimensionalityReducer(oman=None, method="umap")
    assert reducer.fit_transform([[1.0], [2.0]]).shape == (2, 2)
    assert reducer.fit_transform([[1.0, 2.0, 3.0]] * 3).shape == (3, 2)


def test_attribute_features_rank_and_one_hot():
    num = lambda v: Term(str(v), datatype=XSD + "double")
    iri = lambda v: Term(RES + v, iri=True)
    X, columns = attribute_features(
        ["a", "b", "c", "d"],
        {
            "length": {"a": [num(1)], "b": [num(1000)], "c": [num(5)]},
            "port": {"a": [iri("E")], "b": [iri("E")], "c": [iri("F")], "d": [iri("F"), iri("E")]},
            # unique values are no categories
            "name": {"a": [Term("x")], "b": [Term("y")]},
        },
    )
    assert [c.key for c in columns] == ["length", "port"]
    assert columns[0].ordered and columns[1].categories == [RES + "E", RES + "F"]
    # ranks, the outlier 1000 only one step above 5; the missing d at the median
    assert X[0, 0] < X[2, 0] < X[1, 0] and X[3, 0] == 0
    assert X[1, 0] - X[2, 0] == pytest.approx(X[2, 0] - X[0, 0])
    assert X.shape == (4, 3)


def test_attribute_projection_endpoint(client, fake_manman, monkeypatch):
    fake_manman.ontology_manager = ontology = make_ontology(FLEET_TTL)
    fake_manman.progressive = make_sampler(ontology)
    monkeypatch.setattr(DimensionalityReducer, "fit_transform", lambda self, X: np.asarray(X)[:, :2])
    graph = ship_graph()
    graph.subjects[0].subqueries = [
        QueryPropSubQuery(id="1", property_id=dbo("length"), property_label="length"),
        QueryPropSubQuery(id="2", property_id=dbo("launched"), property_label="launched", optional=True),
    ]
    resp = client.post(
        "/dbpedia/search/dim-reduce/attributes",
        json={"graph": graph.model_dump(mode="json"), "subject_id": "ship", "features": ["1", "2"], "algorithm": "pca"},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    # the fleet's ships (Bounty also has a length; Victory has none)
    names = {p["instance"].removeprefix(f"<{RES}").rstrip(">") for p in body["points"]}
    assert names == {name for name, *_ in FLEET} | {"Bounty"}
    assert [f["used"] and f["ordered"] for f in body["features"]] == [True, True]
    long1 = next(p for p in body["points"] if p["instance"].endswith("Long1>"))
    assert long1["values"] == {"1": 120.0, "2": "1900-01-01"}


def test_optional_query_prop_sparql():
    graph = ship_graph()
    graph.subjects[0].subqueries = [QueryPropSubQuery(id="1", property_id=dbo("length"), optional=True)]
    assert "OPTIONAL { ?ship <http://dbpedia.org/ontology/length>" in graph.to_sparql()
    # the default stays out of the dumps
    assert "optional" not in QueryPropSubQuery(id="1", property_id="x").model_dump_json()


# --- cluster search ---


def search(sampler, clusters, **options):
    events = []
    request = ClusterSearchRequest(graph=ship_graph(), subject_id="ship", assignments=assignments(clusters), **options)
    result = search_clusters(sampler, request, emit=events.append)
    return result, events


LONG = {"Long1": 0, "Long2": 0, "Long3": 0, "Long4": 0}
SHORT = {"Short1": 1, "Short2": 1, "Short3": 1}


def test_search_finds_threshold_rules(fleet):
    ontology, sampler = fleet
    result, events = search(sampler, {**LONG, **SHORT}, max_conditions=1)
    assert isinstance(events[0], ClusterSearchStart) and events[-1].type == "done"
    assert events[0].universe[0] == f"<{RES}Long1>"
    assert {c.size for c in events[0].clusters} == {4, 3}
    best = {c: max((r for r in result.rules if r.cluster == c), key=lambda r: r.f1) for c in (0, 1)}
    assert best[0].f1 == 1.0 and best[1].f1 == 1.0
    long_lengths = [r for r in result.rules if r.cluster == 0 and r.conditions[0].attribute_label == "length"]
    rule = next(r for r in long_lengths if r.conditions[0].operator == "greater")
    # the existing value next to the boundary: Mid's 80
    assert rule.label == "length > 80" and rule.precision == 1.0 and rule.recall == 1.0
    assert sorted(result.universe[i].removeprefix(f"<{RES}").rstrip(">") for i in rule.matched) == sorted(LONG)
    # applying the operations keeps exactly the matched instances (among the fleet)
    assert kept(ontology, ship_graph(), rule.operations) & {n for n, *_ in FLEET} == set(LONG)


def test_search_link_rules_apply(fleet):
    ontology, sampler = fleet
    result, _ = search(sampler, {**LONG}, max_conditions=1)
    link = next(r for r in result.rules if r.conditions[0].kind == "link" and r.conditions[0].operator == "equals")
    assert link.label == "homeport = England" and link.recall == 1.0
    # Bounty (not plotted) is out of the universe, the operations keep it as well
    assert kept(ontology, ship_graph(), link.operations) == set(LONG) | {"Bounty", "Victory"}
    assert link.details.subjects and link.details.links


def test_search_links_of_other_subjects(fleet):
    """Links not yet in the graph are searched from every subject, not only the clustered one."""
    from assistant.assistant_model import AssistantLink

    ontology, sampler = fleet
    graph = ship_graph()
    graph.subjects.append(AssistantSubject(id="port", uri=dbo("Country"), label="country"))
    graph.links.append(
        AssistantLink(id="l", uri=dbo("homeport"), label="homeport", from_subject_id="ship", to_subject_id="port")
    )
    request = ClusterSearchRequest(graph=graph, subject_id="ship", assignments=assignments(LONG), max_conditions=1)
    result = search_clusters(sampler, request)
    leader = next(r for r in result.rules if r.label == "country's leader = William Bligh")
    assert leader.f1 == 1.0 and leader.operations[0].data.uri == dbo("Person")
    assert kept(ontology, graph, leader.operations) & {n for n, *_ in FLEET} == set(LONG)
    # the homeport is in the graph already: no link rule of it, but the country's instance
    assert not any(c.attribute_key.startswith("link|ship|") and "homeport" in c.attribute_key
                   for r in result.rules for c in r.conditions)
    # a subject fixed to an instance has no link attributes
    graph.subjects[1].subqueries.append(SubjectSubQuery(id="i", instance_id=f"<{RES}England>", property_type="owl:Thing"))
    request = ClusterSearchRequest(graph=graph, subject_id="ship", assignments=assignments(LONG), max_conditions=1)
    assert not any("leader" in r.label for r in search_clusters(sampler, request).rules)


def test_search_combines_conditions(fleet):
    _, sampler = fleet
    # the mid ship with the short ones: length < 120 is perfect alone; launched and
    # homeport together isolate the long ships from Mid as well, nothing to combine there
    clusters = {**LONG, **SHORT, "Mid": 1}
    result, events = search(sampler, clusters, max_conditions=2)
    assert any(r.f1 == 1.0 and len(r.conditions) == 1 for r in result.rules if r.cluster == 1)
    # cluster 2: the French ships launched after 1705 (Short2, Short3, Mid)
    clusters = {"Short2": 0, "Short3": 0, "Mid": 0}
    result, events = search(sampler, clusters, max_conditions=2, min_f1=0.1)
    pairs = [r for r in result.rules if len(r.conditions) == 2]
    assert pairs and all(isinstance(e, ClusterSearchRules) for e in events if e.type == "rules")
    best = max(pairs, key=lambda r: r.f1)
    assert best.f1 == 1.0
    assert max(r.f1 for r in result.rules if len(r.conditions) == 1) < 1.0


def test_search_invalid_and_cancelled(fleet):
    _, sampler = fleet
    with pytest.raises(ValueError, match="No clusters"):
        search(sampler, {})
    token = CancelToken()
    token.cancel()
    request = ClusterSearchRequest(graph=ship_graph(), assignments=assignments(LONG))
    with pytest.raises(SamplingCancelled):
        search_clusters(sampler, request, cancel=token)


def test_search_endpoint_and_ws(client, fake_manman):
    fake_manman.ontology_manager = ontology = make_ontology(FLEET_TTL)
    fake_manman.progressive = make_sampler(ontology)
    request = {"graph": ship_graph().model_dump(mode="json"), "assignments": assignments(LONG), "max_conditions": 1}
    resp = client.post("/dbpedia/clusters/search", json=request)
    assert resp.status_code == 200, resp.text
    assert max(r["f1"] for r in resp.json()["rules"]) == 1.0
    with client.websocket_connect("/dbpedia/clusters/ws") as ws:
        ws.send_text(json.dumps({"type": "search", "request_id": "r1", "request": request}))
        types = []
        while True:
            event = json.loads(ws.receive_text())
            assert event["request_id"] == "r1"
            types.append(event["type"])
            if event["type"] in ("done", "error"):
                break
    assert types[0] == "start" and types[-1] == "done" and "rules" in types and "progress" in types


def test_search_of_grouped_subject(fleet):
    """A group-by query (ships per homeport): the groups are the countries, the grouped
    subject; its aggregates are dropped from the context of the search."""
    from assistant.assistant_model import AssistantLink

    _, sampler = fleet
    graph = QueryGraph(
        subjects=[
            AssistantSubject(id="ship", uri=dbo("Ship"), label="ship", aggregate="count_distinct"),
            AssistantSubject(id="port", uri=dbo("Country"), label="country", group_by=True),
        ],
        links=[AssistantLink(id="l", uri=dbo("homeport"), label="homeport", from_subject_id="ship", to_subject_id="port")],
    )
    request = ClusterSearchRequest(
        graph=graph, subject_id="port", max_conditions=1, min_f1=0.0,
        assignments={f"<{RES}England>": 0, f"<{RES}France>": 1},
    )
    result = search_clusters(sampler, request)
    assert result.found == 2
    # the countries' ships separate them: English ships are the long ones
    best = {r.label for r in result.rules if r.f1 == 1.0 and r.cluster == 0}
    assert "ship's length > 80" in best


def test_truncated_attribute_values(fleet):
    from assistant.progressive.attributes import AttributeSpec, context_graph, fetch_attribute

    _, sampler = fleet
    spec = AttributeSpec(key="ship|length", value_kind="number", subject_id="ship", prop=dbo("length"))
    full = fetch_attribute(sampler.metered(), context_graph(ship_graph()), "ship", spec, 10)
    cut = fetch_attribute(sampler.metered(), context_graph(ship_graph()), "ship", spec, 10, limit=3)
    assert not full.truncated and len(full) == len(FLEET) + 1
    assert cut.truncated and len(cut) == 3


def test_table_projection_endpoint(client, monkeypatch):
    """Rows of an aggregate query (groups): numbers, dates and categories per cell."""
    monkeypatch.setattr(DimensionalityReducer, "fit_transform", lambda self, X: np.asarray(X)[:, :2])
    values = [[120.0, "1900-01-01", "<x:E>"], [20, "1700-01-01", "<x:F>"], [80.5, None, "<x:F>"], [None, None, None]]
    resp = client.post("/dbpedia/search/dim-reduce/table", json={"values": values, "algorithm": "pca"})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["used"] == [True, True, True] and body["ordered"] == [True, True, False]
    # the row without values has no coordinates; the others are ordered by length
    assert body["coords"][3] is None
    assert body["coords"][1][0] < body["coords"][2][0] < body["coords"][0][0]
