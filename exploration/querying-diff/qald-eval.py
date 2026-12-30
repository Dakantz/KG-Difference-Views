"""Runs QALD-9-plus over DBpedia, with the agent or the constrained LLM pipeline.

The predicted graph is executed as the editor would and its answers are compared with the gold
answers: those the gold query has on this endpoint (its DBpedia version differs from the
dataset's) and those of the dataset. Results: results/qald_results_<split>_<system>_<model>.csv
(resumed by row_id), chat histories in results/qald_history_<split>_<system>_<model>.jsonl.

    python qald-eval.py --system agent --agent 3
    python qald-eval.py --system constrained --cfg_idx 0
"""

import argparse
from dataclasses import dataclass, field
from functools import partial

from bench import RESULTS  # first: sets up sys.path for the backend imports
from bench.common import agent_config, file_slug

from agent.llm import message_text
from assistant.assistant_model import QueryGraph
from bench.graphs import erl_to_graph
from bench.qald.gold import SPLITS, load_questions
from bench.qald.scoring import QUESTION_PROMPT, score_graph
from bench.runs import run_agent, run_rows
from bench.services import Services, open_manman

# the question columns a resumed results file must agree on
QUESTION_COLUMNS = ("response", "sparql")


@dataclass
class Prediction:
    graph: QueryGraph
    # the system's final message, which may name the answer
    text: str
    stats: dict
    history: list[dict] | None = field(default=None)


class AgentSystem:
    """Our agent, from an empty graph, with its constraint tools."""

    def __init__(self, manman, services: Services):
        self.manman = manman
        self.services = services

    def predict(self, row: dict) -> Prediction:
        session = self.manman.build_agent_session(f"qald_{row['row_id']}")
        stats = run_agent(session, QUESTION_PROMPT.format(question=row["response"]), self.services)
        history = session.agent.history
        final = history[-1] if history[-1].get("type") == "message" else {}
        return Prediction(session.graph, message_text(final), stats, history)


class ConstrainedSystem:
    """The constrained LLM pipeline (explorative/llm_query.py) with the configuration's local model."""

    def __init__(self, manman):
        from explorative.llm_query import LLMQuery

        self.llm_query = LLMQuery(manman.guidance_man, max_tokens=4096)

    def predict(self, row: dict) -> Prediction:
        # a question the pipeline fails on is an unanswered one, not a missing one
        try:
            progress = self.llm_query.run_query(query=row["response"], enable_cache=False)
            graph, error = erl_to_graph(progress.enriched_relations), None
        except Exception as e:
            graph, error = QueryGraph(subjects=[], links=[]), f"{type(e).__name__}: {e}"
        return Prediction(graph, "", {"error": error})


def evaluate(
    row: dict, system, manman, info: dict, timeout: float, services: Services
) -> tuple[dict, list[dict] | None]:
    """Predicts the graph of a question and scores its answers; not scored if the endpoint
    failed meanwhile (bench/services.py)."""
    with services.watching_sparql():
        prediction = system.predict(row)
        scores = score_graph(row, prediction.graph, prediction.text, manman, timeout, services)
    return {**row, **info, **scores, **prediction.stats}, prediction.history


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--system", choices=["agent", "constrained"], default="agent")
    parser.add_argument("--dataset", default="dbpedia", help="configuration of the DBpedia endpoint")
    parser.add_argument("--split", choices=SPLITS, default="test")
    parser.add_argument("--agent", type=int, default=None, help="n of the AGENT_LLM_*_n to run, default AGENT_LLM_*")
    parser.add_argument("--cfg_idx", type=int, default=-1, help="variant (local model) of the constrained pipeline")
    parser.add_argument("--max_steps", type=int, default=20)
    parser.add_argument("--timeout", type=float, default=60, help="seconds per SPARQL query")
    parser.add_argument("--n_samples", type=int, default=None, help="random subset, e.g. for a smoke test")
    parser.add_argument("--workers", type=int, default=1, help="parallel runs, at most the slots of the LLM server")
    args = parser.parse_args()
    if args.max_steps < 1 or args.timeout <= 0 or (args.n_samples is not None and args.n_samples < 1):
        parser.error("--max_steps, --timeout and --n_samples must be positive")
    return args


def main():
    args = parse_args()

    from eval_config import get_config

    setup = get_config(args.dataset, args.cfg_idx)
    setup.agent = agent_config(setup.agent, args.agent)
    setup.agent.max_steps = args.max_steps
    # the questions name instances and values, unlike the sampled graphs
    setup.agent.constraint_tools = True
    questions = load_questions(args.split)
    if args.n_samples:
        questions = questions.sample(min(args.n_samples, len(questions)), random_state=42)
    manman = open_manman(args.dataset, setup)
    services = Services.of(setup.sparql_endpoint, manman.agent_llm)
    if args.system == "agent":
        system, model = AgentSystem(manman, services), manman.agent_llm.model
    else:
        system, model = ConstrainedSystem(manman), setup.model_id
    print("Running", args.system, model)

    info = {"split": args.split, "system": args.system, "model": model}
    name = f"{args.split}_{args.system}_{file_slug(model)}"
    run_rows(
        questions.to_dict("records"),
        partial(evaluate, system=system, manman=manman, info=info, timeout=args.timeout, services=services),
        RESULTS / f"qald_results_{name}.csv",
        RESULTS / f"qald_history_{name}.jsonl",
        # the local model of the constrained pipeline runs one query at a time
        args.workers if args.system == "agent" else 1,
        check_columns=QUESTION_COLUMNS,
    )


if __name__ == "__main__":
    main()
