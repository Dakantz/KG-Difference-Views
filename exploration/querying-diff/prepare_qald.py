"""Turns QALD-9-plus (DBpedia) into queries/qald9plus_<split>.csv.

    git clone --depth 1 https://github.com/KGQA/QALD_9_plus data/QALD_9_plus
    python prepare_qald.py --source data/QALD_9_plus
"""

import argparse
import dataclasses
import json
from pathlib import Path

from bench_common import HERE  # first, sets up the path

import pandas as pd

from qald_common import QALD_CSV, answer_set, gold_structure, standard_sparql


def load(path: Path) -> pd.DataFrame:
    rows = []
    for question in json.loads(path.read_text())["questions"]:
        sparql = standard_sparql(question["query"]["sparql"])
        gold = dataclasses.asdict(gold_structure(sparql))
        rows.append(
            {
                "row_id": question["id"],
                "response": next(q["string"] for q in question["question"] if q["language"] == "en"),
                "sparql": sparql,
                "answers": json.dumps(answer_set(question["answers"][0]), ensure_ascii=False),
                **{k: json.dumps(v) if isinstance(v, list) else v for k, v in gold.items()},
            }
        )
    return pd.DataFrame(rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source", type=Path, default=HERE / "data" / "QALD_9_plus")
    args = parser.parse_args()
    for split in ("test", "train"):
        df = load(args.source / "data" / f"qald_9_plus_{split}_dbpedia.json")
        assert df["row_id"].is_unique
        out = str(QALD_CSV).format(split=split)
        df.to_csv(out, index=False)
        print(out, len(df), df["qtype"].value_counts().to_dict(), "without answers:", (df["answers"] == "[]").sum())
