"""Incremental query edits, derived from graphs sampled by the backend's choose_graph.

A sample is a base graph of ``k_query`` nodes and an edit of ``k_diff`` steps, each adding
or removing one node together with its link:

- choose_graph grows a tree one node + link at a time, so the first k nodes and k-1 links of
  a (k_query + k_diff)-node graph are the base that an ``add`` edit extends by the next ones.
- ``remove`` takes k_diff leaves off the same base, one after the other.
- ``mixed`` does k_diff steps in random order, each adding the next sampled node or removing
  a leaf of the base, at least one of each (so k_diff >= 2).

The pure edits of one seed are nested: k_diff=2 is the k_diff=1 edit plus one more step.
Mixed ones are not, their order of adds and removes is drawn per k_diff.
"""

import itertools
import sys
from collections import Counter
from dataclasses import dataclass
from typing import Callable, Iterator, NamedTuple

import networkx as nx
import numpy as np

from assistant.assistant_model import EnrichedEntitiesRelations as ERL
from assistant.assistant_model import EnrichedEntity, EnrichedRelation
from eval_common import edge_match, graph_from_erl, node_match

K_QUERY = [2, 3, 5, 7]
K_DIFF = [1, 2, 3]
OPS = ["add", "remove", "mixed"]
STEP_OPS = ("add", "remove")


def feasible(op: str, k_query: int, k_diff: int) -> bool:
    """Whether a condition can have edits: removals leave a node, mixed edits do both."""
    if op == "add":
        return True
    if op == "remove":
        return k_diff < k_query
    if op == "mixed":
        return k_diff >= 2
    raise ValueError(f"Unknown edit operation {op!r}, expected one of {OPS}")


def conditions(ops: list[str] = OPS) -> list[tuple[str, int, int]]:
    """The (op, k_query, k_diff) of the benchmark, ordered by k_query, k_diff, then op."""
    return [
        (op, k_query, k_diff)
        for k_query in K_QUERY
        for k_diff in K_DIFF
        for op in ops
        if feasible(op, k_query, k_diff)
    ]


class Step(NamedTuple):
    """One node added or removed together with the link that connects it."""

    op: str  # "add" or "remove"
    node: str  # entity identifier
    relation: EnrichedRelation


@dataclass
class Edit:
    op: str  # "add", "remove" or "mixed"
    start: ERL
    target: ERL
    steps: list[Step]

    def __post_init__(self):
        expected = {"add": {"add"}, "remove": {"remove"}, "mixed": set(STEP_OPS)}[self.op]
        if not self.steps or not {s.op for s in self.steps} <= expected:
            raise ValueError(f"Steps {[s.op for s in self.steps]} do not make a {self.op} edit")

    @property
    def step_ops(self) -> list[str]:
        return [step.op for step in self.steps]

    @property
    def added(self) -> list[str]:
        """Identifiers of the added nodes, in order."""
        return [step.node for step in self.steps if step.op == "add"]


def prefix(erl: ERL, k: int) -> ERL:
    """The graph after its first k nodes (and k - 1 links) were sampled."""
    part = ERL(entities=erl.entities[:k], relations=erl.relations[: k - 1])
    known = {e.identifier for e in part.entities}
    for relation in part.relations:
        if not {relation.entity, relation.target} <= known:
            raise ValueError("The graph was not grown node by node, its prefixes are no graphs")
    return part


def next_nodes(full: ERL, k_query: int, n: int) -> list[tuple[EnrichedEntity, EnrichedRelation]]:
    """The n nodes sampled after the base of k_query nodes, each with the link it came with."""
    grown = prefix(full, k_query + n)
    return list(zip(grown.entities[k_query:], grown.relations[k_query - 1 :], strict=True))


