"""Shared parts of the tables and figures (make_tables.py): names, orders, colours, loading.

Names, colours and formats are those of querying/result_parse.py.
"""

import os
import re
import sys
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE.parent / "querying")]
_cwd = os.getcwd()
import result_parse as base  # noqa: E402 (changes the working directory)

os.chdir(_cwd)
from result_parse import DATASET_MAP, DATASETS, LABELS, MODELS, fmt_num, fmt_tokens, slug  # noqa: E402,F401

# as in bench/diff/edits.py, which needs the backend
K_QUERY, K_DIFF, OPS = [2, 3, 5, 7], [1, 2, 3], ["add", "remove", "mixed"]
OP_LABEL = {"add": "Add", "remove": "Remove", "mixed": "Mixed"}
OP_COLORS = {"add": "#4477AA", "remove": "#EE6677", "mixed": "#228833"}
MIXED_TEXT = (
    r"Mixed: $k_{diff}$ steps in random order, each adding or removing a node with its link,"
    r" at least one of each (so $k_{diff}\geq 2$)"
)
# Paul Tol "bright", like base.SYSTEM_COLORS
MODEL_STYLE = [("#4477AA", "o"), ("#EE6677", "s"), ("#228833", "^"), ("#CCBB44", "D"), ("#AA3377", "v")]
GENERATOR_LABEL = {"llm": "\\gls{lm}", "templated": "Template"}

EDIT = {
    "edit_f1": "$F_{1,edit}$",
    "exact": "Exact",
    "f1_score": LABELS["f1_score"],
    "f1_score_rel": LABELS["f1_score_rel"],
    "normed_ged": LABELS["normed_ged"],
    "preserved": "Kept",
}
EDIT_F1_TEXT = (
    r"$F_{1,edit}$: $F_1$ of the node and link changes the agent made against the requested ones"
)
EXACT_TEXT = r"Exact: share of results isomorphic to the target query graph"
KEPT_TEXT = r"Kept: share of the elements to be kept that are left untouched"
QTYPES = {
    "single": "Single triple",
    "multi": "Multiple triples",
    "filter": "Filter",
    "count": "Count",
    "superlative": "Superlative",
    "boolean": "Yes/no",
}
SYSTEM_LABEL = {"constrained": r"Constrained \gls{lm}~\cite{Kantz2025graph}", "agent": "Agent (ours)"}
UP = r" $\uparrow$"
BOLD = r"the best mean is \textbf{bold}, the runner-up \underline{underlined}"


def ops_in(df: pd.DataFrame) -> list[str]:
    """The edit operations with runs, in the paper's order."""
    present = set(df["op"])
    return [op for op in OPS if op in present]


def mixed_note(df: pd.DataFrame) -> str:
    """The caption's explanation of mixed edits, if there are any."""
    return rf" {MIXED_TEXT}." if "mixed" in ops_in(df) else ""


def model_name(model: str) -> str:
    """Display name of a model id; llama.cpp servers report the path of the GGUF file."""
    for part in (model, model.split("/")[-1]):
        name = re.sub(r"[/_-]", " ", part).strip()
        for prefix, display in base.MODEL_MAP.items():
            if name.startswith(prefix):
                return display
    return name


def ordered(values, order: list) -> list:
    """The values present, in the paper's order, unknown ones last."""
    present = set(values)
    return [v for v in order if v in present] + sorted(present - set(order))


def load(results: Path, pattern: str) -> pd.DataFrame:
    """The runs of all results files matching ``pattern``, with display names of the models
    and datasets; empty if there are none."""
    frames = [pd.read_csv(f) for f in sorted(results.glob(pattern))]
    if not frames:
        return pd.DataFrame()
    df = pd.concat(frames, ignore_index=True)
    model_column = "agent_model" if "agent_model" in df else "model"
    if model_column not in df:
        raise SystemExit(f"The results {pattern} in {results} name no model")
    df["model"] = df[model_column].map(model_name)
    if "cfg_name" in df:
        df["dataset"] = df["cfg_name"].str.strip().replace(DATASET_MAP)
    if "done_reason" in df:
        # kept in the scores (an aborted turn is a failed one), but a down server must be noticed
        aborted = df[df["done_reason"].eq("error")]
        if len(aborted):
            print(f"WARNING: {len(aborted)} of {len(df)} runs in {pattern} ended with an LLM error:")
            print(aborted.groupby(["model"]).size().to_string())
    return df
