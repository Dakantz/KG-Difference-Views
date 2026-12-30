"""Edit sampling (bench/diff/edits.py), graph ids (bench/graphs.py) and the queries file (bench/diff/queries.py)."""

import networkx as nx
import pandas as pd
import pytest

from bench.diff import queries as edit_queries
from bench.diff import edits
from assistant.assistant_model import EnrichedEntitiesRelations as ERL
from conftest import entity, relation
from bench.diff.edits import Sample
from bench.graphs import check_erl, edit_graph_ids, graph_ids
from bench.diff.phrasing import templated_text

UNIPROT_QUERIES = edit_queries.QUERIES / "diff_queries_UniProt.csv"


def test_pure_edits_are_nested_and_sized(full):
    for op in ("add", "remove"):
        steps = []
        for k_diff in (1, 2):
            k_query = 2 if op == "add" else 4
            edit = edits.make_edit(op, full, k_query, k_diff, seed=0)
            sign = 1 if op == "add" else -1
            assert len(edit.start.entities) == k_query
            assert len(edit.target.entities) == k_query + sign * k_diff
            assert len(edit.target.relations) == len(edit.target.entities) - 1
            assert edit.steps[: len(steps)] == steps
            steps = edit.steps
    assert edits.add_edit(full, 3, 2) is None


@pytest.mark.parametrize("op,k_query,k_diff", [("remove", 2, 2), ("mixed", 3, 1), ("move", 2, 1), ("add", 0, 1)])
def test_conditions_without_edits_are_rejected(full, op, k_query, k_diff):
    with pytest.raises(ValueError):
        edits.make_edit(op, full, k_query, k_diff, seed=0)


def test_mixed_edits(trees):
    filled = set()
    for seed, full in enumerate(trees):
        for k_query in edits.K_QUERY:
            for k_diff in (2, 3):
                edit = edits.make_edit("mixed", full, k_query, k_diff, seed)
                if edit is None:
                    continue
                filled.add((k_query, k_diff))
                assert edit == edits.make_edit("mixed", full, k_query, k_diff, seed), "not reproducible"
                n_add = edit.step_ops.count("add")
                assert len(edit.steps) == k_diff and 0 < n_add < k_diff
                assert edit.start == edits.prefix(full, k_query)
                assert len(edit.target.entities) == k_query + 2 * n_add - k_diff
                start_ids = [e.identifier for e in edit.start.entities]
                target_ids = [e.identifier for e in edit.target.entities]
                for step in edit.steps:
                    if step.op == "add":
                        # the next sampled nodes, in order, on nodes that stay
                        assert step.node not in start_ids and step.node in target_ids
                        assert {step.relation.entity, step.relation.target} <= set(target_ids)
                    else:
                        assert step.node in start_ids and step.node not in target_ids
                assert edit.added == [e.identifier for e in full.entities[k_query : k_query + n_add]]
                for graph in (edit.start, edit.target):
                    known = {e.identifier for e in graph.entities}
                    tree = nx.Graph([(r.entity, r.target) for r in graph.relations])
                    tree.add_nodes_from(known)
                    assert nx.is_tree(tree) and set(tree) == known
                assert set(start_ids) & set(target_ids)
    # every condition is reached, k_query = 2 too
    assert filled == {(q, d) for q in edits.K_QUERY for d in (2, 3)}
    orders = {tuple(edits.mixed_order(q, 3, s)) for s in range(50) for q in (3, 5)}
    assert len(orders) == 6
    assert all(o.count("remove") == 1 for o in (edits.mixed_order(2, 3, s) for s in range(50)))


def test_mixed_skips_cancelling_steps(manman):
    """Removing a node and adding one of the same class at the same place changes nothing."""
    ships = [entity(manman, f"ship {i}", "Ship") for i in (1, 2, 3)]
    full = ERL(
        entities=[entity(manman, "country", "Country"), *ships],
        relations=[relation(manman, f"ship {i}", "homeport", "country") for i in (1, 2, 3)],
    )
    assert all(edits.make_edit("mixed", full, 3, 2, seed) is None for seed in range(20))


def test_edit_graph_ids(trees, full):
    for seed, tree in enumerate(trees + [full]):
        for op, k_query, k_diff in edits.conditions():
            edit = edits.make_edit(op, tree, k_query, k_diff, seed)
            if edit is None:
                continue
            ids = edit_graph_ids(edit.start, edit.target)
            if op == "mixed":
                assert set(ids) == {e.identifier for e in edit.start.entities + edit.target.entities}
                assert list(ids.values())[:k_query] == list(graph_ids(edit.start).values())
            else:
                # the ids the add/remove runs were made with
                larger = edit.start if len(edit.start.entities) >= len(edit.target.entities) else edit.target
                assert ids == graph_ids(larger)


def test_graph_checks(full, manman):
    edits.check_tree(full, "full")
    check_erl(full)
    twice = ERL(entities=[*full.entities, full.entities[0]], relations=full.relations)
    with pytest.raises(ValueError, match="repeated"):
        check_erl(twice)
    dangling = ERL(entities=full.entities[:2], relations=full.relations)
    with pytest.raises(ValueError, match="unknown entity"):
        check_erl(dangling)
    # a link between two earlier nodes: not grown node by node
    shuffled = ERL(entities=full.entities, relations=[full.relations[0], full.relations[2], full.relations[1]])
    with pytest.raises(ValueError, match="link 1"):
        edits.check_tree(shuffled, "shuffled")


