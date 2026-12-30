"""Generates the queries of the incremental-edit benchmark into queries/diff_queries_<KG>.csv.

Per seed, k_query and k_diff one edit adding, one removing and one mixing both, k_diff nodes
with their links (bench/diff/edits.py), each phrased by a template and by an LLM (bench/diff/phrasing.py), by default
the 3rd configured agent model (Qwen Flash).

An existing queries file is extended: its rows stay as they are (byte for byte), only the
missing row_ids are sampled and phrased, e.g. the mixed edits of a file with add and remove:

    python diffgen.py --dataset dbpedia [--ops mixed]

Exits with status 1 if an edit could not be phrased (running it again phrases the missing
ones) and stops if the LLM server or the endpoint is down.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
from functools import partial

from tqdm import tqdm

from bench.common import agent_config  # first bench import: sets up sys.path
from bench.diff.edits import OPS, Sample, sample_edits
from bench.diff.queries import GENERATORS, QueryFile, queries_path, query_row, sample_row_id
from bench.diff.phrasing import phrase, templated_text
from bench.services import ServiceDown, Services, open_manman


def positive_int(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError(f"must be at least 1, got {value}")
    return value


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dataset", default="dbpedia")
    parser.add_argument("--ops", nargs="+", choices=OPS, default=OPS, help="edit operations to sample")
    parser.add_argument("--n_examples", type=positive_int, default=32, help="edits per op, k_query and k_diff")
    parser.add_argument("--generator_agent", type=int, default=3,
                        help="n of the AGENT_LLM_*_n that phrases the edits, 0 for AGENT_LLM_*")
    parser.add_argument("--temperature", type=float, default=0.3)
    parser.add_argument("--max_seeds", type=positive_int, default=1000)
    parser.add_argument("--workers", type=positive_int, default=1,
                        help="parallel phrasings, at most the slots of the LLM server")
    args = parser.parse_args()
    if args.generator_agent < 0:
        parser.error("--generator_agent must be 0 or an agent number")
    return args


def choose(guidance, seed: int, max_nodes: int):
    from explorative.llm_query_gen import choose_graph

    return choose_graph(seed=seed, max_nodes=max_nodes, guidance_man=guidance)


class Phraser:
    """Phrases the edits whose LLM row is missing; a failure is reported and skipped, unless
    the LLM server is down."""

    def __init__(self, llm, temperature: float, services: Services, known: set[str]):
        self.llm = llm
        self.temperature = temperature
        self.services = services
        self.known = known
        self.failed = 0

    def needs_llm(self, sample: Sample) -> bool:
        return sample_row_id(sample, "llm") not in self.known

    def __call__(self, sample: Sample) -> str | None:
        """The LLM's request, None if it is already in the file or could not be made."""
        if not self.needs_llm(sample):
            return None
        try:
            return phrase(self.llm.client, self.llm.model, sample.edit, self.temperature)
        except Exception as e:
            self.services.check_llm(f"a failed phrasing ({e})")
            print(f"{sample_row_id(sample, 'llm')} not phrased: {e}", flush=True)
            self.failed += 1
            return None


def new_rows(sample: Sample, llm_text: str | None, generator_model: str, known: set[str]) -> list[dict]:
    """The rows of a sample that are not in the file yet: templated, then the LLM's."""
    texts = {"templated": templated_text(sample.edit), "llm": llm_text}
    models = {"templated": "", "llm": generator_model}
    return [
        query_row(sample, generator, texts[generator], models[generator])
        for generator in GENERATORS
        if texts[generator] is not None and sample_row_id(sample, generator) not in known
    ]


def main():
    args = parse_args()

    from agent.llm import AgentLLM
    from eval_config import get_config

    setup = get_config(args.dataset)
    llm = AgentLLM(agent_config(setup.agent, args.generator_agent or None))
    print("Phrasing with", llm.model)
    services = Services.of(setup.sparql_endpoint, llm)
    guidance = open_manman(args.dataset, setup).guidance_man

    queries = QueryFile(queries_path(setup.name))
    ops = [op for op in OPS if op in args.ops]
    # choose_graph reads the classes' details from the endpoint
    with services.watching_sparql():
        sampled = sample_edits(partial(choose, guidance), args.n_examples, args.max_seeds, ops)
        samples = list(tqdm(sampled, desc="sampling"))
    phraser = Phraser(llm, args.temperature, services, set(queries.known))
    todo = [
        s for s in samples if any(sample_row_id(s, g) not in queries.known for g in GENERATORS)
    ]
    print(f"{len(samples)} edits of {ops}, {len(samples) - len(todo)} already in {queries.path}")

    added = 0
    pool = ThreadPoolExecutor(args.workers)
    try:
        texts = pool.map(phraser, todo)
        for sample, text in zip(todo, tqdm(texts, total=len(todo), desc="phrasing"), strict=True):
            rows = new_rows(sample, text, llm.model, queries.known)
            queries.add(rows)
            added += len(rows)
    except ServiceDown as e:
        raise SystemExit(f"Stopped: {e}. {added} new queries in {queries.path}, start again later.") from e
    finally:
        pool.shutdown(cancel_futures=True)
    print(f"{added} new queries in {queries.path}, {phraser.failed} edits without an LLM phrasing")
    if phraser.failed:
        raise SystemExit(f"{phraser.failed} edits are not phrased by the LLM, run again to phrase them")


if __name__ == "__main__":
    main()