class GraphState:
    """The entities and relations of a graph while an edit is applied to it, step by step."""

    def __init__(self, erl: ERL):
        self.entities = list(erl.entities)
        self.relations = list(erl.relations)

    def add(self, entity: EnrichedEntity, relation: EnrichedRelation) -> Step:
        self.entities.append(entity)
        self.relations.append(relation)
        return Step("add", entity.identifier, relation)

    def leaves(self, protected: set[str] = frozenset()) -> list[EnrichedEntity]:
        """Entities with exactly one link, in graph order, except the protected ones."""
        degree = Counter(i for r in self.relations for i in (r.entity, r.target))
        return [
            e for e in self.entities if degree[e.identifier] == 1 and e.identifier not in protected
        ]

    def remove_leaf(self, leaf: EnrichedEntity) -> Step:
        link = next(r for r in self.relations if leaf.identifier in (r.entity, r.target))
        self.entities = [e for e in self.entities if e is not leaf]
        self.relations = [r for r in self.relations if r is not link]
        return Step("remove", leaf.identifier, link)

    def remove_random_leaf(self, rs: np.random.RandomState, protected: set[str] = frozenset()) -> Step | None:
        """Removes a uniformly drawn leaf; None if every leaf is protected."""
        leaves = self.leaves(protected)
        if not leaves:
            return None
        return self.remove_leaf(leaves[rs.randint(len(leaves))])

    def erl(self) -> ERL:
        return ERL(entities=self.entities, relations=self.relations)


def add_edit(full: ERL, k_query: int, k_diff: int) -> Edit | None:
    """Adds the next k_diff sampled nodes to the base; None if the graph is too small."""
    if len(full.entities) < k_query + k_diff:
        return None
    steps = [Step("add", e.identifier, r) for e, r in next_nodes(full, k_query, k_diff)]
    return Edit("add", prefix(full, k_query), prefix(full, k_query + k_diff), steps)


def remove_edit(full: ERL, k_query: int, k_diff: int, seed: int) -> Edit | None:
    """Removes k_diff random leaves of the base one after the other; at least one node is left.
    None if the graph is too small."""
    if k_diff >= k_query:
        raise ValueError(f"Removing {k_diff} of {k_query} nodes leaves no graph")
    if len(full.entities) < k_query:
        return None
    start = prefix(full, k_query)
    state = GraphState(start)
    rs = np.random.RandomState([seed, k_query])
    steps = [state.remove_random_leaf(rs) for _ in range(k_diff)]
    return Edit("remove", start, state.erl(), steps)


def mixed_orders(k_query: int, k_diff: int) -> list[tuple[str, ...]]:
    """The orders of adds and removes with at least one of each that leave a base node
    (at most k_query - 1 removals)."""
    return [
        order
        for order in itertools.product(STEP_OPS, repeat=k_diff)
        if "add" in order and 0 < order.count("remove") < k_query
    ]


def mixed_order(k_query: int, k_diff: int, seed: int) -> list[str]:
    """A uniformly drawn one of mixed_orders."""
    orders = mixed_orders(k_query, k_diff)
    rs = np.random.RandomState([seed, k_query, k_diff])
    return list(orders[rs.randint(len(orders))])


def isomorphic(a: ERL, b: ERL) -> bool:
    """Same shape with the same classes and properties (ontology ids as stored)."""
    return nx.is_isomorphic(
        graph_from_erl(a, True), graph_from_erl(b, True), node_match=node_match, edge_match=edge_match
    )


def mixed_edit(full: ERL, k_query: int, k_diff: int, seed: int) -> Edit | None:
    """k_diff steps in random order: the adds are the next sampled nodes with their links (as in
    add_edit), the removes take random leaves of the base (as in remove_edit).

    A removed node is never one added by the edit (that would cancel out) nor one a new node
    hangs on, so start and target are trees and every step can be done in the given order.
    None if the graph is too small, no leaf is left to remove, or the steps cancel out (the
    target is isomorphic to the start).
    """
    if k_diff < 2 or k_query < 2:
        raise ValueError(f"A mixed edit needs k_diff >= 2 and k_query >= 2, got {k_diff}, {k_query}")
    order = mixed_order(k_query, k_diff, seed)
    n_add = order.count("add")
    if len(full.entities) < k_query + n_add:
        return None
    start = prefix(full, k_query)
    additions = next_nodes(full, k_query, n_add)
    new_ids = {entity.identifier for entity, _ in additions}
    anchors = {i for _, r in additions for i in (r.entity, r.target)} - new_ids
    state = GraphState(start)
    rs = np.random.RandomState([seed, k_query, k_diff, 1])
    pending = iter(additions)
    steps = []
    for op in order:
        if op == "add":
            steps.append(state.add(*next(pending)))
            continue
        step = state.remove_random_leaf(rs, protected=new_ids | anchors)
        if step is None:
            return None
        steps.append(step)
    target = base_nodes_first(state, additions)
    if isomorphic(start, target):
        return None
    return Edit("mixed", start, target, steps)


