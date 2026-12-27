"""Shared helpers of the incremental-edit (diff) and QALD-9-plus benchmarks.

Import this module first: it loads the agents' settings and puts backend/src and
exploration/querying (eval_common) on the path.
"""

import csv
import json
import os
import re
import sys
import time
import traceback
import urllib.error
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Callable, Iterable

import dotenv

HERE = Path(__file__).resolve().parent
QUERYING = HERE.parent / "querying"
QUERIES = HERE / "queries"
RESULTS = HERE / "results"

# the AGENT_LLM_*_n of query-eval-agent.py; variables that are already set win
for env_file in (HERE / ".env", QUERYING / ".env"):
    dotenv.load_dotenv(env_file)
sys.path[:0] = [str(HERE), str(QUERYING), str(HERE.parent.parent / "backend" / "src")]

import pandas as pd
from tqdm import tqdm

from assistant.assistant_model import (
    AssistantLink,
    AssistantSubject,
    EnrichedEntitiesRelations,
    EnrichedEntity,
    EnrichedRelation,
    QueryGraph,
)
from assistant.progressive import slug
from eval_config import AgentConfig

csv.field_size_limit(sys.maxsize)

AGENT_VARS = {
    "model": "AGENT_LLM_MODEL",
    "base_url": "AGENT_LLM_BASE_URL",
    "api_key": "AGENT_LLM_API_KEY",
}


def agent_config(base: AgentConfig, n: int | None) -> AgentConfig:
    """``base`` with the settings of the n-th configured agent (AGENT_LLM_*_n), as in
    querying/slurm/slurm_eval_agentic.sh; None keeps the unsuffixed AGENT_LLM_*."""
    if n is None:
        return base
    values = {k: os.environ.get(f"{var}_{n}") for k, var in AGENT_VARS.items()}
    if not values["model"] and not values["base_url"]:
        raise SystemExit(
            f"Agent {n} is not configured: set AGENT_LLM_MODEL_{n} / AGENT_LLM_BASE_URL_{n}"
            f" in {QUERYING / '.env'} or the environment."
        )
    # like the slurm script, a setting without suffix does not leak into agent n
    values["model"] = values["model"] or None
    return base.model_copy(
        update={k: v for k, v in values.items() if v or k == "model"}
    )


def file_slug(name: str) -> str:
    return re.sub(r"[^\w.-]+", "_", name).strip("_")


# --- ERL <-> editor graph ---


def graph_ids(erl: EnrichedEntitiesRelations) -> dict[str, str]:
    """Graph id of every entity identifier, e.g. "person 1" -> "person_1"."""
    ids: dict[str, str] = {}
    for entity in erl.entities:
        base = candidate = slug(entity.identifier)
        n = 2
        while candidate in ids.values():
            candidate = f"{base}_{n}"
            n += 1
        ids[entity.identifier] = candidate
    return ids


def edit_graph_ids(start: EnrichedEntitiesRelations, target: EnrichedEntitiesRelations) -> dict[str, str]:
    """Graph ids of the nodes of an edit: start's entities, then the target's new ones in order.

    For an add the target contains the start, for a remove the start the target, so these are
    the ids of the larger graph; a mixed edit has nodes in neither alone.
    """
    known = {e.identifier for e in start.entities}
    union = list(start.entities) + [e for e in target.entities if e.identifier not in known]
    return graph_ids(EnrichedEntitiesRelations(entities=union, relations=[]))


def erl_to_graph(erl: EnrichedEntitiesRelations, ids: dict[str, str] | None = None) -> QueryGraph:
    ids = ids or graph_ids(erl)
    graph = QueryGraph(subjects=[], links=[])
    for entity in erl.entities:
        graph.add_subject(AssistantSubject.from_subject(entity.subject, id=ids[entity.identifier]))
    for relation in erl.relations:
        graph.add_link(
            AssistantLink.from_link(
                graph, relation.link, ids[relation.entity], ids[relation.target], id=""
            )
        )
    return graph


def load_graph(session, erl: EnrichedEntitiesRelations, ids: dict[str, str] | None = None):
    """Put ``erl`` into the session as if the editor had synced it, with its ontology data."""
    graph = erl_to_graph(erl, ids)
    session.sync_graph(graph)
    details = session.tools.details
    for subject, entity in zip(graph.subjects, erl.entities):
        details.subjects[subject.id] = entity.subject
    for link, relation in zip(graph.links, erl.relations):
        details.links[link.id] = relation.link


