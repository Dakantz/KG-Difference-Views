"""Scores of edited graphs (edit_scoring.py)."""

from collections import Counter

import pytest

import edits
from conftest import as_result, random_tree
from edit_scoring import f1_counts, score_edit
from graphs import edit_graph_ids, graph_ids


@pytest.mark.parametrize(
    "op,k_query,k_diff,seed",
    [("add", 2, 1, 0), ("add", 2, 2, 0), ("remove", 4, 2, 0), ("remove", 2, 1, 0), ("mixed", 3, 2, 0),
     ("mixed", 3, 3, 0), ("mixed", 2, 2, 0), ("mixed", 5, 3, 1)],
)
def test_scores_of_target_and_noop(full, terms, manman, op, k_query, k_diff, seed):
    norm = manman.ontology_manager.to_prefix
    tree = full if k_query + k_diff <= 4 else random_tree(terms, seed, 10)
    edit = edits.make_edit(op, tree, k_query, k_diff, seed)
    assert edit is not None
    ids = edit_graph_ids(edit.start, edit.target)
    # new nodes get other ids than the target's
    renamed = {**ids, **{node: f"x_{i}" for i, node in enumerate(edit.added)}}
    perfect = score_edit(edit.start, edit.target, as_result(edit.target, renamed), norm)
    for metric in ("edit_f1", "exact", "preserved", "normed_ged", "f1_score", "f1_score_rel", "changed"):
        assert perfect[metric] == 1, metric
    noop = score_edit(edit.start, edit.target, as_result(edit.start, ids), norm)
    assert noop["edit_f1"] == noop["exact"] == noop["changed"] == 0 and noop["preserved"] == 1
    assert noop["normed_ged"] == pytest.approx(noop["noop_normed_ged"])
    assert noop["f1_score"] == pytest.approx(noop["noop_f1_score"])
    assert noop["f1_score_rel"] == pytest.approx(noop["noop_f1_score_rel"])


def test_rebuilt_node_costs_edit_f1_but_not_the_graph(full, manman):
    """Removing and re-adding a node to be kept reaches the target, but not by the asked edit."""
    edit = edits.add_edit(full, 2, 1)
    ids = {**graph_ids(full), "country": "country_9"}
    scores = score_edit(edit.start, edit.target, as_result(edit.target, ids), manman.ontology_manager.to_prefix)
    assert scores["exact"] == 1 and scores["edit_recall"] == 1
    assert scores["edit_f1"] < 1 and scores["preserved"] == pytest.approx(1 / 3)


def test_empty_result(full, manman):
    """An agent that deleted everything keeps nothing and gets no graph credit."""
    edit = edits.add_edit(full, 2, 1)
    empty = edit.start.model_copy(update={"entities": [], "relations": []})
    scores = score_edit(edit.start, edit.target, empty, manman.ontology_manager.to_prefix)
    assert scores["preserved"] == scores["exact"] == scores["f1_score"] == 0
    assert scores["changed"] == 1 and scores["edit_recall"] == 0


def test_f1_counts():
    assert f1_counts(Counter(), Counter()) == (1.0, 1.0, 1.0)
    assert f1_counts(Counter("ab"), Counter()) == (0.0, 0.0, 0.0)
    f1, precision, recall = f1_counts(Counter("aab"), Counter("abc"))
    assert (precision, recall) == (2 / 3, 2 / 3) and f1 == pytest.approx(2 / 3)
