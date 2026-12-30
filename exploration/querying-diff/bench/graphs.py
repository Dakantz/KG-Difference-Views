"""ERLs (the benchmarks' query graphs) and the editor's QueryGraph.

The agent edits a QueryGraph whose node ids are slugs of the ERL's entity identifiers
("ship 1" -> "ship_1"); the agent's graph comes back as ERL via agent_eval.graph_to_erl.
"""

from assistant.assistant_model import (
    AssistantLink,
    AssistantSubject,
    EnrichedEntitiesRelations as ERL,
    QueryGraph,
)
from assistant.progressive import slug


def check_erl(erl: ERL, what: str = "graph") -> ERL:
    """``erl`` if its identifiers are unique and every relation connects two of its entities."""
    identifiers = [e.identifier for e in erl.entities]
    if len(set(identifiers)) != len(identifiers):
        raise ValueError(f"{what} has repeated entity identifiers: {identifiers}")
    known = set(identifiers)
    for relation in erl.relations:
        if not {relation.entity, relation.target} <= known:
            raise ValueError(
                f"{what}: relation {relation.entity} -{relation.relation}-> {relation.target}"
                f" connects an unknown entity (known: {identifiers})"
            )
    return erl


def graph_ids(erl: ERL) -> dict[str, str]:
    """Graph id of every entity identifier, e.g. "person 1" -> "person_1"; ids that would
    collide get a suffix _2, _3, ..."""
    ids: dict[str, str] = {}
    for entity in erl.entities:
        base = candidate = slug(entity.identifier)
        n = 2
        while candidate in ids.values():
            candidate = f"{base}_{n}"
            n += 1
        ids[entity.identifier] = candidate
    return ids


def edit_graph_ids(start: ERL, target: ERL) -> dict[str, str]:
    """Graph ids of the nodes of an edit: start's entities, then the target's new ones in order.

    For an add the target contains the start, for a remove the start the target, so these are
    the ids of the larger graph (those the add/remove runs were made with); a mixed edit has
    nodes in neither alone.
    """
    known = {e.identifier for e in start.entities}
    new = [e for e in target.entities if e.identifier not in known]
    return graph_ids(ERL(entities=[*start.entities, *new], relations=[]))


def erl_to_graph(erl: ERL, ids: dict[str, str] | None = None) -> QueryGraph:
    """The editor graph of ``erl``, its nodes named by ``ids`` (default graph_ids)."""
    ids = ids or graph_ids(erl)
    graph = QueryGraph(subjects=[], links=[])
    for entity in erl.entities:
        graph.add_subject(AssistantSubject.from_subject(entity.subject, id=ids[entity.identifier]))
    for relation in erl.relations:
        link = AssistantLink.from_link(
            graph, relation.link, ids[relation.entity], ids[relation.target], id=""
        )
        graph.add_link(link)
    return graph


def load_graph(session, erl: ERL, ids: dict[str, str] | None = None):
    """Puts ``erl`` into the agent session as if the editor had synced it, with its ontology
    data, so the agent's tools need not look it up again."""
    graph = erl_to_graph(erl, ids)
    session.sync_graph(graph)
    details = session.tools.details
    for subject, entity in zip(graph.subjects, erl.entities, strict=True):
        details.subjects[subject.id] = entity.subject
    for link, relation in zip(graph.links, erl.relations, strict=True):
        details.links[link.id] = relation.link
