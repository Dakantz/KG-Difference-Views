"""Cluster search: attributes (and combinations of them) of the knowledge graph that
recreate clusters the user drew on a 2D projection of a query's instances.

The request carries the query graph, its clustered subject and the cluster of each
plotted instance (-1: in no cluster). The instances of the request are the universe:
every rule is scored by the instances it keeps among them, against each cluster.

Attributes (assistant/progressive/attributes.py): every literal property of the graph's
typed subjects, the instance of every other subject and (``links``) every outgoing object
link not yet in the graph of every typed subject (the clustered one's first; subjects
fixed to an instance are left out, their links are the same for every instance),
enumerated like the progressive sampler's constraint and link candidates, but without
leaving out the properties the graph selects (query props: those are often what the
projection, and so the clusters, came from). Each attribute's
values are fetched in one query on the sampler's bounded pool (counts as in progressive
discovery: one endpoint query per attribute), and its rules are streamed as soon as they
are scored:
- ordered attributes (numbers, dates): ``> t`` keeps the instances with some value above
  t (their maximum), ``< t`` those with some value below t (their minimum), as the
  constraint subqueries do on multi-valued properties; every threshold between two
  distinct values is scored (one pass over the sorted values), t is the existing value
  next to the boundary;
- categorical attributes (strings, labels, booleans, instances, linked instances):
  ``= v`` keeps the instances with the value v, for the MAX_VALUES most common values of
  at least MIN_SUPPORT instances; links also ``exists`` (any linked instance).
A rule's score for a cluster: precision (share of the kept instances in the cluster),
recall (share of the cluster kept) and their harmonic mean F1. Per attribute and cluster,
the best rule of each direction/kind is streamed (if its F1 reaches ``min_f1``).

Combinations (``max_conditions`` > 1), once every attribute is in: per cluster, the
best single rules and the high-recall ones (the narrowest threshold that keeps
HIGH_RECALL of the cluster) are joined by AND in pairs, then the best pairs with a third
rule; a combination is kept if it is better than each of its parts (by MIN_GAIN F1).
Disjunctions are not searched (they are no constraints of the editor).

Every rule carries the operations that apply it to the request graph (constraint
subqueries, links to new subjects with an instance constraint), like a progressive
modification, and the indices of the universe's instances it keeps (``matched``), so the
frontend can show them on the projection.
"""

from __future__ import annotations

import enum
import threading
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Callable

import numpy as np
from pydantic import BaseModel, Field

from agent.protocol import GraphDetails
from assistant.assistant_model import (
    AssistantNumberConstraintType,
    AssistantStringConstraintType,
    AssistantSubQueryType,
    AssistantSubject,
    BooleanSubQuery,
    DateSubQuery,
    NumberSubQuery,
    Operation,
    OperationType,
    QueryGraph,
    StringSubQuery,
    SubjectSubQuery,
)
from assistant.progressive.attributes import (
    AttributeSpec,
    context_graph,
    fetch_attribute,
    instance_key,
)
from assistant.progressive.candidates import graph_ids
from assistant.progressive.concurrency import CancelToken, JobPool
from assistant.progressive.runners import Term
from assistant.progressive.values import ORDERED_KINDS, sort_key
from assistant.sparql_gen import format_number

if TYPE_CHECKING:
    from assistant.progressive.sampler import ProgressiveSampler

# categorical values scored per attribute (the most common), and the instances a value needs
MAX_VALUES = 500
MIN_SUPPORT = 2
# recall of the high-recall rules that seed the combinations
HIGH_RECALL = 0.9
# F1 a combination must gain over each of its parts
MIN_GAIN = 0.005
# single rules per cluster that are combined (best by F1, plus the high-recall ones)
COMBINATION_SEEDS = 16
HIGH_RECALL_SEEDS = 8
# pairs extended by a third condition
TRIPLE_SEEDS = 8
# the attribute fetches may take longer than a count
FETCH_TIMEOUT_FACTOR = 3


