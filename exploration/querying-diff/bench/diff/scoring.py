"""Scores of an edited graph against the requested edit.

Most of the target is already there, so the graph metrics of the query-generation benchmark
(score_erl) are high without doing anything; the edit metrics score the changes themselves.
"""

from collections import Counter
from dataclasses import dataclass
from itertools import combinations, islice, permutations

import networkx as nx
from networkx.algorithms.isomorphism import MultiDiGraphMatcher

from assistant.assistant_model import EnrichedEntitiesRelations as ERL
from eval_common import Normalize, edge_match, f1k, graph_from_erl, node_match, score_erl
from bench.graphs import check_erl, edit_graph_ids


@dataclass
class Shape:
    """A graph by node ids: the class of every node and the (source, property, target) links."""

    nodes: dict[str, str]
    links: Counter


def shape(erl: ERL, ids: dict[str, str], normalize: Normalize) -> Shape:
    nodes = {ids[e.identifier]: normalize(e.subject.subject_id) for e in erl.entities}
    links = Counter(
        (ids[r.entity], normalize(r.link.property_id), ids[r.target]) for r in erl.relations
    )
    return Shape(nodes, links)


# automorphisms tried per graph; the sampled graphs have at most a few interchangeable leaves
MAX_AUTOMORPHISMS = 1000


def automorphisms(graph: Shape) -> list[dict[str, str]]:
    """The renamings of the nodes of ``graph`` that keep its classes and links, the identity
    first: nodes they swap are interchangeable, e.g. two leaves of the same class on the same
    link, and removing either one is the same edit."""
    g = nx.MultiDiGraph()
    g.add_nodes_from((node, {"cls": cls}) for node, cls in graph.nodes.items())
    for (source, prop, target), n in graph.links.items():
        g.add_edges_from([(source, target, {"prop": prop})] * n)

    def same_links(a: dict, b: dict) -> bool:
        return Counter(e["prop"] for e in a.values()) == Counter(e["prop"] for e in b.values())

    matcher = MultiDiGraphMatcher(g, g, node_match=lambda a, b: a["cls"] == b["cls"], edge_match=same_links)
    identity = {node: node for node in graph.nodes}
    others = (m for m in matcher.isomorphisms_iter() if m != identity)
    return [identity, *islice(others, MAX_AUTOMORPHISMS - 1)]


def reuses(start: Shape, target: Shape) -> list[dict[str, str]]:
    """The ways to take nodes the target adds for removed start nodes of the same class, no
    reuse first: removing a node and adding one of its class, as a mixed edit can ask, reaches
    the same graph as keeping the node and changing its links, with fewer changes."""
    removed = [node for node in start.nodes if node not in target.nodes]
    added = [node for node in target.nodes if node not in start.nodes]
    mappings = [{}]
    for cls in sorted({target.nodes[node] for node in added}):
        new = [node for node in added if target.nodes[node] == cls]
        old = [node for node in removed if start.nodes[node] == cls]
        # every one-to-one assignment of some new nodes of the class to old ones
        options = [
            dict(zip(chosen, old_nodes))
            for k in range(min(len(new), len(old)) + 1)
            for chosen in combinations(new, k)
            for old_nodes in permutations(old, k)
        ]
        mappings = [{**m, **o} for m in mappings for o in options][:MAX_AUTOMORPHISMS]
    return mappings


def renamed(graph: Shape, mapping: dict[str, str]) -> Shape:
    """``graph`` with the nodes of ``mapping`` renamed (others, e.g. added nodes, kept)."""
    name = lambda node: mapping.get(node, node)  # noqa: E731
    return Shape(
        {name(node): cls for node, cls in graph.nodes.items()},
        Counter({(name(s), p, name(t)): n for (s, p, t), n in graph.links.items()}),
    )


def edits_between(start: Shape, end: Shape) -> Counter:
    """The changes from one graph to another. New nodes are known by their class, as the ids
    the agent gives them are arbitrary, so a node that is deleted and re-created counts as two
    changes."""

    def name(node: str) -> str:
        return node if node in start.nodes else f"new {end.nodes[node]}"

    changes = Counter(("-node", node) for node in start.nodes if node not in end.nodes)
    changes += Counter(("+node", cls) for node, cls in end.nodes.items() if node not in start.nodes)
    changes += Counter({("-link", *link): n for link, n in (start.links - end.links).items()})
    for (source, prop, target), n in (end.links - start.links).items():
        changes[("+link", name(source), prop, name(target))] += n
    return changes


