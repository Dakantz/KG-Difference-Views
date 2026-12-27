"""Turns QALD-9-plus (DBpedia) into queries/qald9plus_<split>.csv.

    git clone --depth 1 https://github.com/KGQA/QALD_9_plus data/QALD_9_plus
    python prepare_qald.py --source data/QALD_9_plus
"""

import argparse
import dataclasses
import json
from pathlib import Path

import bench_common  # noqa: F401 (first: sets up the path)
from bench_common import HERE

import pandas as pd

from qald_gold import QUESTION_COLUMNS, SPLITS, answer_set, gold_structure, questions_path, standard_sparql


def english(question: dict) -> str:
    texts = [q["string"] for q in question["question"] if q["language"] == "en"]
    if not texts:
        raise ValueError(f"Question {question['id']} has no English text")
    return texts[0]


def question_row(question: dict) -> dict:
    """A question with its gold query (SPARQL 1.1), the query's structure and the answers."""
    sparql = standard_sparql(question["query"]["sparql"])
    gold = dataclasses.asdict(gold_structure(sparql))
    if len(question["answers"]) != 1:
        raise ValueError(f"Question {question['id']} has {len(question['answers'])} answer sets")
    return {
        "row_id": question["id"],
        "response": english(question),
        "sparql": sparql,
        "answers": json.dumps(answer_set(question["answers"][0]), ensure_ascii=False),
        **{k: json.dumps(v) if isinstance(v, list) else v for k, v in gold.items()},
    }


def load(path: Path) -> pd.DataFrame:
    questions = pd.DataFrame([question_row(q) for q in json.loads(path.read_text())["questions"]])
    if not questions["row_id"].is_unique:
        raise ValueError(f"{path} has repeated question ids")
    if list(questions.columns) != QUESTION_COLUMNS:
        raise AssertionError(f"Columns {list(questions.columns)}, expected {QUESTION_COLUMNS}")
    return questions


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source", type=Path, default=HERE / "data" / "QALD_9_plus")
    args = parser.parse_args()
    for split in SPLITS:
        questions = load(args.source / "data" / f"qald_9_plus_{split}_dbpedia.json")
        out = questions_path(split)
        questions.to_csv(out, index=False)
        without = (questions["answers"] == "[]").sum()
        print(out, len(questions), questions["qtype"].value_counts().to_dict(), "without answers:", without)


if __name__ == "__main__":
    main()
