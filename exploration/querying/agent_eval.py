"""Shared parts of the agent evaluations: one agent turn, its history statistics and its graph.

Used by query-eval-agent.py and by the incremental-edit and QALD benchmarks in
../querying-diff. Needs backend/src on sys.path.
"""

import json
import time
from collections import Counter
from dataclasses import dataclass
from typing import Callable

from assistant.assistant_model import (
    EnrichedEntitiesRelations,
    EnrichedEntity,
    EnrichedRelation,
)

# the output items of one model response
MODEL_OUTPUT_TYPES = {"reasoning", "message", "function_call"}


def is_model_output(item: dict) -> bool:
    return item.get("type") in MODEL_OUTPUT_TYPES or item.get("role") == "assistant"


def count_llm_turns(history: list[dict]) -> int:
    """Model responses in the history: one response appends its output items contiguously,
    tool outputs and user messages separate them."""
    return sum(
        1
        for i, item in enumerate(history)
        if is_model_output(item) and (i == 0 or not is_model_output(history[i - 1]))
    )


def tool_call_counts(history: list[dict]) -> str:
    """JSON object of the number of calls per tool, in the order of their first call."""
    calls = [item for item in history if item.get("type") == "function_call"]
    return json.dumps(Counter(call.get("name", "") for call in calls))


def history_stats(history: list[dict]) -> dict:
    """Counts of the chat history: model turns (one per LLM response), tool calls, messages."""
    tool_calls = [item for item in history if item.get("type") == "function_call"]
    return {
        "n_llm_turns": count_llm_turns(history),
        "n_tool_calls": len(tool_calls),
        "n_user_messages": sum(1 for item in history if item.get("role") == "user"),
        "n_assistant_messages": sum(
            1
            for item in history
            if item.get("type") == "message" or item.get("role") == "assistant"
        ),
        "n_reasoning": sum(1 for item in history if item.get("type") == "reasoning"),
        "n_history_items": len(history),
        "tool_call_counts": tool_call_counts(history),
    }


@dataclass
class TurnOutcome:
    """How an agent turn ended, from the messages the session streamed."""

    # "completed", "max_steps", "cancelled" or "error"; None if the session sent no done
    done_reason: str | None
    # the last error message of the turn (an LLM failure, the step limit, ...)
    error: str | None
    n_tool_errors: int
    duration_s: float


def run_turn(session, content: str, on_message: Callable | None = None) -> TurnOutcome:
    """Runs one turn of an AgentSession to its end."""
    done_reason, error, tool_errors = None, None, 0
    started = time.monotonic()
    for message in session.run_turn(content=content):
        if on_message is not None:
            on_message(message)
        if message.type == "done":
            done_reason = message.reason
        elif message.type == "error":
            error = message.message
        elif message.type == "tool_call" and message.status == "error":
            tool_errors += 1
    return TurnOutcome(done_reason, error, tool_errors, time.monotonic() - started)


def graph_to_erl(tools, manman) -> EnrichedEntitiesRelations:
    """The agent's graph as ERL. The subjects/links the tools added keep their ontology data
    in tools.details, only others are looked up again."""
    entities = []
    for subject in tools.graph.subjects:
        subject_full = tools.details.subjects.get(subject.id)
        if subject_full is None:
            subject_full = subject.get_full(manman, load_properties=False)
        entities.append(
            EnrichedEntity(
                subject=subject_full, identifier=subject.id, constraints=[], type=subject.uri
            )
        )
    relations = []
    for link in tools.graph.links:
        link_full = tools.details.links.get(link.id)
        if link_full is None:
            link_full = link.get_full(manman)
        relations.append(
            EnrichedRelation(
                link=link_full,
                relation=link.uri,
                entity=link.from_subject_id,
                target=link.to_subject_id,
            )
        )
    return EnrichedEntitiesRelations(entities=entities, relations=relations)