class ClusterSearchRequest(BaseModel):
    graph: QueryGraph
    # the clustered subject (graph id), None for the first subject
    subject_id: str | None = None
    # cluster (>= 0) of each plotted instance (n3, prefixed or full IRI), -1: no cluster
    assignments: dict[str, int]
    # names of the clusters, for the labels
    cluster_labels: dict[int, str] = Field({})
    # conditions of a rule at most (1: single attributes only)
    max_conditions: int = Field(2, ge=1, le=3)
    # also the instances linked from the graph's subjects (by links not in the graph)
    links: bool = True
    # combinations streamed per cluster and size
    rules_per_cluster: int = Field(10, ge=1, le=100)
    # rules of a lower F1 are not streamed
    min_f1: float = Field(0.2, ge=0, le=1)


class ConditionKind(str, enum.Enum):
    THRESHOLD = "threshold"
    CATEGORY = "category"
    LINK = "link"


class ClusterCondition(BaseModel):
    """One condition of a rule (a constraint of the query)."""

    id: str
    attribute_key: str
    attribute_label: str
    kind: ConditionKind
    # greater/less (thresholds), equals (categories), exists (any linked instance)
    operator: str
    # readable value (threshold, category, label of an instance)
    value: str | None = None
    label: str


class ClusterRule(BaseModel):
    id: str
    cluster: int
    conditions: list[ClusterCondition]
    label: str
    # applied to the request graph (like a progressive modification's)
    operations: list[Operation] = Field([])
    details: GraphDetails | None = None
    precision: float
    recall: float
    f1: float
    # kept instances of the universe, and those of them in the cluster
    support: int
    hits: int
    # indices (into the universe) of the kept instances
    matched: list[int] = Field([])


class ClusterInfo(BaseModel):
    cluster: int
    label: str
    size: int


class ClusterSearchSummary(BaseModel):
    # attributes scored, and the keys of those whose values could not be fetched
    attribute_count: int = 0
    failed: list[str] = Field([])
    # keys of the attributes whose values reached the row cap (rules may miss instances)
    truncated: list[str] = Field([])
    # instances of the universe found with values of any attribute
    found: int = 0
    query_count: int | None = None


class ClusterSearchResult(ClusterSearchSummary):
    universe: list[str] = Field([])
    clusters: list[ClusterInfo] = Field([])
    rules: list[ClusterRule] = Field([])


# --- streaming protocol (WS /{config_id}/clusters/ws, frontend/src/utils/clustering/protocol.ts)
# client -> server: search {request_id, request}, cancel {}
# server -> client, each with the request_id of its search message:
#     start     universe (the request's instance keys, in the order of ``matched``),
#               clusters and the number of attributes
#     rules     {depth, rules} rules of an attribute (depth 1) or combinations (depth 2, 3)
#     progress  {done, total} attributes scored (failed ones included)
#     done      the summary
#     error     {message}


class ClusterSearchStart(BaseModel):
    type: str = "start"
    request_id: str | None = None
    universe: list[str]
    clusters: list[ClusterInfo]
    attribute_count: int


class ClusterSearchRules(BaseModel):
    type: str = "rules"
    request_id: str | None = None
    depth: int
    rules: list[ClusterRule]


class ClusterSearchProgress(BaseModel):
    type: str = "progress"
    request_id: str | None = None
    done: int
    total: int


class ClusterSearchDone(ClusterSearchSummary):
    type: str = "done"
    request_id: str | None = None


@dataclass
class _Condition:
    """A condition before its operations are built: the instances it keeps."""

    id: str
    spec: AttributeSpec
    kind: ConditionKind
    operator: str
    mask: np.ndarray
    # the threshold or category (None: exists)
    term: Term | None = None
    # readable value, set when the condition is described
    value: str | None = None


@dataclass
class _Scored:
    conditions: list[_Condition]
    cluster: int
    mask: np.ndarray
    hits: int
    support: int
    precision: float
    recall: float
    f1: float

    @property
    def id(self) -> str:
        return f"{self.cluster}:" + " & ".join(sorted(c.id for c in self.conditions))


