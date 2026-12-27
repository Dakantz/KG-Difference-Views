"""Incremental query edits: derive them from sampled graphs, phrase them, score them.

A sample is a base graph of ``k_query`` nodes and an edit of ``k_diff`` steps, each adding
or removing one node together with its link:

- choose_graph() grows a tree one node + link at a time, so the first k nodes and k-1
  links of a (k_query + k_diff)-node graph are the base an ``add`` edit extends.
- ``remove`` takes k_diff leaves off the same base, one after the other.
- ``mixed`` does k_diff steps in random order, each adding the next sampled node or removing
  a leaf of the base, at least one of each (so k_diff >= 2).

The pure edits of one seed are nested: k_diff=2 is the k_diff=1 edit plus one more step.
Mixed ones are not, their order of adds and removes is drawn per k_diff.
"""

import itertools
import json
from collections import Counter
from dataclasses import dataclass, field

import networkx as nx
import numpy as np

from bench_common import edit_graph_ids
from assistant.assistant_model import EnrichedEntitiesRelations as ERL
from eval_common import edge_match, f1k, graph_from_erl, node_match, score_erl

K_QUERY = [2, 3, 5, 7]
K_DIFF = [1, 2, 3]
OPS = ["add", "remove", "mixed"]


def feasible(op: str, k_query: int, k_diff: int) -> bool:
    """Whether a condition can have edits: removals leave a node, mixed edits do both."""
    return op == "add" or (op == "remove" and k_diff < k_query) or (op == "mixed" and k_diff >= 2)


def conditions(ops=OPS) -> list[tuple[str, int, int]]:
    return [(op, q, d) for q in K_QUERY for d in K_DIFF for op in ops if feasible(op, q, d)]


@dataclass
class Edit:
    op: str
    start: ERL
    target: ERL
    # the added/removed (node identifier, relation) pairs in order
    steps: list[tuple[str, object]]
    # "add" or "remove" per step, all ``op`` for the pure edits
    step_ops: list[str] = field(default_factory=list)

    def __post_init__(self):
        self.step_ops = self.step_ops or [self.op] * len(self.steps)
        assert len(self.step_ops) == len(self.steps)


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


def mixed_order(k_query: int, k_diff: int, seed: int) -> list[str]:
    """Random order of adds and removes, at least one of each; uniform over the orders that can
    leave a base node (at most k_query - 1 removals)."""
    orders = [
        o for o in itertools.product(("add", "remove"), repeat=k_diff)
        if "add" in o and 0 < o.count("remove") < k_query
    ]
    return list(orders[np.random.RandomState([seed, k_query, k_diff]).randint(len(orders))])


def mixed_edit(full: ERL, k_query: int, k_diff: int, seed: int) -> Edit | None:
    """k_diff steps in random order: the adds are the next sampled nodes with their links (as in
    add_edit), the removes take leaves of the base (as in remove_edit).

    A removed node is never one added by the edit (that would cancel out) nor one a new node
    hangs on, so start and target are trees and every step can be done in the given order.
    None if the graph is too small, no leaf is left to remove, or the steps cancel out (the
    target is isomorphic to the start).
    """
    if k_diff < 2 or k_query < 2:
        return None
    order = mixed_order(k_query, k_diff, seed)
    n_add = order.count("add")
    if len(full.entities) < k_query + n_add:
        return None
    start, grown = prefix(full, k_query), prefix(full, k_query + n_add)
    added = list(zip(grown.entities[k_query:], grown.relations[k_query - 1 :]))
    new_ids = {e.identifier for e, _ in added}
    # the nodes the additions hang on
    anchors = {i for _, r in added for i in (r.entity, r.target)} - new_ids
    rs = np.random.RandomState([seed, k_query, k_diff, 1])
    entities, relations, steps = list(start.entities), list(start.relations), []
    additions = iter(added)
    for op in order:
        if op == "add":
            entity, link = next(additions)
            entities.append(entity)
            relations.append(link)
            steps.append((entity.identifier, link))
            continue
        degree = Counter(i for r in relations for i in (r.entity, r.target))
        leaves = [
            e for e in entities
            if degree[e.identifier] == 1 and e.identifier not in new_ids | anchors
        ]
        if not leaves:
            return None
        leaf = leaves[rs.randint(len(leaves))]
        link = next(r for r in relations if leaf.identifier in (r.entity, r.target))
        entities = [e for e in entities if e is not leaf]
        relations = [r for r in relations if r is not link]
        steps.append((leaf.identifier, link))
    # base nodes first, as in the other edits
    entities = [e for e in entities if e.identifier not in new_ids] + [e for e, _ in added]
    links = [l for _, l in added]
    relations = [r for r in relations if not any(r is l for l in links)] + links
    target = ERL(entities=entities, relations=relations)
    assert any(e.identifier not in new_ids for e in entities), "no base node left"
    same = lambda g: graph_from_erl(g, True)
    if nx.is_isomorphic(same(start), same(target), node_match=node_match, edge_match=edge_match):
        return None
    return Edit("mixed", start, target, steps, order)