def f1_counts(expected: Counter, found: Counter) -> tuple[float, float, float]:
    """(F1, precision, recall) of multisets; two empty ones agree."""
    if not expected and not found:
        return 1.0, 1.0, 1.0
    tp = (expected & found).total()
    if tp == 0:
        return 0.0, 0.0, 0.0
    precision, recall = tp / found.total(), tp / expected.total()
    return 2 * precision * recall / (precision + recall), precision, recall


def classes(erl: ERL, normalize: Normalize) -> list[str]:
    return [normalize(e.subject.subject_id) for e in erl.entities]


def properties(erl: ERL, normalize: Normalize) -> list[str]:
    return [normalize(r.link.property_id) for r in erl.relations]


def is_mixed(changes: Counter) -> bool:
    kinds = {change[0] for change in changes}
    return "+node" in kinds and "-node" in kinds


def noop_ged(start: ERL, target: ERL, expected: Counter, normalize: Normalize, ged_timeout: float) -> float | None:
    """normed_ged of the unchanged graph, the floor of the agent's."""
    if is_mixed(expected):
        # a removed node may be relabelled into an added one, cheaper than both
        return score_erl(target, start, normalize=normalize, ged_timeout=ged_timeout)["normed_ged"]
    # start and target differ by exactly these nodes and links, which is also their distance
    size = max(len(start.entities), len(target.entities)) + max(
        len(start.relations), len(target.relations)
    )
    return 1 - expected.total() / size


def score_edit(start: ERL, target: ERL, result: ERL, normalize: Normalize, ged_timeout: float = 20) -> dict:
    """Scores the agent's graph ``result`` (its identifiers are graph ids) for the edit from
    ``start`` to ``target``:

    - the metrics of the query-generation benchmark (score_erl) against the target graph
    - edit_*: F1 of the changes made against the changes asked for
    - exact: the result is isomorphic to the target
    - preserved: share of the elements to be kept that are still there, untouched
    - changed: whether the agent changed the graph at all
    - noop_*: what leaving the graph as it is would score, a floor for the graph metrics
    """
    check_erl(start, "start graph")
    check_erl(target, "target graph")
    check_erl(result, "result graph")
    ids = edit_graph_ids(start, target)
    start_shape, target_shape = shape(start, ids, normalize), shape(target, ids, normalize)
    result_shape = shape(result, {e.identifier: e.identifier for e in result.entities}, normalize)

    scores = score_erl(target, result, normalize=normalize, ged_timeout=ged_timeout)
    if not target.relations:
        # f1k scores 0 if nothing is expected, even if nothing was returned
        ok = float(not result.relations)
        scores.update(f1_score_rel=ok, precision_rel=ok, recall_rel=ok)

    # the target as reached from any renaming of interchangeable start nodes (removing either of
    # two equal leaves is the asked edit) and with any removed node reused for an added one of
    # its class (the same graph with fewer changes); the best match is scored
    made = edits_between(start_shape, result_shape)
    candidates = [
        renamed(renamed(target_shape, reuse), mapping)
        for reuse in reuses(start_shape, target_shape)
        for mapping in automorphisms(start_shape)
    ]
    expected = edits_between(start_shape, target_shape)
    (edit_f1, edit_precision, edit_recall), target_shape = max(
        ((f1_counts(edits_between(start_shape, t), made), t) for t in candidates),
        key=lambda scored: scored[0],
    )

    kept_nodes = set(start_shape.nodes.items()) & set(target_shape.nodes.items())
    kept_links = start_shape.links & target_shape.links
    still_there = len(kept_nodes & set(result_shape.nodes.items())) + (kept_links & result_shape.links).total()

    exact = nx.is_isomorphic(
        graph_from_erl(target, True, normalize),
        graph_from_erl(result, True, normalize),
        node_match=node_match,
        edge_match=edge_match,
    )
    target_properties = properties(target, normalize)
    return {
        **scores,
        "edit_f1": edit_f1,
        "edit_precision": edit_precision,
        "edit_recall": edit_recall,
        "exact": float(exact),
        "preserved": still_there / (len(kept_nodes) + kept_links.total()),
        "changed": float(start_shape != result_shape),
        "noop_normed_ged": noop_ged(start, target, expected, normalize, ged_timeout),
        "noop_f1_score": f1k(classes(target, normalize), classes(start, normalize))[0],
        "noop_f1_score_rel": (
            f1k(target_properties, properties(start, normalize))[0] if target.relations else 0.0
        ),
    }