def test_sample_fills_every_condition(full):
    samples = list(edits.sample_edits(lambda seed, k: full, n_examples=1, max_seeds=3, ops=["add", "remove"]))
    # 4 nodes: add on 2 (1, 2) and 3 (1), remove from 2 (1) and 3 (1, 2)
    assert {(s.edit.op, s.k_query, s.k_diff) for s in samples} == {
        ("add", 2, 1), ("add", 2, 2), ("add", 3, 1), ("remove", 2, 1), ("remove", 3, 1), ("remove", 3, 2)
    }
    assert len(samples) == 6
    assert len(edits.conditions()) == 21 + 8
    with pytest.raises(ValueError):
        list(edits.sample_edits(lambda seed, k: full, 1, 3, ops=["move"]))


def test_seeds_without_graph_are_skipped(full):
    def choose(seed, max_nodes):
        if seed == 0:
            raise ValueError("Max tries reached")
        return full

    samples = list(edits.sample_edits(choose, n_examples=1, max_seeds=3, ops=["add"]))
    assert {s.seed for s in samples} == {1}


def sample_key(sample: Sample) -> str:
    edit = sample.edit
    return repr((sample.seed, sample.k_query, sample.k_diff, edit.op, edit.start, edit.target, edit.steps))


def test_ops_are_sampled_independently(trees):
    """Sampling mixed edits as well leaves the add and remove edits of every seed as they were."""

    def choose(seed, max_nodes):
        return trees[seed % len(trees)]

    pure = [sample_key(s) for s in edits.sample_edits(choose, 4, 60, ops=["add", "remove"])]
    every = list(edits.sample_edits(choose, 4, 60))
    assert sorted(pure) == sorted(sample_key(s) for s in every if s.edit.op != "mixed")
    mixed = [sample_key(s) for s in every if s.edit.op == "mixed"]
    assert sorted(mixed) == sorted(sample_key(s) for s in edits.sample_edits(choose, 4, 60, ops=["mixed"]))
    assert len(mixed) == 8 * 4


# --- the queries file ---


def rows(sample: Sample, texts: dict[str, str], model: str = "m") -> list[dict]:
    return [
        edit_queries.query_row(sample, g, text, model if g == "llm" else "") for g, text in texts.items()
    ]


def test_query_file_keeps_existing_rows(full, tmp_path):
    path = tmp_path / "q.csv"
    queries = edit_queries.QueryFile(path)
    sample = Sample(0, 2, 1, edits.add_edit(full, 2, 1))
    first = rows(sample, {"templated": 'a, "b"', "llm": "c"})
    queries.add(first)
    before = path.read_text()
    again = edit_queries.QueryFile(path)
    assert again.known == {r["row_id"] for r in first}
    with pytest.raises(ValueError, match="already"):
        again.add(first[:1])
    mixed = Sample(0, 3, 2, edits.mixed_edit(full, 3, 2, 0))
    again.add(rows(mixed, {"llm": "d"}))
    assert path.read_text().startswith(before)
    table = pd.read_csv(path)
    assert list(table["row_id"]) == [r["row_id"] for r in first] + ["mixed-q3-d2-s0-llm"]
    assert list(table.columns) == edit_queries.COLUMNS
    assert len(edit_queries.load_queries(path)) == 3


def test_query_file_rejects_other_columns(tmp_path):
    path = tmp_path / "q.csv"
    path.write_text("row_id,response\na,b\n")
    with pytest.raises(SystemExit, match="columns"):
        edit_queries.QueryFile(path)


@pytest.mark.parametrize(
    "change,problem",
    [
        ({"op": "remove"}, "row_id"),
        ({"k_diff": "2"}, "row_id"),
        ({"response": " "}, "empty"),
        ({"generator_model": ""}, "generator_model"),
        ({"n_nodes": "4"}, "n_nodes"),
        ({"erl": "not json"}, "Invalid JSON"),
    ],
)
def test_invalid_query_rows_are_rejected(full, tmp_path, change, problem):
    path = tmp_path / "q.csv"
    sample = Sample(0, 2, 1, edits.add_edit(full, 2, 1))
    edit_queries.QueryFile(path).add(rows(sample, {"llm": "text"}))
    table = pd.read_csv(path, dtype=str, keep_default_na=False)
    table.loc[0, list(change)] = list(change.values())
    table.to_csv(path, index=False)
    with pytest.raises(SystemExit, match=problem):
        edit_queries.load_queries(path)


def test_stored_uniprot_queries_are_regenerated():
    """The UniProt queries (sampled from the real KG) come out of bench/diff/edits.py and the template as
    they are stored: per seed, the largest stored add target is a prefix of the sampled graph,
    which gives every edit of that seed that needs no more nodes."""
    queries = edit_queries.load_queries(UNIPROT_QUERIES)
    checked = 0
    for seed, rows_of_seed in queries.groupby("seed"):
        adds = rows_of_seed[rows_of_seed["op"] == "add"]
        if adds.empty:
            continue
        known = ERL.model_validate_json(adds.loc[adds["n_nodes"].idxmax(), "erl"])
        edits.check_tree(known, f"seed {seed}")
        for row in rows_of_seed.to_dict("records"):
            start = ERL.model_validate_json(row["start_erl"])
            target = ERL.model_validate_json(row["erl"])
            added = {e.identifier for e in target.entities} - {e.identifier for e in start.entities}
            needed = row["k_query"] + len(added)
            if needed > len(known.entities):
                continue
            edit = edits.make_edit(row["op"], known, row["k_query"], row["k_diff"], seed)
            assert edit.start.model_dump_json() == row["start_erl"], row["row_id"]
            assert edit.target.model_dump_json() == row["erl"], row["row_id"]
            if row["generator"] == "templated":
                assert templated_text(edit) == row["response"], row["row_id"]
            checked += 1
    assert checked > 0.8 * len(queries)
