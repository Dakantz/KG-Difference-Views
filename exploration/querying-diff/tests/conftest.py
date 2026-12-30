"""Fixtures of the offline tests (fakes of backend/tests, no services).

    cd exploration/querying-diff && ../../backend/.venv/bin/python -m pytest -q
"""

import importlib.util
import os
import sys
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parents[1]  # querying-diff, with the scripts and bench/
BACKEND_TESTS = HERE.parents[1] / "backend" / "tests"
os.environ["ONSET_CONFIG"] = str(BACKEND_TESTS / "data" / "config.json")
sys.path[:0] = [str(HERE), str(BACKEND_TESTS)]

import bench  # noqa: E402,F401 (sets up the paths)
from agent.session import AgentSession  # noqa: E402
from assistant.assistant_model import EnrichedEntitiesRelations as ERL  # noqa: E402
from assistant.assistant_model import EnrichedEntity, EnrichedRelation  # noqa: E402
from eval_config import AgentConfig  # noqa: E402
from fakes import FakeManMan  # noqa: E402
from bench.services import Services  # noqa: E402

# the properties of the fake ontology's classes, to grow random trees with
CLASSES = {"Ship": ["homeport", "commander"], "Country": ["capital"], "Person": ["birthPlace"], "City": ["country"]}


def script(name: str):
    """A script with a dash in its name as module."""
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), HERE / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def up():
    pass


def services_up() -> Services:
    return Services(probe_endpoint=up, probe_llm=up)


@pytest.fixture
def services() -> Services:
    return services_up()


@pytest.fixture
def manman():
    man = FakeManMan()

    def build(session_id):
        config = AgentConfig(max_steps=8, constraint_tools=False)
        return AgentSession(session_id, man.llm, man.ontology_manager, man.guidance_man, config)

    man.build_agent_session = build
    return man


def entity(manman, identifier: str, cls: str) -> EnrichedEntity:
    return EnrichedEntity(identifier=identifier, type=cls.lower(), subject=manman.guidance_man.subject(cls))


def relation(manman, source: str, name: str, target: str) -> EnrichedRelation:
    return EnrichedRelation(entity=source, relation=name, target=target, link=manman.guidance_man.link(name))


@pytest.fixture
def full(manman) -> ERL:
    """ship 1 -homeport-> country, ship 1 -commander-> person, ship 2 -homeport-> country"""
    return ERL(
        entities=[
            entity(manman, "ship 1", "Ship"),
            entity(manman, "country", "Country"),
            entity(manman, "person", "Person"),
            entity(manman, "ship 2", "Ship"),
        ],
        relations=[
            relation(manman, "ship 1", "homeport", "country"),
            relation(manman, "ship 1", "commander", "person"),
            relation(manman, "ship 2", "homeport", "country"),
        ],
    )


class CachedTerms:
    """The fake ontology's subjects and links, looked up once (the in-memory SPARQL is slow)."""

    def __init__(self, manman):
        self.guidance_man = self
        self._guidance = manman.guidance_man
        self._subjects, self._links = {}, {}

    def subject(self, cls: str):
        if cls not in self._subjects:
            self._subjects[cls] = self._guidance.subject(cls)
        return self._subjects[cls]

    def link(self, name: str):
        if name not in self._links:
            self._links[name] = self._guidance.link(name)
        return self._links[name]


def random_tree(manman, seed: int, n: int) -> ERL:
    """A tree grown one node + link at a time, like choose_graph, with repeated classes."""
    rs = np.random.RandomState(seed)
    names = list(CLASSES)
    entities, relations, counts = [], [], {}
    for i in range(n):
        cls = names[rs.randint(len(names))]
        counts[cls] = counts.get(cls, 0) + 1
        identifier = f"{cls.lower()} {counts[cls]}"
        entities.append(entity(manman, identifier, cls))
        if i:
            other = entities[rs.randint(i)]
            prop = CLASSES[cls][rs.randint(len(CLASSES[cls]))]
            if rs.rand() < 0.5:
                relations.append(relation(manman, identifier, prop, other.identifier))
            else:
                relations.append(relation(manman, other.identifier, prop, identifier))
    return ERL(entities=entities, relations=relations)


@pytest.fixture(scope="session")
def terms() -> CachedTerms:
    return CachedTerms(FakeManMan())


@pytest.fixture(scope="session")
def trees(terms) -> list[ERL]:
    return [random_tree(terms, seed, 10) for seed in range(40)]


def as_result(erl: ERL, ids: dict) -> ERL:
    """``erl`` as the agent's graph would come back (identifiers are graph ids)."""
    return ERL(
        entities=[e.model_copy(update={"identifier": ids[e.identifier]}) for e in erl.entities],
        relations=[r.model_copy(update={"entity": ids[r.entity], "target": ids[r.target]}) for r in erl.relations],
    )
