"""Runs QALD-9-plus over DBpedia, with the agent or the constrained LLM pipeline.

The predicted graph is executed as the editor would and its answers are compared with the gold
answers: those the gold query has on this endpoint (its DBpedia version differs from the
dataset's) and those of the dataset. Results: results/qald_results_<split>_<system>_<model>.csv.

    python qald-eval.py --system agent --agent 3
    python qald-eval.py --system constrained --cfg_idx 0
"""

import argparse
import json

from bench_common import (  # first, sets up the path
    RESULTS,
    agent_config,
    erl_to_graph,
    file_slug,
    run_agent,
    run_rows,
)

import pandas as pd

from agent.llm import message_text
from assistant.assistant_model import QueryGraph
from assistant.sparql_gen import SparqlOptions
from qald_common import (
    QALD_CSV,
    QUESTION_PROMPT,
    answer_set,
    default_answer,
    graph_answers,
    score_answers,
    score_structure,
    sparql_json,
    stated_answer,
)


def score_graph(row: dict, graph: QueryGraph, text: str, manman, timeout: float) -> dict:
    endpoint = manman.db_config.sparql_endpoint
    om = manman.ontology_manager
    options = SparqlOptions.from_ontology(om, labels=False, order=False)
    boolean = row["qtype"] == "boolean"

    answers, errors = graph_answers(graph, options, endpoint, timeout, boolean)
    chosen = "" if "" in answers else stated_answer(text, answers)
    stated = chosen is not None
    if chosen is None:
        chosen = default_answer(graph, answers)

    gold_dataset = json.loads(row["answers"])
    try:
        gold_endpoint, gold_error = answer_set(sparql_json(endpoint, row["sparql"], timeout)), None
    except Exception as e:
        gold_endpoint, gold_error = None, f"{type(e).__name__}: {e}"

    scores: dict = {}
    for source, gold in (("endpoint", gold_endpoint), ("dataset", gold_dataset)):
        if gold is None:
            continue
        scored = score_answers(gold, answers.get(chosen) if chosen is not None else None)
        scores |= {f"{k}_{source}": v for k, v in scored.items()}
        # upper bound: the output of the graph that fits best
        scores[f"best_f1_{source}"] = max(
            [score_answers(gold, a)["f1"] for a in answers.values()], default=scored["f1"]
        )
        scores[f"n_gold_{source}"] = len(gold)

    try:
        sparql = graph.to_sparql(options) if graph.subjects else ""
    except Exception as e:
        sparql = ""
        errors.append(f"{type(e).__name__}: {e}")
    gold = {k: json.loads(row[k]) for k in ("classes", "properties", "entities")}
    namespaces = {str(k): str(v) for k, v in om.namespaces().items()}
    return {
        **scores,
        **score_structure(graph, gold, namespaces),
        "answer_id": chosen,
        "answer_stated": stated,
        "n_answers": len(answers.get(chosen, [])) if chosen is not None else 0,
        "gold_error": gold_error,
        "query_errors": json.dumps(errors),
        "predicted_sparql": sparql,
        "predicted_graph": graph.model_dump_json(exclude_none=True),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--system", choices=["agent", "constrained"], default="agent")
    parser.add_argument("--dataset", default="dbpedia", help="configuration of the DBpedia endpoint")
    parser.add_argument("--split", choices=["test", "train"], default="test")
    parser.add_argument("--agent", type=int, default=None, help="n of the AGENT_LLM_*_n to run, default AGENT_LLM_*")
    parser.add_argument("--cfg_idx", type=int, default=-1, help="variant (local model) of the constrained pipeline")
    parser.add_argument("--max_steps", type=int, default=20)
    parser.add_argument("--timeout", type=float, default=60, help="seconds per SPARQL query")
    parser.add_argument("--n_samples", type=int, default=None, help="random subset, e.g. for a smoke test")
    parser.add_argument("--workers", type=int, default=1, help="parallel runs, at most the slots of the LLM server")
    args = parser.parse_args()

    from api.config import ManMan
    from eval_config import get_config
    from explorative.llm_query import LLMQuery

    setup = get_config(args.dataset, args.cfg_idx)
    setup.agent = agent_config(setup.agent, args.agent)
    setup.agent.max_steps = args.max_steps
    # the questions name instances and values, unlike the sampled graphs
    setup.agent.constraint_tools = True
    questions = pd.read_csv(str(QALD_CSV).format(split=args.split))
    if args.n_samples:
        questions = questions.sample(args.n_samples, random_state=42)
    manman = ManMan(args.dataset, setup)
    model = manman.agent_llm.model if args.system == "agent" else setup.model_id
    print("Running", args.system, model)

    def run_agent_row(row: dict):
        session = manman.build_agent_session(f"qald_{row['row_id']}")
        stats = run_agent(session, QUESTION_PROMPT.format(question=row["response"]))
        history = session.agent.history
        final = history[-1] if history[-1].get("type") == "message" else {}
        return session.graph, message_text(final), stats, history

    llm_query = None if args.system == "agent" else LLMQuery(manman.guidance_man, max_tokens=4096)

    def run_constrained_row(row: dict):
        # a question the pipeline fails on is an unanswered one, not a missing one
        try:
            progress = llm_query.run_query(query=row["response"], enable_cache=False)
            graph, error = erl_to_graph(progress.enriched_relations), None
        except Exception as e:
            graph, error = QueryGraph(subjects=[], links=[]), f"{type(e).__name__}: {e}"
        return graph, "", {"error": error}, None

    run = run_agent_row if args.system == "agent" else run_constrained_row

    def evaluate(row: dict):
        graph, text, stats, history = run(row)
        scores = score_graph(row, graph, text, manman, args.timeout)
        info = {"split": args.split, "system": args.system, "model": model}
        return {**row, **info, **scores, **stats}, history

    name = f"{args.split}_{args.system}_{file_slug(model)}"
    run_rows(
        questions.to_dict("records"), evaluate,
        RESULTS / f"qald_results_{name}.csv", RESULTS / f"qald_history_{name}.jsonl",
        # the local model of the constrained pipeline runs one query at a time
        args.workers if args.system == "agent" else 1,
    )


if __name__ == "__main__":
    main()
