"""Runs an agent on the incremental-edit queries (diffgen.py).

The agent starts from the base graph, as if the user had it open in the editor, and gets the
edit as its message. Results go to results/diff_results_<KG>_agent_<model>.csv.

    python diff-eval-agent.py --dataset dbpedia --agent 3
"""

import argparse

from bench_common import (  # first, sets up the path
    QUERIES,
    RESULTS,
    agent_config,
    file_slug,
    graph_ids,
    graph_to_erl,
    load_graph,
    run_agent,
    run_rows,
)

import pandas as pd

from assistant.assistant_model import EnrichedEntitiesRelations as ERL
from diff_ops import score_edit


def evaluate(row: dict, manman, info: dict) -> tuple[dict, list[dict]]:
    start, target = ERL.model_validate_json(row["start_erl"]), ERL.model_validate_json(row["erl"])
    full = start if len(start.entities) >= len(target.entities) else target
    session = manman.build_agent_session(row["row_id"])
    load_graph(session, start, graph_ids(full))
    stats = run_agent(session, row["response"])
    result = graph_to_erl(session.tools, manman)
    scores = score_edit(start, target, result, manman.ontology_manager.to_prefix)
    return {**row, **info, "stage": "agent", **scores, **stats}, session.agent.history


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dataset", default="dbpedia")
    parser.add_argument("--agent", type=int, default=None, help="n of the AGENT_LLM_*_n to run, default AGENT_LLM_*")
    parser.add_argument("--n_samples", type=int, default=None, help="random subset, e.g. for a smoke test")
    parser.add_argument("--workers", type=int, default=1, help="parallel runs, at most the slots of the LLM server")
    args = parser.parse_args()

    from api.config import ManMan
    from eval_config import get_config

    setup = get_config(args.dataset)
    setup.agent = agent_config(setup.agent, args.agent)
    queries = pd.read_csv(QUERIES / f"diff_queries_{file_slug(setup.name)}.csv").fillna("")
    # as in query-eval-agent.py: only subjects and links are compared
    setup.agent.max_steps = int(queries["n_nodes"].max()) * 2
    setup.agent.constraint_tools = False
    if args.n_samples:
        queries = queries.sample(args.n_samples, random_state=42)
    manman = ManMan(args.dataset, setup)
    model = manman.agent_llm.model
    print("Running agent", model, "against", setup.agent.base_url)
    info = {"cfg_name": setup.name, "agent_model": model}
    name = f"{file_slug(setup.name)}_agent_{file_slug(model)}"
    run_rows(
        queries.to_dict("records"),
        lambda row: evaluate(row, manman, info),
        RESULTS / f"diff_results_{name}.csv",
        RESULTS / f"diff_history_{name}.jsonl",
        args.workers,
    )


if __name__ == "__main__":
    main()