def graph_to_erl(tools, manman) -> EnrichedEntitiesRelations:
    """The agent's graph as ERL; ontology data comes from tools.details if it is there."""
    entities = [
        EnrichedEntity(
            subject=tools.details.subjects.get(s.id) or s.get_full(manman, load_properties=False),
            identifier=s.id,
            type=s.uri,
        )
        for s in tools.graph.subjects
    ]
    relations = [
        EnrichedRelation(
            link=tools.details.links.get(l.id) or l.get_full(manman),
            relation=l.uri,
            entity=l.from_subject_id,
            target=l.to_subject_id,
        )
        for l in tools.graph.links
    ]
    return EnrichedEntitiesRelations(entities=entities, relations=relations)


# --- services ---


def retried(send: Callable, tries: int = 5) -> Callable:
    """``send`` (an urlopen) repeated on rate limits, server errors and lost connections."""

    def with_retries(*args, **kwargs):
        for attempt in range(tries):
            try:
                return send(*args, **kwargs)
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                code = getattr(e, "code", None)
                if attempt == tries - 1 or (code is not None and code != 429 and code < 500):
                    raise
                print(f"SPARQL request failed ({e}), retrying", flush=True)
                time.sleep(2**attempt)

    return with_retries


def open_manman(config_id: str, setup):
    """The ManMan of a configuration, checked and with retried SPARQL requests.

    The backend turns failed requests into empty results, so a hiccup of the endpoint would
    be scored as a mistake of the agent; a stored schema of other data finds nothing at all.
    """
    import api.config  # sets a urlopen with a timeout
    import rdflib.plugins.stores.sparqlconnector as connector

    connector.urlopen = retried(connector.urlopen)
    manman = api.config.ManMan(config_id, setup)
    if not manman.guidance_man.schema_index().classes:
        raise SystemExit(f"No stored schema for {setup.name} ({setup.conn_str}), run ../querying/init-db.py")
    return manman


# --- agent runs ---

MODEL_OUTPUT_TYPES = {"reasoning", "message", "function_call"}


def _is_model_output(item: dict) -> bool:
    return item.get("type") in MODEL_OUTPUT_TYPES or item.get("role") == "assistant"


def run_agent(session, content: str) -> dict:
    """One agent turn; the run statistics (same columns as query-eval-agent.py)."""
    done_reason, tool_errors, error = None, 0, None
    started = time.monotonic()
    for message in session.run_turn(content=content):
        if message.type == "done":
            done_reason = message.reason
        elif message.type == "error":
            error = message.message
        elif message.type == "tool_call" and message.status == "error":
            tool_errors += 1
    history = session.agent.history
    calls = [item for item in history if item.get("type") == "function_call"]
    return {
        "n_llm_turns": sum(
            _is_model_output(item) and (i == 0 or not _is_model_output(history[i - 1]))
            for i, item in enumerate(history)
        ),
        "n_tool_calls": len(calls),
        "tool_call_counts": json.dumps(Counter(c.get("name", "") for c in calls)),
        "n_tool_errors": tool_errors,
        "done_reason": done_reason,
        "error": error,
        "duration_s": time.monotonic() - started,
        **{f"n_{k}": v for k, v in session.agent.usage.items()},
    }


def run_rows(
    rows: Iterable[dict],
    run: Callable[[dict], tuple[dict, list[dict] | None]],
    outfile: Path,
    history_file: Path | None = None,
    workers: int = 1,
):
    """Runs ``run(row) -> (result, history)`` per row, appending to ``outfile``.

    Rows are identified by ``row_id``; the ones already in ``outfile`` are skipped, so an
    aborted job continues where it stopped. A row that raises is reported and left out of
    the file, i.e. it is retried by the next start.
    """
    rows = list(rows)
    outfile.parent.mkdir(parents=True, exist_ok=True)
    results: list[dict] = []
    if outfile.exists():
        results = pd.read_csv(outfile).to_dict("records")
        done = {r["row_id"] for r in results}
        rows = [r for r in rows if r["row_id"] not in done]
        print(f"{outfile} has {len(done)} rows, {len(rows)} left")
    failed = 0
    with ThreadPoolExecutor(workers) as pool:
        # only this thread writes the files
        futures = {pool.submit(run, row): row["row_id"] for row in rows}
        try:
            for future in tqdm(as_completed(futures), total=len(futures)):
                try:
                    result, history = future.result()
                except Exception:
                    traceback.print_exc()
                    failed += 1
                    continue
                results.append(result)
                # rewritten as a whole (via a temporary file), later rows can bring new columns
                tmp = outfile.with_suffix(".tmp")
                pd.DataFrame(results).to_csv(tmp, index=False)
                tmp.replace(outfile)
                if history_file is not None and history is not None:
                    line = {"row_id": futures[future], "history": history}
                    with history_file.open("a") as f:
                        f.write(json.dumps(line, default=str) + "\n")
        except KeyboardInterrupt:
            pool.shutdown(cancel_futures=True)
            raise
    print(f"Done: {len(results)} rows in {outfile}, {failed} failed")
    return failed