def base_nodes_first(state: GraphState, additions: list[tuple[EnrichedEntity, EnrichedRelation]]) -> ERL:
    """The edited graph with the remaining base nodes and links first, then the added ones,
    as in the targets of add_edit."""
    new_ids = {entity.identifier for entity, _ in additions}
    new_links = [relation for _, relation in additions]
    entities = [e for e in state.entities if e.identifier not in new_ids]
    if not entities:
        raise AssertionError("A mixed edit removed every base node")
    relations = [r for r in state.relations if not any(r is link for link in new_links)]
    return ERL(
        entities=entities + [entity for entity, _ in additions], relations=relations + new_links
    )


def make_edit(op: str, full: ERL, k_query: int, k_diff: int, seed: int) -> Edit | None:
    """The edit of a condition on a sampled graph; None if the graph allows none."""
    if k_query < 1 or k_diff < 1 or not feasible(op, k_query, k_diff):
        raise ValueError(f"No edit condition: op={op}, k_query={k_query}, k_diff={k_diff}")
    if op == "add":
        return add_edit(full, k_query, k_diff)
    if op == "remove":
        return remove_edit(full, k_query, k_diff, seed)
    return mixed_edit(full, k_query, k_diff, seed)


# --- sampling over seeds ---

# choose(seed, max_nodes) -> graph, e.g. choose_graph of the backend; raises ValueError if the
# seed gives no graph
Choose = Callable[[int, int], ERL]


@dataclass
class Sample:
    seed: int
    k_query: int
    k_diff: int
    edit: Edit


def edits_of(full: ERL, seed: int, ops: list[str] = OPS) -> Iterator[Sample]:
    """The edits of every condition the graph allows."""
    for op, k_query, k_diff in conditions(ops):
        edit = make_edit(op, full, k_query, k_diff, seed)
        if edit is not None:
            yield Sample(seed, k_query, k_diff, edit)


def sample_edits(choose: Choose, n_examples: int, max_seeds: int, ops: list[str] = OPS) -> Iterator[Sample]:
    """Distinct edits, ``n_examples`` per condition, seed by seed.

    One graph per seed is enough for all conditions. A seed whose graph stops growing early
    still serves the smaller ones. The edits of one op do not depend on the other ops sampled
    (an add/remove never has the start and target of a mixed edit, and every condition stops
    at n_examples), so adding an op leaves the others as they were.
    """
    for op in ops:
        feasible(op, 2, 2)  # raises for unknown ops
    wanted = conditions(ops)
    counts = Counter()
    seen: set[tuple[str, str]] = set()
    for seed in range(max_seeds):
        if all(counts[condition] >= n_examples for condition in wanted):
            return
        try:
            full = choose(seed, max(K_QUERY) + max(K_DIFF))
        except ValueError as e:
            # choose_graph found no starting link for this seed
            print(f"seed {seed}: {e}")
            continue
        check_tree(full, f"graph of seed {seed}")
        for sample in edits_of(full, seed, ops):
            condition = (sample.edit.op, sample.k_query, sample.k_diff)
            key = (sample.edit.start.model_dump_json(), sample.edit.target.model_dump_json())
            if counts[condition] >= n_examples or key in seen:
                continue
            seen.add(key)
            counts[condition] += 1
            yield sample
    print(f"Only {dict(counts)} after {max_seeds} seeds", file=sys.stderr)


def check_tree(erl: ERL, what: str):
    """Raises unless ``erl`` is a tree grown node by node as choose_graph grows it: unique
    identifiers, and link i attaches node i + 1 to one of the nodes before it."""
    identifiers = [e.identifier for e in erl.entities]
    if len(set(identifiers)) != len(identifiers):
        raise ValueError(f"{what} has repeated entity identifiers: {identifiers}")
    if len(erl.relations) != max(len(identifiers) - 1, 0):
        raise ValueError(f"{what} has {len(identifiers)} nodes but {len(erl.relations)} links")
    for i, relation in enumerate(erl.relations):
        new, before = identifiers[i + 1], set(identifiers[: i + 1])
        ends = {relation.entity, relation.target}
        if len(ends) != 2 or new not in ends or not ends - {new} <= before:
            raise ValueError(f"{what}: link {i} does not attach node {new} to the nodes before it")
