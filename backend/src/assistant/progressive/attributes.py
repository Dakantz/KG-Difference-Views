"""Attribute values of the instances of a query graph's subject, one query per attribute.

Used by the attribute projection (POST /search/dim-reduce/attributes) and the cluster
search (clusters.py). Each attribute's values are fetched separately as distinct
(instance, value) pairs in the context of the graph, i.e. the graph's query with
``?subject <property> ?value`` added. Fetching the attributes one by one keeps a query of
many (multi-valued) attributes from multiplying its rows, and instances without a value
of an attribute are simply missing from its pairs.

Attributes (AttributeSpec):
- literal properties of a subject (number, date, boolean, string, rdfs:label), the
  ``ConstraintCandidate`` kinds of the progressive sampler;
- the instance of another subject of the graph (kind ``instance``);
- an outgoing object link of a subject to a new subject of the range class (kind
  ``link``, a progressive link ``Candidate``), whose values are the linked instances.

The graph's optional query props are left out of the context (they do not restrict it),
as are similarity links, vector sorts and aggregates (``counted_graph``).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from assistant.assistant_model import AssistantSubQueryType, QueryGraph, QueryPropSubQuery
from assistant.progressive.candidates import Candidate, ConstraintCandidate, graph_ids
from assistant.progressive.runners import Term, counted_graph
from assistant.progressive.values import split_prologue

if TYPE_CHECKING:
    from assistant.progressive.sampler import ProgressiveSampler

# subquery id of the fetched values (like the sampler's VALUE_ID)
ATTRIBUTE_VALUE_ID = "attribute_value"
# distinct (instance, value) pairs fetched per attribute at most
DEFAULT_PAIR_LIMIT = 200_000


@dataclass
class AttributeSpec:
    """An attribute whose values are fetched per instance of the counted subject."""

    key: str
    # number, date (ordered), boolean, string, label, instance, link (categorical)
    value_kind: str
    # subject the attribute belongs to (link: the subject it starts from)
    subject_id: str
    prop: str | None = None
    # literal range of prop (the property_type of the constraint subqueries)
    range_uri: str | None = None
    # link: the candidate link (and the class of the linked instances)
    link: Candidate | None = None

    @staticmethod
    def of_constraint(candidate: ConstraintCandidate) -> "AttributeSpec":
        return AttributeSpec(
            key=candidate.key,
            value_kind=candidate.value_kind,
            subject_id=candidate.subject_id,
            prop=candidate.prop,
            range_uri=candidate.range_uri,
        )

    @staticmethod
    def of_link(candidate: Candidate) -> "AttributeSpec":
        return AttributeSpec(
            key=f"link|{candidate.key}",
            value_kind="link",
            subject_id=candidate.from_id,
            prop=candidate.prop,
            link=candidate,
        )

    def constraint(self) -> ConstraintCandidate:
        return ConstraintCandidate(self.subject_id, self.value_kind, self.prop, self.range_uri)


def context_graph(graph: QueryGraph) -> QueryGraph:
    """The graph whose instances are described: ``counted_graph`` without optional query props."""
    context = counted_graph(graph)
    for subject in context.subjects:
        subject.subqueries = [
            sq
            for sq in subject.subqueries
            if not (sq.type == AssistantSubQueryType.QUERY_PROP and getattr(sq, "optional", None))
        ]
    return context


def pairs_query(
    sampler: "ProgressiveSampler", graph: QueryGraph, subject_id: str, value_id: str, limit: int
) -> str:
    """Distinct (instance of ``subject_id``, value of the graph id ``value_id``) pairs."""
    generated = graph.sparql(
        sampler.distribution_options(None, projection=[subject_id, value_id], order=False)
    )
    prologue, inner = split_prologue(generated.query)
    subject_var = generated.var_of("subject", subject_id)
    value_var = generated.var_of("subject", value_id) or generated.var_of("property", value_id)
    if subject_var is None or value_var is None:
        raise ValueError(f"no variables of {subject_id}/{value_id} in the generated query")
    inner = "\n".join("    " + line for line in inner.split("\n"))
    return f"{prologue}\nSELECT DISTINCT ?{subject_var} ?{value_var} WHERE {{\n  {{\n{inner}\n  }}\n}}\nLIMIT {limit}"


def attribute_query(
    sampler: "ProgressiveSampler", context: QueryGraph, subject_id: str, spec: AttributeSpec, limit: int
) -> str:
    """The pairs query of an attribute in the ``context`` graph (see context_graph)."""
    graph = context.model_copy(deep=True)
    if spec.value_kind == "link":
        _, modified = sampler.modification(graph, spec.link, taken=graph_ids(graph))
        target = next(s for s in modified.subjects if not graph.has_subject(s.id))
        return pairs_query(sampler, modified, subject_id, target.id, limit)
    if spec.prop is None:
        # the instance of another subject
        return pairs_query(sampler, graph, subject_id, spec.subject_id, limit)
    graph.get_subject_by_id(spec.subject_id).subqueries.append(
        QueryPropSubQuery(id=ATTRIBUTE_VALUE_ID, property_id=spec.prop)
    )
    return pairs_query(sampler, graph, subject_id, ATTRIBUTE_VALUE_ID, limit)


class AttributeValues(dict):
    """Values per instance; ``truncated`` if the pairs reached the limit (instances may lack values)."""

    truncated: bool = False


def fetch_attribute(
    sampler: "ProgressiveSampler",
    context: QueryGraph,
    subject_id: str,
    spec: AttributeSpec,
    timeout: float,
    limit: int = DEFAULT_PAIR_LIMIT,
) -> AttributeValues:
    """Values of an attribute per instance (full IRI without <>) of ``subject_id``, at most
    ``limit`` (instance, value) pairs (then ``truncated``)."""
    rows = sampler.run_select(attribute_query(sampler, context, subject_id, spec, limit), timeout)
    values = AttributeValues()
    values.truncated = len(rows) >= limit
    for instance, value in rows:
        if instance is None or value is None or not instance.iri:
            continue
        values.setdefault(instance.value, []).append(value)
    return values


def instance_key(sampler: "ProgressiveSampler", instance: str) -> str:
    """Full IRI (without <>) of an instance as the frontend's rows give it (n3 or prefixed)."""
    return sampler.expand(instance.strip())

