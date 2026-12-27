"""Incremental query edits: derive them from sampled graphs, phrase them, score them.

A sample is a base graph of ``k_query`` nodes and an edit of ``k_diff`` steps, each adding
or removing one node together with its link:

- choose_graph() grows a tree one node + link at a time, so the first k nodes and k-1
  links of a (k_query + k_diff)-node graph are the base an ``add`` edit extends.
- ``remove`` takes k_diff leaves off the same base, one after the other.

The edits of one seed are nested: k_diff=2 is the k_diff=1 edit plus one more step.
"""

import json
from collections import Counter
from dataclasses import dataclass

import networkx as nx
import numpy as np

from bench_common import graph_ids
from assistant.assistant_model import EnrichedEntitiesRelations as ERL
from eval_common import edge_match, f1k, graph_from_erl, node_match, score_erl

K_QUERY = [2, 3, 5, 7]
K_DIFF = [1, 2, 3]
OPS = ["add", "remove"]


@dataclass
class Edit:
    op: str
    start: ERL
    target: ERL
    # the added/removed (node identifier, relation) pairs in order
    steps: list[tuple[str, object]]


def prefix(erl: ERL, k: int) -> ERL:
    """The graph after its first k nodes were sampled."""
    part = ERL(entities=erl.entities[:k], relations=erl.relations[: k - 1])
    known = {e.identifier for e in part.entities}
    assert all({r.entity, r.target} <= known for r in part.relations), "not grown node by node"
    return part


def add_edit(full: ERL, k_query: int, k_diff: int) -> Edit | None:
    if len(full.entities) < k_query + k_diff:
        return None
    start, target = prefix(full, k_query), prefix(full, k_query + k_diff)
    new = target.entities[k_query:]
    return Edit("add", start, target, [(e.identifier, r) for e, r in zip(new, target.relations[k_query - 1 :])])


def remove_edit(full: ERL, k_query: int, k_diff: int, seed: int) -> Edit | None:
    """Removes leaves of the k_query-node base; at least one node is left."""
    if len(full.entities) < k_query or k_diff >= k_query:
        return None
    start = prefix(full, k_query)
    rs = np.random.RandomState([seed, k_query])
    entities, relations, steps = list(start.entities), list(start.relations), []
    for _ in range(k_diff):
        degree = Counter(i for r in relations for i in (r.entity, r.target))
        leaves = [e for e in entities if degree[e.identifier] == 1]
        leaf = leaves[rs.randint(len(leaves))]
        link = next(r for r in relations if leaf.identifier in (r.entity, r.target))
        entities = [e for e in entities if e is not leaf]
        relations = [r for r in relations if r is not link]
        steps.append((leaf.identifier, link))
    return Edit("remove", start, ERL(entities=entities, relations=relations), steps)


def make_edit(op: str, full: ERL, k_query: int, k_diff: int, seed: int) -> Edit | None:
    return add_edit(full, k_query, k_diff) if op == "add" else remove_edit(full, k_query, k_diff, seed)


# --- phrasing ---


def templated_text(edit: Edit) -> str:
    """Counterpart of erl_to_templated_query for an edit; elements that are already in the
    graph are "the", new ones "a new"."""
    known = {e.identifier for e in edit.start.entities}
    parts = []
    for node, rel in edit.steps:
        name = lambda i: f"the {i}" if i in known else f"a new {i}"
        fact = f"{name(rel.entity)} has a {rel.relation} with {name(rel.target)}"
        parts.append(fact if edit.op == "add" else f"remove the {node}, where {fact}")
        known.add(node)
    return ("extend the query so that " if edit.op == "add" else "") + ", and ".join(parts)


def edit_prompt(edit: Edit) -> str:
    """The edit as JSON for the query generation model."""

    def facts(relations):
        return [{"entity": r.entity, "relation": r.relation, "target": r.target} for r in relations]

    return json.dumps(
        {
            "current_query": {
                "entities": [e.identifier for e in edit.start.entities],
                "relations": facts(edit.start.relations),
            },
            "change": {
                "operation": edit.op,
                "entities": [node for node, _ in edit.steps],
                "relations": facts(r for _, r in edit.steps),
            },
        },
        ensure_ascii=False,
    )


def _assistant(text: str) -> dict:
    """An earlier answer as Responses API output item (llama.cpp rejects the short form)."""
    content = [{"type": "output_text", "text": text, "annotations": []}]
    return {"type": "message", "role": "assistant", "status": "completed", "content": content}


