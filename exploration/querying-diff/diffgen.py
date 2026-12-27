"""Generates the queries of the incremental-edit benchmark into queries/diff_queries_<KG>.csv.

Per seed, k_query and k_diff one edit adding and one removing k_diff nodes with their links
(diff_ops.py), each phrased by a template and by the 3rd configured agent model (Qwen Flash).

    python diffgen.py --dataset dbpedia
"""

import argparse
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from bench_common import QUERIES, agent_config, file_slug  # first, sets up the path

import pandas as pd
from tqdm import tqdm

import diff_ops
from agent.llm import ThinkTagSplitter


def phrase(client, model: str, edit: diff_ops.Edit, temperature: float, tries: int = 3) -> str:
    messages = diff_ops.GENERATOR_MESSAGES + [
        {"role": "user", "content": diff_ops.edit_prompt(edit)}
    ]
    for attempt in range(tries):
        response = client.responses.create(model=model, input=messages, temperature=temperature)
        text = ThinkTagSplitter.split(response.output_text)[1].strip().strip('"').strip()
        if text:
            return text
        time.sleep(attempt)
    raise RuntimeError("the generator returned no text")


def edits_for(full, seed: int):
    for k_query in diff_ops.K_QUERY:
        for k_diff in diff_ops.K_DIFF:
            for op in diff_ops.OPS:
                edit = diff_ops.make_edit(op, full, k_query, k_diff, seed)
                if edit is not None:
                    yield k_query, k_diff, edit


def sample(choose, n_examples: int, max_seeds: int):
    """(seed, k_query, k_diff, edit) of distinct edits, ``n_examples`` per condition.

    One graph per seed is enough for all conditions. A seed whose graph stops growing early
    still serves the smaller ones.
    """
    counts: dict[tuple, int] = {}
    seen: set[tuple[str, str]] = set()
    wanted = sum(
        op == "add" or k_diff < k_query
        for k_query in diff_ops.K_QUERY for k_diff in diff_ops.K_DIFF for op in diff_ops.OPS
    )
    for seed in range(max_seeds):
        if len(counts) == wanted and min(counts.values()) >= n_examples:
            return
        try:
            full = choose(seed, max(diff_ops.K_QUERY) + max(diff_ops.K_DIFF))
        except ValueError as e:
            print(f"seed {seed}: {e}")
            continue
        for k_query, k_diff, edit in edits_for(full, seed):
            condition = (edit.op, k_query, k_diff)
            key = (edit.start.model_dump_json(), edit.target.model_dump_json())
            if counts.get(condition, 0) >= n_examples or key in seen:
                continue
            seen.add(key)
            counts[condition] = counts.get(condition, 0) + 1
            yield seed, k_query, k_diff, edit
    print(f"Only {counts} after {max_seeds} seeds", file=sys.stderr)


def rows_for(seed: int, k_query: int, k_diff: int, edit: diff_ops.Edit, texts: dict[str, str]):
    for generator, text in texts.items():
        yield {
            "row_id": f"{edit.op}-q{k_query}-d{k_diff}-s{seed}-{generator}",
            "generator": generator,
            "response": text,
            "op": edit.op,
            "k_query": k_query,
            "k_diff": k_diff,
            "seed": seed,
            "n_nodes": len(edit.target.entities),
            "start_erl": edit.start.model_dump_json(),
            "erl": edit.target.model_dump_json(),
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dataset", default="dbpedia")
    parser.add_argument("--n_examples", type=int, default=32, help="edits per op, k_query and k_diff")
    parser.add_argument("--generator_agent", type=int, default=3, help="n of the AGENT_LLM_*_n that phrases the edits, 0 for AGENT_LLM_*")
    parser.add_argument("--temperature", type=float, default=0.3)
    parser.add_argument("--max_seeds", type=int, default=1000)
    parser.add_argument("--workers", type=int, default=1, help="parallel phrasings, at most the slots of the LLM server")
    args = parser.parse_args()

    from api.config import ManMan
    from eval_config import get_config
    from explorative.llm_query_gen import choose_graph
    from agent.llm import AgentLLM

    setup = get_config(args.dataset)
    llm = AgentLLM(agent_config(setup.agent, args.generator_agent or None))
    print("Phrasing with", llm.model)
    guidance = ManMan(args.dataset, setup).guidance_man

    outfile = QUERIES / f"diff_queries_{file_slug(setup.name)}.csv"
    samples = list(tqdm(sample(
        lambda seed, k: choose_graph(seed=seed, max_nodes=k, guidance_man=guidance),
        args.n_examples, args.max_seeds,
    ), desc="sampling"))

    def try_phrase(item) -> str | None:
        seed, k_query, k_diff, edit = item
        try:
            return phrase(llm.client, llm.model, edit, args.temperature)
        except Exception as e:
            print(f"{edit.op} k_query={k_query} k_diff={k_diff} seed={seed} not phrased: {e}")
            return None

    rows, failed = [], 0
    with ThreadPoolExecutor(args.workers) as pool:
        for item, text in zip(samples, tqdm(pool.map(try_phrase, samples), total=len(samples), desc="phrasing")):
            texts = {"templated": diff_ops.templated_text(item[-1])}
            if text is None:
                failed += 1
            else:
                texts["llm"] = text
            for row in rows_for(*item, texts):
                rows.append({**row, "generator_model": llm.model if row["generator"] == "llm" else ""})
            pd.DataFrame(rows).to_csv(outfile, index=False)
    print(f"{len(rows)} queries in {outfile}, {failed} edits without an LLM phrasing")


if __name__ == "__main__":
    main()
