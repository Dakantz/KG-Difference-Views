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

import pandas as pd

from backend.src.api import ManMan
from backend.src.eval_config import ALL_CONFIG_MAP, get_config
from backend.src.explorative.llm_query import EnrichedEntitiesRelations
from agent_eval import graph_to_erl, history_stats, run_turn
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


# %%
# the complete chat history per query, written next to the scores (run_eval appends)
history_rows: list[dict] = []
history_file: str | None = None


def print_delta(message):
    if getattr(message, "delta", None):
        print(message.delta, end="")

def run_eval(query: pd.Series):
    target_erl: EnrichedEntitiesRelations = query["erl_loaded"]
    query_string: str = query["response"]
    session = man_man.build_agent_session(f"test_{query_string}")
    print(
        f"Running query {query_string} with {len(target_erl.entities)} nodes and {len(target_erl.relations)} edges"
    )
    outcome = run_turn(session, query_string, on_message=print_delta)
    print(f"Query {query_string} completed ({outcome.done_reason})")
    history = session.agent.history
    stats = {
        **history_stats(history),
        "n_tool_errors": outcome.n_tool_errors,
        "done_reason": outcome.done_reason,
        "duration_s": outcome.duration_s,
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
    erl_result = graph_to_erl(session.tools, man_man)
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
