"""Runs an agent on the incremental-edit queries (diffgen.py).

The agent starts from the base graph, as if the user had it open in the editor, and gets the
edit as its message. Results go to results/diff_results_<KG>_agent_<model>.csv (resumed by
row_id), the chat histories to results/diff_history_<KG>_agent_<model>.jsonl.

    python diff-eval-agent.py --dataset dbpedia --agent 3
"""

import argparse
from functools import partial

from bench import RESULTS  # first: sets up sys.path for the backend imports
from bench.common import agent_config, file_slug

from agent_eval import graph_to_erl
from assistant.assistant_model import EnrichedEntitiesRelations as ERL
from bench.diff.queries import load_queries, queries_path
from bench.diff.scoring import score_edit
from bench.graphs import edit_graph_ids, load_graph
from bench.runs import run_agent, run_rows
from bench.services import Services, open_manman

# the query columns a resumed results file must agree on
QUERY_COLUMNS = ("response", "start_erl", "erl")


def evaluate(row: dict, manman, info: dict, services: Services) -> tuple[dict, list[dict]]:
    """Runs the agent on one edit and scores its graph."""
    start, target = ERL.model_validate_json(row["start_erl"]), ERL.model_validate_json(row["erl"])
    with services.watching_sparql():
        session = manman.build_agent_session(row["row_id"])
        load_graph(session, start, edit_graph_ids(start, target))
        stats = run_agent(session, row["response"], services)
        result = graph_to_erl(session.tools, manman)
    scores = score_edit(start, target, result, manman.ontology_manager.to_prefix)
    return {**row, **info, "stage": "agent", **scores, **stats}, session.agent.history


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dataset", default="dbpedia")
    parser.add_argument("--agent", type=int, default=None, help="n of the AGENT_LLM_*_n to run, default AGENT_LLM_*")
    parser.add_argument("--n_samples", type=int, default=None, help="random subset, e.g. for a smoke test")
    parser.add_argument("--workers", type=int, default=1, help="parallel runs, at most the slots of the LLM server")
    args = parser.parse_args()
    if args.n_samples is not None and args.n_samples < 1:
        parser.error("--n_samples must be at least 1")
    return args


def main():
    args = parse_args()

    from eval_config import get_config

    setup = get_config(args.dataset)
    setup.agent = agent_config(setup.agent, args.agent)
    queries = load_queries(queries_path(setup.name))
    # as in query-eval-agent.py: only subjects and links are compared
    setup.agent.max_steps = int(queries["n_nodes"].max()) * 2
    setup.agent.constraint_tools = False
    if args.n_samples:
        queries = queries.sample(min(args.n_samples, len(queries)), random_state=42)
    manman = open_manman(args.dataset, setup)
    services = Services.of(setup.sparql_endpoint, manman.agent_llm)
    model = manman.agent_llm.model
    print("Running agent", model, "against", setup.agent.base_url)
    info = {"cfg_name": setup.name, "agent_model": model}
    name = f"{file_slug(setup.name)}_agent_{file_slug(model)}"
    run_rows(
        queries.to_dict("records"),
        partial(evaluate, manman=manman, info=info, services=services),
        RESULTS / f"diff_results_{name}.csv",
        RESULTS / f"diff_history_{name}.jsonl",
        args.workers,
        check_columns=QUERY_COLUMNS,
    )


if __name__ == "__main__":
    main()