def make_edit(op: str, full: ERL, k_query: int, k_diff: int, seed: int) -> Edit | None:
    if op == "add":
        return add_edit(full, k_query, k_diff)
    if op == "remove":
        return remove_edit(full, k_query, k_diff, seed)
    if op == "mixed":
        return mixed_edit(full, k_query, k_diff, seed)
    raise ValueError(f"unknown edit operation {op}")


# --- phrasing ---


def templated_text(edit: Edit) -> str:
    """Counterpart of erl_to_templated_query for an edit; elements that are already in the
    graph are "the", new ones "a new"."""
    known = {e.identifier for e in edit.start.entities}
    parts = []
    for (node, rel), op in zip(edit.steps, edit.step_ops):
        name = lambda i: f"the {i}" if i in known else f"a new {i}"
        fact = f"{name(rel.entity)} has a {rel.relation} with {name(rel.target)}"
        if op == "remove":
            fact = f"remove the {node}, where {fact}"
        elif edit.op == "mixed":
            fact = f"extend the query so that {fact}"
        parts.append(fact)
        known.add(node)
    return ("extend the query so that " if edit.op == "add" else "") + ", and ".join(parts)


def edit_prompt(edit: Edit) -> str:
    """The edit as JSON for the query generation model."""

    def facts(relations):
        return [{"entity": r.entity, "relation": r.relation, "target": r.target} for r in relations]

    if edit.op == "mixed":
        # one step after the other, each with its own operation
        change = {
            "operation": "mixed",
            "steps": [
                {"operation": op, "entity": node, "relation": facts([r])[0]}
                for (node, r), op in zip(edit.steps, edit.step_ops)
            ],
        }
    else:
        change = {
            "operation": edit.op,
            "entities": [node for node, _ in edit.steps],
            "relations": facts(r for _, r in edit.steps),
        }
    return json.dumps(
        {
            "current_query": {
                "entities": [e.identifier for e in edit.start.entities],
                "relations": facts(edit.start.relations),
            },
            "change": change,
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
        "- A mixed change lists steps, each adding or removing one entity with its relation. Ask for"
        " all of them in one message, in the given order.\n"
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
    {
        "role": "user",
        "content": '{"current_query": {"entities": ["person", "company", "place"], "relations": [{"entity": "company", "relation": "employs", "target": "person"}, {"entity": "person", "relation": "residence", "target": "place"}]}, "change": {"operation": "mixed", "steps": [{"operation": "remove", "entity": "place", "relation": {"entity": "person", "relation": "residence", "target": "place"}}, {"operation": "add", "entity": "university", "relation": {"entity": "person", "relation": "alma mater", "target": "university"}}]}}',
    },
    _assistant("leave out where the person lives, and add the university the employed person studied at"),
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
    ids = edit_graph_ids(start, target)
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

    if any(c[0] == "+node" for c in expected) and any(c[0] == "-node" for c in expected):
        # a mixed edit: a removed node may be relabelled into an added one, cheaper than both
        noop_ged = score_erl(target, start, normalize=normalize, ged_timeout=ged_timeout)["normed_ged"]
    else:
        # start and target differ by exactly these nodes and links, which is also their distance
        size = max(len(start.entities), len(target.entities)) + max(len(start.relations), len(target.relations))
        noop_ged = 1 - expected.total() / size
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
        "noop_normed_ged": noop_ged,
        "noop_f1_score": f1k(cls(target), cls(start))[0],
        "noop_f1_score_rel": f1k(rel(target), rel(start))[0] if target.relations else 0.0,
    }
