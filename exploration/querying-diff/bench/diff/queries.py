"""The queries file of the incremental-edit benchmark, queries/diff_queries_<KG>.csv.

One row per edit and generator (the template or the LLM). Its rows are never rewritten:
diffgen.py appends the missing ones, and results are matched to them by ``row_id``.
"""

import shutil
from pathlib import Path

import pandas as pd

from assistant.assistant_model import EnrichedEntitiesRelations as ERL
from bench import QUERIES
from bench.common import file_slug
from bench.diff.edits import OPS, Sample, feasible
from bench.graphs import check_erl

COLUMNS = [
    "row_id", "generator", "response", "op", "k_query", "k_diff", "seed", "n_nodes",
    "start_erl", "erl", "generator_model",
]
GENERATORS = ["templated", "llm"]


def queries_path(config_name: str) -> Path:
    return QUERIES / f"diff_queries_{file_slug(config_name)}.csv"


def row_id(op: str, k_query: int, k_diff: int, seed: int, generator: str) -> str:
    return f"{op}-q{k_query}-d{k_diff}-s{seed}-{generator}"


def sample_row_id(sample: Sample, generator: str) -> str:
    return row_id(sample.edit.op, sample.k_query, sample.k_diff, sample.seed, generator)


def query_row(sample: Sample, generator: str, text: str, generator_model: str) -> dict:
    """The row of a phrased edit, in the order of COLUMNS."""
    edit = sample.edit
    return {
        "row_id": sample_row_id(sample, generator),
        "generator": generator,
        "response": text,
        "op": edit.op,
        "k_query": sample.k_query,
        "k_diff": sample.k_diff,
        "seed": sample.seed,
        "n_nodes": len(edit.target.entities),
        "start_erl": edit.start.model_dump_json(),
        "erl": edit.target.model_dump_json(),
        "generator_model": generator_model,
    }


class QueryFile:
    """The queries CSV: rows already in it stay as their original text, new ones are appended
    (to a copy of the file that then replaces it, so it is never half written)."""

    def __init__(self, path: Path):
        self.path = path
        self.known: set[str] = set()
        if path.exists():
            self.known = set(read_queries(path)["row_id"])

    def add(self, rows: list[dict]):
        repeated = [r["row_id"] for r in rows if r["row_id"] in self.known]
        if repeated:
            raise ValueError(f"Rows already in {self.path}: {repeated}")
        self.known |= {r["row_id"] for r in rows}
        tmp = self.path.with_suffix(".tmp")
        has_rows = self.path.exists() and self.path.stat().st_size > 0
        if has_rows:
            shutil.copyfile(self.path, tmp)
            with tmp.open("rb+") as f:
                f.seek(-1, 2)
                if f.read(1) != b"\n":
                    f.write(b"\n")
        else:
            tmp.unlink(missing_ok=True)
        pd.DataFrame(rows, columns=COLUMNS).to_csv(tmp, mode="a", index=False, header=not has_rows)
        tmp.replace(self.path)


def read_queries(path: Path) -> pd.DataFrame:
    """The queries as text (empty cells are ""), with the columns checked."""
    if not path.exists():
        raise SystemExit(f"No queries in {path}, run diffgen.py first")
    queries = pd.read_csv(path, dtype=str, keep_default_na=False)
    if list(queries.columns) != COLUMNS:
        raise SystemExit(f"{path} has the columns {list(queries.columns)}, expected {COLUMNS}")
    duplicated = queries["row_id"][queries["row_id"].duplicated()].tolist()
    if duplicated:
        raise SystemExit(f"{path} has repeated row_ids: {duplicated[:5]}")
    return queries


def load_queries(path: Path) -> pd.DataFrame:
    """The queries of a run, each row checked to describe the edit its row_id names:
    a feasible condition, both graphs valid and of the sizes the edit gives, a request."""
    queries = read_queries(path)
    for column in ("k_query", "k_diff", "seed", "n_nodes"):
        queries[column] = queries[column].astype(int)
    problems = [f"{row['row_id']}: {problem}" for row in queries.to_dict("records") if (problem := row_problem(row))]
    if problems:
        raise SystemExit(f"{len(problems)} invalid rows in {path}:\n" + "\n".join(problems[:10]))
    return queries


def row_problem(row: dict) -> str | None:
    """What is wrong with a query row, None if nothing."""
    op, k_query, k_diff = row["op"], row["k_query"], row["k_diff"]
    if op not in OPS or row["generator"] not in GENERATORS:
        return f"unknown op {op!r} or generator {row['generator']!r}"
    if not feasible(op, k_query, k_diff):
        return f"no condition {op} k_query={k_query} k_diff={k_diff}"
    if row["row_id"] != row_id(op, k_query, k_diff, row["seed"], row["generator"]):
        return "the row_id does not match op, k_query, k_diff, seed and generator"
    if not row["response"].strip():
        return "empty request"
    if (row["generator"] == "llm") != bool(row["generator_model"]):
        return "generator_model must be set for the LLM requests only"
    try:
        start = check_erl(ERL.model_validate_json(row["start_erl"]), "start_erl")
        target = check_erl(ERL.model_validate_json(row["erl"]), "erl")
    except ValueError as e:  # pydantic's ValidationError is one
        return str(e)
    return size_problem(op, k_query, k_diff, row["n_nodes"], start, target)


def size_problem(op: str, k_query: int, k_diff: int, n_nodes: int, start: ERL, target: ERL) -> str | None:
    """Whether start and target have the nodes an edit of the condition leaves."""
    start_ids = {e.identifier for e in start.entities}
    target_ids = {e.identifier for e in target.entities}
    n_added, n_removed = len(target_ids - start_ids), len(start_ids - target_ids)
    if len(start_ids) != k_query or n_nodes != len(target_ids):
        return f"{len(start_ids)} start / {len(target_ids)} target nodes, n_nodes={n_nodes}"
    if n_added + n_removed != k_diff:
        return f"{n_added} added and {n_removed} removed nodes, k_diff={k_diff}"
    if op == "add" and n_removed or op == "remove" and n_added or op == "mixed" and not (n_added and n_removed):
        return f"{n_added} added and {n_removed} removed nodes do not make a {op} edit"
    for erl in (start, target):
        if len(erl.relations) != len(erl.entities) - 1:
            return "a graph is no tree"
    return None