GENERATOR_MESSAGES = [
    {
        "role": "system",
        "content": "You write the messages of a user who edits a query over a knowledge graph in a chat."
        " You get the current query and the change the user wants. Write the one message that asks"
        " for exactly this change, in natural language.\n"
        "- Mention every added or removed entity and how it is related to the rest of the query.\n"
        "- If several entities have the same type, make clear which one is meant by its relations.\n"
        "- Keep the direction of the relations. Do not describe unchanged parts beyond what is needed"
        " to identify the entities.\n"
        "- No JSON, identifiers with numbers, explanations or quotes; answer with the message only.",
    },
    {
        "role": "user",
        "content": '{"current_query": {"entities": ["person", "company"], "relations": [{"entity": "company", "relation": "employs", "target": "person"}]}, "change": {"operation": "add", "entities": ["place"], "relations": [{"entity": "person", "relation": "residence", "target": "place"}]}}',
    },
    _assistant("also include the place where the employed person resides"),
    {
        "role": "user",
        "content": '{"current_query": {"entities": ["person", "company", "place"], "relations": [{"entity": "company", "relation": "employs", "target": "person"}, {"entity": "person", "relation": "residence", "target": "place"}]}, "change": {"operation": "remove", "entities": ["company"], "relations": [{"entity": "company", "relation": "employs", "target": "person"}]}}',
    },
    _assistant("I don't need the company employing the person anymore, drop it"),
]


# --- scoring ---


def _shape(erl: ERL, ids: dict[str, str], normalize) -> tuple[dict[str, str], Counter]:
    nodes = {ids[e.identifier]: normalize(e.subject.subject_id) for e in erl.entities}
    links = Counter(
        (ids[r.entity], normalize(r.link.property_id), ids[r.target]) for r in erl.relations
    )
    return nodes, links


def edits_between(start, end) -> Counter:
    """The changes from one graph to another; new nodes are known by their class, as their
    ids are arbitrary."""
    (nodes, links), (end_nodes, end_links) = start, end
    name = lambda i: i if i in nodes else f"new {end_nodes[i]}"
    changes = Counter(("-node", i) for i in nodes if i not in end_nodes)
    changes += Counter(("+node", c) for i, c in end_nodes.items() if i not in nodes)
    changes += Counter({("-link", *l): n for l, n in (links - end_links).items()})
    for (source, prop, target), n in (end_links - links).items():
        changes[("+link", name(source), prop, name(target))] += n
    return changes


def f1_counts(expected: Counter, found: Counter) -> tuple[float, float, float]:
    """(F1, precision, recall) of multisets; two empty ones agree."""
    if not expected and not found:
        return 1.0, 1.0, 1.0
    tp = (expected & found).total()
    if tp == 0:
        return 0.0, 0.0, 0.0
    p, r = tp / found.total(), tp / expected.total()
    return 2 * p * r / (p + r), p, r


def score_edit(start: ERL, target: ERL, result: ERL, normalize, ged_timeout=20) -> dict:
    """Scores the agent's graph (``result``, identifiers are graph ids).

    - the metrics of the query-generation benchmark (score_erl) against the target graph
    - edit_*: F1 of the changes made against the changes asked for
    - exact: the result is isomorphic to the target
    - preserved: share of the elements to be kept that are still there, untouched
    - noop_*: what leaving the graph as it is would score, a floor for the graph metrics
    """
    full = start if len(start.entities) >= len(target.entities) else target
    ids = graph_ids(full)
    start_shape, target_shape = _shape(start, ids, normalize), _shape(target, ids, normalize)
    result_shape = _shape(result, {e.identifier: e.identifier for e in result.entities}, normalize)

    scores = score_erl(target, result, normalize=normalize, ged_timeout=ged_timeout)
    if not target.relations:
        # f1k scores 0 if nothing is expected, even if nothing was returned
        ok = float(not result.relations)
        scores.update(f1_score_rel=ok, precision_rel=ok, recall_rel=ok)

    expected = edits_between(start_shape, target_shape)
    edit_f1, edit_p, edit_r = f1_counts(expected, edits_between(start_shape, result_shape))
    kept_nodes = set(start_shape[0].items()) & set(target_shape[0].items())
    kept_links = start_shape[1] & target_shape[1]
    still = len(kept_nodes & set(result_shape[0].items())) + (kept_links & result_shape[1]).total()

    size = len(full.entities) + len(full.relations)
    cls = lambda erl: [normalize(e.subject.subject_id) for e in erl.entities]
    rel = lambda erl: [normalize(r.link.property_id) for r in erl.relations]
    return {
        **scores,
        "edit_f1": edit_f1,
        "edit_precision": edit_p,
        "edit_recall": edit_r,
        "exact": float(
            nx.is_isomorphic(
                graph_from_erl(target, True, normalize),
                graph_from_erl(result, True, normalize),
                node_match=node_match,
                edge_match=edge_match,
            )
        ),
        "preserved": still / (len(kept_nodes) + kept_links.total()),
        "changed": float(start_shape != result_shape),
        # start and target differ by exactly these nodes and links, which is also their distance
        "noop_normed_ged": 1 - expected.total() / size,
        "noop_f1_score": f1k(cls(target), cls(start))[0],
        "noop_f1_score_rel": f1k(rel(target), rel(start))[0] if target.relations else 0.0,
    }
