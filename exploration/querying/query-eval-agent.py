# %%
import os
import sys
import dotenv

env_path = os.path.join(os.path.dirname(__file__), ".env")
dotenv.load_dotenv(env_path)
print("Loaded environment variables from", env_path)
sys.path.insert(0, os.path.abspath("../../"))
sys.path.append(os.path.abspath("../../backend/src"))
sys.path.append(os.path.abspath("backend/src"))

# %%
import json
import time
from collections import Counter

import pandas as pd

from backend.src.api import ManMan
from backend.src.eval_config import ALL_CONFIG_MAP, get_config
from backend.src.explorative.llm_query import (
    EnrichedEntitiesRelations,
    EnrichedEntity,
    EnrichedRelation,
)
from backend.src.agent.graph_tools import GraphEditorTools
from eval_common import base_arg_parser, load_examples, run_evals, score_erl

# %%
args = base_arg_parser(ALL_CONFIG_MAP.keys()).parse_args()

setup = get_config(args.dataset, args.cfg_idx)
generated_queries = load_examples(
    setup.name, EnrichedEntitiesRelations.model_validate_json
)
setup.agent.max_steps = generated_queries["n_nodes"].max() * 2
# the evaluation compares subjects and links only, so the agent gets no constraint tools
setup.agent.constraint_tools = False
man_man = ManMan(
    config_id=args.dataset,
    eval_cfg=setup,
)
# the served model if AGENT_LLM_MODEL is unset, so the outputs of different agents differ
agent_model = man_man.agent_llm.model
print("Running agent", agent_model, "against", setup.agent.base_url)


def graph_to_erl(tools: GraphEditorTools) -> EnrichedEntitiesRelations:
    """The agent's graph as ERL; the subjects/links the tools added keep their
    ontology data in tools.details, only others are looked up again."""
    graph = tools.graph
    entities = []
    for subject in graph.subjects:
        subject_full = tools.details.subjects.get(subject.id)
        if subject_full is None:
            subject_full = subject.get_full(man_man, load_properties=False)
        entities.append(
            EnrichedEntity(
                subject=subject_full,
                identifier=subject.id,
                constraints=[],
                type=subject.uri,
            )
        )
    links = []
    for relation in graph.links:
        relation_full = tools.details.links.get(relation.id)
        if relation_full is None:
            relation_full = relation.get_full(man_man)
        links.append(
            EnrichedRelation(
                link=relation_full,
                relation=relation.uri,
                entity=relation.from_subject_id,
                target=relation.to_subject_id,
            )
        )
    return EnrichedEntitiesRelations(
        entities=entities,
        relations=links,
    )


# %%
# the complete chat history per query, written next to the scores (run_eval appends)
history_rows: list[dict] = []
history_file: str | None = None

MODEL_OUTPUT_TYPES = {"reasoning", "message", "function_call"}


def is_model_output(item: dict) -> bool:
    return item.get("type") in MODEL_OUTPUT_TYPES or item.get("role") == "assistant"


def history_stats(history: list[dict]) -> dict:
    """Counts of the chat history: model turns (one per LLM response), tool calls, messages."""
    tool_calls = [item for item in history if item.get("type") == "function_call"]
    # one LLM response appends its output items contiguously, tool outputs/user messages separate them
    llm_turns = sum(
        1
        for i, item in enumerate(history)
        if is_model_output(item) and (i == 0 or not is_model_output(history[i - 1]))
    )
    return {
        "n_llm_turns": llm_turns,
        "n_tool_calls": len(tool_calls),
        "n_user_messages": sum(1 for item in history if item.get("role") == "user"),
        "n_assistant_messages": sum(
            1
            for item in history
            if item.get("type") == "message" or item.get("role") == "assistant"
        ),
        "n_reasoning": sum(1 for item in history if item.get("type") == "reasoning"),
        "n_history_items": len(history),
        "tool_call_counts": json.dumps(
            Counter(call.get("name", "") for call in tool_calls)
        ),
    }


def run_eval(query: pd.Series):
    target_erl: EnrichedEntitiesRelations = query["erl_loaded"]
    query_string: str = query["response"]
    session = man_man.build_agent_session(f"test_{query_string}")
    print(
        f"Running query {query_string} with {len(target_erl.entities)} nodes and {len(target_erl.relations)} edges"
    )
    done_reason = None
    tool_errors = 0
    started = time.monotonic()
    for resp in session.run_turn(
        content=query_string,
    ):
        if getattr(resp, "delta", None):
            print(resp.delta, end="")
        if resp.type == "done":
            done_reason = resp.reason
        elif resp.type == "tool_call" and resp.status == "error":
            tool_errors += 1
    duration = time.monotonic() - started
    print(f"Query {query_string} completed ({done_reason})")
    history = session.agent.history
    stats = {
        **history_stats(history),
        "n_tool_errors": tool_errors,
        "done_reason": done_reason,
        "duration_s": duration,
        # summed over all LLM calls, so input tokens count the context once per step
        **{f"n_{k}": v for k, v in session.agent.usage.items()},
    }
    history_rows.append(
        {
            "query_idx": query.name,
            "query": query_string,
            "model": setup.model_id,
            "agent_model": agent_model,
            "cfg_name": setup.name,
            **stats,
            "history": json.dumps(history, default=str),
        }
    )
    if history_file is not None:
        pd.DataFrame(history_rows).to_csv(history_file)
    # convert the graph to the erl format and compare with the expected erl
    erl_result = graph_to_erl(session.tools)
    return [
        {
            **score_erl(
                target_erl, erl_result, normalize=man_man.ontology_manager.to_prefix
            ),
            "model": setup.model_id,
            "agent_model": agent_model,
            "cfg_name": setup.name,
            "stage": "agent",
            **{k: v for k, v in stats.items() if k != "tool_call_counts"},
        }
    ]


if __name__ == "__main__":
    print("Running evals with setup", setup)
    suffix = f"{setup.name}_agent_{agent_model.replace('/', '_')}.csv"
    output_file = f"results/eval_results_{suffix}"
    history_file = f"results/eval_history_{suffix}"
    run_evals(generated_queries.iloc[: args.n_samples], run_eval, outfile=output_file)