@dataclass
class _Seeds:
    """Per cluster: single rules that are combined."""

    best: list[_Scored] = field(default_factory=list)
    high_recall: list[_Scored] = field(default_factory=list)


def _score(mask: np.ndarray, in_cluster: np.ndarray, size: int) -> tuple[int, int, float, float, float]:
    support = int(mask.sum())
    hits = int((mask & in_cluster).sum())
    precision = hits / support if support else 0.0
    recall = hits / size if size else 0.0
    f1 = 2 * hits / (support + size) if support + size else 0.0
    return hits, support, precision, recall, f1


class ClusterSearch:
    """One search of a request (see the module docstring), on a metered sampler copy."""

    def __init__(
        self,
        sampler: "ProgressiveSampler",
        request: ClusterSearchRequest,
        emit: Callable[[BaseModel], None],
        token: CancelToken,
    ):
        self.sampler = sampler
        self.request = request
        self.emit = emit
        self.token = token
        graph = request.graph
        subject_id = request.subject_id or (graph.subjects[0].id if graph.subjects else None)
        if subject_id is None or not graph.has_subject(subject_id):
            raise ValueError(f"The clustered subject {subject_id} is not in the graph")
        self.subject_id = subject_id
        self.universe = list(request.assignments)
        if not self.universe:
            raise ValueError("No clustered instances")
        self.index = {instance_key(sampler, key): i for i, key in enumerate(self.universe)}
        self.labels = np.array([request.assignments[key] for key in self.universe], dtype=int)
        self.clusters = sorted({int(c) for c in self.labels if c >= 0})
        if not self.clusters:
            raise ValueError("No clusters to search for")
        self.members = {c: self.labels == c for c in self.clusters}
        self.sizes = {c: int(self.members[c].sum()) for c in self.clusters}
        self.n = len(self.universe)
        self.context = context_graph(graph)
        self.taken = graph_ids(graph)
        self.lock = threading.Lock()
        self.seeds = {c: _Seeds() for c in self.clusters}
        # per cluster: the pairs found, extended by a third condition
        self.pairs: dict[int, list[_Scored]] = {}
        self.found = np.zeros(self.n, dtype=bool)
        self.rules: list[ClusterRule] = []
        self.failed: list[str] = []
        self.truncated: list[str] = []

    # --- attributes ---

    def attributes(self) -> list[AttributeSpec]:
        """The attributes of the graph without its query props (see the module docstring)."""
        candidates_graph = self.context.model_copy(deep=True)
        for subject in candidates_graph.subjects:
            subject.subqueries = [sq for sq in subject.subqueries if sq.type != AssistantSubQueryType.QUERY_PROP]
        specs = [
            AttributeSpec.of_constraint(c)
            for c in self.sampler.constraint_candidates(candidates_graph, self.subject_id)
        ]
        if self.request.links:
            # the clustered subject's links first (they are fetched first)
            links = sorted(
                (c for c in self.sampler.candidates(candidates_graph, self.link_sources()) if c.from_id is not None),
                key=lambda c: c.from_id != self.subject_id,
            )
            specs += [AttributeSpec.of_link(c) for c in links]
        return specs

    def link_sources(self) -> list[str]:
        """Subjects whose links not in the graph are attributes: the clustered one and every
        other subject not fixed to an instance (its links would be the same for all)."""
        return [
            s.id
            for s in self.context.subjects
            if s.id == self.subject_id
            or not any(isinstance(sq, SubjectSubQuery) and sq.instance_id for sq in s.subqueries)
        ]

    def cluster_label(self, cluster: int) -> str:
        return self.request.cluster_labels.get(cluster) or f"Cluster {cluster + 1}"

    # --- single attributes ---

    def values(self, spec: AttributeSpec) -> dict[int, list[Term]]:
        timeout = FETCH_TIMEOUT_FACTOR * self.sampler.config.timeout
        fetched = fetch_attribute(self.sampler, self.context, self.subject_id, spec, timeout)
        if fetched.truncated:
            with self.lock:
                self.truncated.append(spec.key)
        return {i: terms for instance, terms in fetched.items() if (i := self.index.get(instance)) is not None}

    def ordered_rules(self, spec: AttributeSpec, values: dict[int, list[Term]]) -> dict[int, dict[str, list[_Scored]]]:
        """Per cluster and direction: the best threshold (by F1) and, if any, the high-recall
        one (the most precise of those keeping HIGH_RECALL of the cluster). Every boundary
        between two distinct values is scored by cumulative counts; only the chosen
        thresholds get a mask."""
        keyed: dict[int, list[tuple[object, Term]]] = {}
        for i, terms in values.items():
            pairs = [(k, t) for t in terms if (k := sort_key(spec.value_kind, t)) is not None]
            if pairs:
                keyed[i] = pairs
        rules: dict[int, dict[str, list[_Scored]]] = {c: {} for c in self.clusters}
        if len(keyed) < 2:
            return rules
        for operator in ("greater", "less"):
            # the instances' maxima (greater) or minima (less), from the kept end
            pick = max if operator == "greater" else min
            extreme = {i: pick(pairs, key=lambda p: p[0]) for i, pairs in keyed.items()}
            order = sorted(extreme, key=lambda i: extreme[i][0], reverse=operator == "greater")
            keys = [extreme[i][0] for i in order]
            # boundaries: the first p + 1 instances are kept, beyond the next distinct value
            boundaries = np.array([p for p in range(len(order) - 1) if keys[p] != keys[p + 1]], dtype=int)
            if len(boundaries) == 0:
                continue
            support = boundaries + 1
            ordered_labels = self.labels[np.array(order)]
            for cluster in self.clusters:
                size = self.sizes[cluster]
                hits = np.cumsum(ordered_labels == cluster)[boundaries]
                if not hits.any():
                    continue
                precision = hits / support
                recall = hits / size
                f1 = 2 * hits / (support + size)
                chosen = [int(np.lexsort((-precision, -f1))[0])]
                wide = np.flatnonzero((recall >= HIGH_RECALL) & (precision > size / self.n))
                if len(wide):
                    chosen.append(int(wide[np.argmax(precision[wide])]))
                found = []
                for b in chosen:
                    p = int(boundaries[b])
                    mask = np.zeros(self.n, dtype=bool)
                    mask[order[: p + 1]] = True
                    term = extreme[order[p + 1]][1]
                    condition = _Condition(
                        id=f"{spec.key}|{operator}|{term.value}", spec=spec, kind=ConditionKind.THRESHOLD,
                        operator=operator, mask=mask, term=term,
                    )
                    found.append(_Scored(
                        [condition], cluster, mask, int(hits[b]), int(support[b]),
                        float(precision[b]), float(recall[b]), float(f1[b]),
                    ))
                rules[cluster][operator] = found
        return rules

    def categorical_conditions(self, spec: AttributeSpec, values: dict[int, list[Term]]) -> list[_Condition]:
        by_value: dict[str, tuple[Term, list[int]]] = {}
        for i, terms in values.items():
            for term in {t.value: t for t in terms}.values():
                by_value.setdefault(term.value, (term, []))[1].append(i)
        frequent = sorted(
            (entry for entry in by_value.values() if len(entry[1]) >= MIN_SUPPORT),
            key=lambda entry: (-len(entry[1]), entry[0].value),
        )[:MAX_VALUES]
        kind = ConditionKind.LINK if spec.value_kind == "link" else ConditionKind.CATEGORY
        conditions = []
        for term, members in frequent:
            mask = np.zeros(self.n, dtype=bool)
            mask[members] = True
            conditions.append(_Condition(
                id=f"{spec.key}|equals|{term.value}", spec=spec, kind=kind, operator="equals", mask=mask, term=term,
            ))
        if spec.value_kind == "link" and values:
            mask = np.zeros(self.n, dtype=bool)
            mask[list(values)] = True
            conditions.append(_Condition(
                id=f"{spec.key}|exists", spec=spec, kind=kind, operator="exists", mask=mask,
            ))
        return conditions

    def score_attribute(self, spec: AttributeSpec) -> list[_Scored]:
        """The best rules of an attribute per cluster (one per direction/kind, if their F1
        reaches min_f1); its seeds of the combinations are stored."""
        values = self.values(spec)
        if not values:
            return []
        with self.lock:
            self.found[list(values)] = True
        best: list[_Scored] = []
        if spec.value_kind in ORDERED_KINDS:
            for cluster, directions in self.ordered_rules(spec, values).items():
                for found in directions.values():
                    best.append(found[0])
                    with self.lock:
                        self.seeds[cluster].best.append(found[0])
                        self.seeds[cluster].high_recall += found[1:]
            return [s for s in best if s.f1 >= self.request.min_f1]
        conditions = self.categorical_conditions(spec, values)
        for cluster in self.clusters:
            in_cluster, size = self.members[cluster], self.sizes[cluster]
            groups: dict[str, list[_Scored]] = {}
            for condition in conditions:
                hits, support, precision, recall, f1 = _score(condition.mask, in_cluster, size)
                if hits == 0:
                    continue
                scored = _Scored([condition], cluster, condition.mask, hits, support, precision, recall, f1)
                groups.setdefault(condition.operator, []).append(scored)
            for scored in groups.values():
                ranked = sorted(scored, key=lambda s: (-s.f1, -s.precision, s.id))
                best.append(ranked[0])
                wide = [s for s in scored if s.recall >= HIGH_RECALL and s.precision > size / self.n]
                with self.lock:
                    # a few of the best values are combined
                    self.seeds[cluster].best += ranked[:3]
                    if wide:
                        self.seeds[cluster].high_recall.append(max(wide, key=lambda s: s.precision))
        return [s for s in best if s.f1 >= self.request.min_f1]

    # --- combinations ---

    @staticmethod
    def compatible(conditions: list[_Condition], other: _Condition) -> bool:
        """Whether a condition adds something to the others: not one of them, not the same
        direction of the same attribute (a narrower threshold would subsume it)."""
        for condition in conditions:
            if condition.id == other.id:
                return False
            if condition.spec.key == other.spec.key and condition.kind == ConditionKind.THRESHOLD and condition.operator == other.operator:
                return False
        return True

    def combine(self, cluster: int, bases: list[_Scored], seeds: list[_Scored]) -> list[_Scored]:
        in_cluster, size = self.members[cluster], self.sizes[cluster]
        combined: dict[str, _Scored] = {}
        for base in bases:
            for seed in seeds:
                if not self.compatible(base.conditions, seed.conditions[0]):
                    continue
                mask = base.mask & seed.mask
                hits, support, precision, recall, f1 = _score(mask, in_cluster, size)
                if f1 < self.request.min_f1 or f1 < max(base.f1, seed.f1) + MIN_GAIN:
                    continue
                scored = _Scored(base.conditions + seed.conditions, cluster, mask, hits, support, precision, recall, f1)
                if scored.id not in combined:
                    combined[scored.id] = scored
        return sorted(combined.values(), key=lambda s: (-s.f1, -s.precision, s.id))

    def combinations(self):
        for depth in range(2, self.request.max_conditions + 1):
            rules = []
            for cluster in self.clusters:
                self.token.check()
                seeds = self.seeds[cluster]
                singles = {s.id: s for s in sorted(seeds.best, key=lambda s: -s.f1)[:COMBINATION_SEEDS]}
                for s in sorted(seeds.high_recall, key=lambda s: -s.precision)[:HIGH_RECALL_SEEDS]:
                    singles.setdefault(s.id, s)
                pool = list(singles.values())
                if depth == 2:
                    bases = pool
                else:
                    bases = self.pairs.get(cluster, [])[:TRIPLE_SEEDS]
                found = self.combine(cluster, bases, pool)[: self.request.rules_per_cluster]
                if depth == 2:
                    self.pairs[cluster] = found
                rules += found
            if rules:
                self.send_rules(depth, rules)

    # --- rules ---

    def describe(self, condition: _Condition):
        """Sets the readable value of a condition (labels of instances are looked up)."""
        if condition.value is not None or condition.term is None:
            return
        term = condition.term
        if term.iri:
            condition.value = self.sampler.label(f"<{term.value}>")
        elif condition.spec.value_kind == "number":
            try:
                condition.value = format_number(float(term.value))
            except ValueError:
                condition.value = term.value
        else:
            condition.value = term.value

    def attribute_label(self, spec: AttributeSpec) -> str:
        subject = self.request.graph.get_subject_by_id(spec.subject_id)
        if spec.prop is None:
            return subject.label
        prop = self.sampler.label(spec.prop)
        if spec.subject_id == self.subject_id:
            return prop
        return f"{subject.label}'s {prop}"

    def condition_label(self, condition: _Condition) -> str:
        attribute = self.attribute_label(condition.spec)
        match condition.operator:
            case "greater":
                return f"{attribute} > {condition.value}"
            case "less":
                return f"{attribute} < {condition.value}"
            case "exists":
                return f"has {attribute}"
        if condition.spec.value_kind in ("string", "label"):
            return f'{attribute} = "{condition.value}"'
        return f"{attribute} = {condition.value}"

    def operations(self, condition: _Condition) -> list[Operation]:
        """The operations of a condition on the request graph (new ids from ``taken``)."""
        spec, term = condition.spec, condition.term
        graph = self.request.graph
        if spec.value_kind == "link":
            modification, _ = self.sampler.modification(graph, spec.link, self.taken)
            operations = list(modification.operations)
            if term is not None:
                target = next(op.data for op in operations if isinstance(op.data, AssistantSubject))
                subquery = SubjectSubQuery(
                    id=self.sampler.new_id("instance", self.taken),
                    instance_id=f"<{term.value}>", instance_label=condition.value, property_type="owl:Thing",
                )
                operations.append(Operation(operation=OperationType.ADD, data=subquery, subject_id=target.id))
            return operations
        prop_label = self.sampler.label(spec.prop) if spec.prop else None
        base = dict(property_id=spec.prop, property_label=prop_label, property_type=spec.range_uri)
        if condition.kind == ConditionKind.THRESHOLD:
            operator = AssistantNumberConstraintType.GREATER if condition.operator == "greater" else AssistantNumberConstraintType.LESS
            if spec.value_kind == "number":
                subquery = NumberSubQuery(value=float(term.value), operator=operator, **base)
            else:
                subquery = DateSubQuery(value=term.value, operator=operator, **base)
        elif spec.value_kind == "instance":
            subquery = SubjectSubQuery(
                instance_id=f"<{term.value}>", instance_label=condition.value, property_type="owl:Thing"
            )
        elif spec.value_kind == "boolean":
            subquery = BooleanSubQuery(value=term.value.strip().lower() in ("true", "1"), **base)
        else:
            subquery = StringSubQuery(value=term.value, operator=AssistantStringConstraintType.EQUALS, **base)
        subquery.id = self.sampler.new_id(prop_label or "instance", self.taken)
        return [Operation(operation=OperationType.ADD, data=subquery, subject_id=spec.subject_id)]

    def rule(self, scored: _Scored) -> ClusterRule:
        with self.lock:
            iris = [c.term.value for c in scored.conditions if c.term is not None and c.term.iri]
            self.sampler.load_labels([f"<{iri}>" for iri in iris])
            for condition in scored.conditions:
                self.describe(condition)
            operations = [op for condition in scored.conditions for op in self.operations(condition)]
        details = GraphDetails()
        for operation in operations:
            data = operation.data
            if isinstance(data, AssistantSubject) and data.uri:
                if (subject := self.sampler.schema.subject(data.uri)) is not None:
                    details.subjects[data.id] = subject
            elif getattr(data, "from_subject_id", None) and getattr(data, "uri", None):
                if (link := self.sampler.schema.link(data.uri)) is not None:
                    details.links[data.id] = link
        conditions = [
            ClusterCondition(
                id=c.id,
                attribute_key=c.spec.key,
                attribute_label=self.attribute_label(c.spec),
                kind=c.kind,
                operator=c.operator,
                value=c.value,
                label=self.condition_label(c),
            )
            for c in scored.conditions
        ]
        return ClusterRule(
            id=scored.id,
            cluster=scored.cluster,
            conditions=conditions,
            label=" ∧ ".join(c.label for c in conditions),
            operations=operations,
            details=details,
            precision=round(scored.precision, 4),
            recall=round(scored.recall, 4),
            f1=round(scored.f1, 4),
            support=scored.support,
            hits=scored.hits,
            matched=np.flatnonzero(scored.mask).tolist(),
        )

    def send_rules(self, depth: int, scored: list[_Scored]):
        rules = [self.rule(s) for s in scored]
        with self.lock:
            self.rules += rules
        self.emit(ClusterSearchRules(depth=depth, rules=rules))

    # --- the search ---

    def run(self, pool: JobPool) -> ClusterSearchResult:
        specs = self.attributes()
        clusters = [ClusterInfo(cluster=c, label=self.cluster_label(c), size=self.sizes[c]) for c in self.clusters]
        self.emit(ClusterSearchStart(universe=self.universe, clusters=clusters, attribute_count=len(specs)))
        self.sampler.load_labels([s.prop for s in specs if s.prop] + [s.link.target_uri for s in specs if s.link and s.link.target_uri])
        progress = {"done": 0}

        def job(spec: AttributeSpec):
            def run() -> bool:
                self.token.check()
                best = self.score_attribute(spec)
                if best:
                    self.send_rules(1, sorted(best, key=lambda s: (-s.f1, s.id)))
                return True

            return run

        def done(spec: AttributeSpec):
            def callback(ok):
                with self.lock:
                    if ok is None:
                        self.failed.append(spec.key)
                    progress["done"] += 1
                    count = progress["done"]
                self.emit(ClusterSearchProgress(done=count, total=len(specs)))

            return callback

        timeout = 2 * FETCH_TIMEOUT_FACTOR * self.sampler.config.timeout
        pool.submit_all([job(s) for s in specs], timeout, [done(s) for s in specs])
        pool.join()
        self.token.check()
        if self.request.max_conditions > 1:
            self.combinations()
        summary = ClusterSearchSummary(
            attribute_count=len(specs),
            failed=sorted(self.failed),
            truncated=sorted(self.truncated),
            found=int(self.found.sum()),
            query_count=self.sampler.queries.count,
        )
        return ClusterSearchResult(
            **summary.model_dump(), universe=self.universe, clusters=clusters, rules=self.rules
        )


def search_clusters(
    sampler: "ProgressiveSampler",
    request: ClusterSearchRequest,
    emit: Callable[[BaseModel], None] | None = None,
    cancel: CancelToken | None = None,
) -> ClusterSearchResult:
    """Runs a cluster search, calling ``emit`` with each event of the protocol above (from
    the calling or a pool thread, one at a time). Raises ValueError for an invalid
    request (before any event) and SamplingCancelled once ``cancel`` is cancelled."""
    run = sampler.metered()
    token = cancel or CancelToken()
    lock = threading.Lock()

    def send(event: BaseModel):
        if emit is None:
            return
        with lock:
            if not token.cancelled:
                emit(event)

    search = ClusterSearch(run, request, send, token)
    pool = JobPool(run.config.parallelism, name="clusters")
    token.on_cancel(pool.cancel)
    try:
        result = search.run(pool)
    finally:
        pool.close()
    token.check()
    send(ClusterSearchDone(**ClusterSearchSummary(**result.model_dump(include=set(ClusterSearchSummary.model_fields))).model_dump()))
    return result
