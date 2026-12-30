"""Re-scores the incremental-edit runs in results/ with the current bench/diff/scoring.py.

The agent is not run again: every row keeps its graph (predicted_erl), and only the score
columns of score_edit are replaced. Needs neither the endpoint nor the schema database.

    python rescore-diff.py                      # every results/diff_results_*.csv
    python rescore-diff.py results/diff_results_DBpedia_agent_x.csv
"""

import argparse
import json
from pathlib import Path

import pandas as pd

from bench import RESULTS  # first: sets up sys.path for the backend imports

from assistant.assistant_model import EnrichedEntitiesRelations as ERL
from bench.diff.scoring import score_edit
from bench.runs import write_results


def normalizer(cfg_name: str):
    """to_prefix of the configuration's OntologyManager, without sending any query."""
    from rdflib import Graph
    from rdflib.plugins.stores.sparqlstore import SPARQLStore

    from eval_config import ALL_CONFIG_MAP
    from ontology import OntologyConfig, OntologyManager

    setup = next(c for variants in ALL_CONFIG_MAP.values() for c in variants if c.name == cfg_name)
    graph = Graph(store=SPARQLStore(setup.sparql_endpoint))
    return OntologyManager(OntologyConfig.from_eval_config(setup), graph).to_prefix


def rescore(path: Path) -> int:
    """Rewrites ``path`` with new scores; returns the number of rows whose scores changed."""
    rows = pd.read_csv(path).to_dict("records")
    norms = {}
    changed = 0
    for row in rows:
        if not isinstance(row.get("predicted_erl"), str):
            continue  # the run failed before the agent returned a graph
        if row["cfg_name"] not in norms:
            norms[row["cfg_name"]] = normalizer(row["cfg_name"])
        norm = norms[row["cfg_name"]]
        scores = score_edit(
            ERL.model_validate_json(row["start_erl"]),
            ERL.model_validate_json(row["erl"]),
            ERL.model_validate_json(row["predicted_erl"]),
            norm,
        )
        if any(not _same(row.get(k), v) for k, v in scores.items()):
            changed += 1
        row.update(scores)
    write_results(path, rows)
    return changed


def _same(old, new) -> bool:
    if isinstance(new, float) and isinstance(old, (int, float)):
        return abs(old - new) < 1e-9 or (pd.isna(old) and pd.isna(new))
    if isinstance(new, (dict, list)):
        return old == json.dumps(new)
    return old == new or str(old) == str(new)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("files", nargs="*", type=Path)
    args = parser.parse_args()
    for path in args.files or sorted(RESULTS.glob("diff_results_*.csv")):
        print(f"{path}: {rescore(path)} rows with changed scores", flush=True)


if __name__ == "__main__":
    main()
