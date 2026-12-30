"""Tables of the incremental-edit benchmark."""

from pathlib import Path

import pandas as pd

from report_common import (
    BOLD, DATASETS, EDIT, EDIT_F1_TEXT, EXACT_TEXT, GENERATOR_LABEL, K_DIFF, K_QUERY, KEPT_TEXT,
    LABELS, MODELS, OP_LABEL, UP, fmt_num, fmt_tokens, mixed_note, model_name, ops_in, ordered, slug,
)
from report_latex import header_row, latex_table, ranked, set_leading, spanned, with_std

OVERALL_METRICS = ["edit_f1", "exact", "normed_ged"]
METRICS_TEXT = f"{EDIT_F1_TEXT}; {EXACT_TEXT}"


def overall_rows(part: pd.DataFrame, title: str, datasets: list[str], models: list[str]) -> list[list[str]]:
    """Rows per model plus the unchanged query, columns metric per dataset."""
    by = ["model", "dataset"]
    mean = part.groupby(by)[OVERALL_METRICS + ["noop_normed_ged"]].mean()
    std = part.groupby(by)[OVERALL_METRICS].std().fillna(0)
    columns = []
    for dataset in datasets:
        for metric in OVERALL_METRICS:
            values = [mean[metric].get((model, dataset)) for model in models]
            cells = ranked(values)
            if metric != "exact":  # a share, its deviation says nothing new
                stds = [std[metric].get((model, dataset)) for model in models]
                cells = with_std(cells, values, stds)
            columns.append(cells)
    rows = [["", model, *(column[i] for column in columns)] for i, model in enumerate(models)]
    floor = part.groupby("dataset")["noop_normed_ged"].mean()
    unchanged = [
        cell for d in datasets for cell in ("0.00", "0.00", fmt_num(floor.get(d, float("nan"))))
    ]
    rows.append(["", r"\textit{unchanged query}", *unchanged])
    set_leading(rows, [title] * len(rows))
    return rows


def diff_overall(df: pd.DataFrame, out: Path):
    """Rows op/model plus the no-op floor, column groups per dataset."""
    datasets, models = ordered(df["dataset"], DATASETS), ordered(df["model"], MODELS)
    parts = [(OP_LABEL[op], df[df["op"] == op]) for op in ops_in(df)] + [("All", df)]
    groups = [overall_rows(part, title, datasets, models) for title, part in parts]
    n = len(OVERALL_METRICS)
    header = spanned(datasets, n, 3, 2) + [
        header_row(["Edit", LABELS["model"]] + [EDIT[m] + UP for m in OVERALL_METRICS] * len(datasets))
    ]
    latex_table(
        out / "diff_overall.tex",
        "ll" + "c" * n * len(datasets),
        header,
        groups,
        r"Incremental query edits: mean\,$\pm$\,standard deviation of our agent per model over all base query sizes"
        rf" $k_{{query}}$ and edit sizes $k_{{diff}}$. {METRICS_TEXT}; \textit{{unchanged query}}:"
        rf" the score of not editing at all, the floor of $\GED$."
        + mixed_note(df)
        + rf" Per edit and dataset, {BOLD}.",
        "tab:diff_overall",
    )


def diff_detail(df: pd.DataFrame, path: Path, where: str, label: str, metrics=("edit_f1", "exact")):
    """Rows op/k_query/model, column groups per k_diff."""
    metrics = list(metrics)
    models = ordered(df["model"], MODELS)
    mean = df.groupby(["op", "k_query", "k_diff", "model"])[metrics].mean()
    groups = []
    for op in ops_in(df):
        for k_query in K_QUERY:
            present = [m for m in models if any((op, k_query, d, m) in mean.index for d in K_DIFF)]
            if not present:
                continue
            columns = [
                ranked([mean[metric].get((op, k_query, d, model)) for model in present])
                for d in K_DIFF
                for metric in metrics
            ]
            rows = [["", "", model, *(column[i] for column in columns)] for i, model in enumerate(present)]
            set_leading(rows, [OP_LABEL[op]] * len(rows), [str(k_query)] * len(rows))
            groups.append(rows)
    header = spanned([rf"$k_{{diff}}={d}$" for d in K_DIFF], len(metrics), 4, 3) + [
        header_row(["Edit", "$k_{query}$", LABELS["model"]] + [EDIT[m] + UP for m in metrics] * len(K_DIFF))
    ]
    latex_table(
        path,
        "lll" + "c" * len(metrics) * len(K_DIFF),
        header,
        groups,
        rf"Incremental query edits on {where} by base query size $k_{{query}}$ and number of added or removed nodes"
        rf" with their link $k_{{diff}}$ (at least one node is left, so $k_{{diff}}<k_{{query}}$ for removals)."
        + mixed_note(df)
        + rf" {METRICS_TEXT}. Per row group and column, {BOLD}.",
        label,
    )


def fmt_seconds(value: float) -> str:
    return "--" if pd.isna(value) else f"{value:.1f}"


# header -> (column, format) of diff_effort
EFFORT_COLUMNS = {
    EDIT["preserved"] + UP: ("preserved", fmt_num),
    LABELS["f1_score"] + UP: ("f1_score", fmt_num),
    LABELS["f1_score_rel"] + UP: ("f1_score_rel", fmt_num),
    "Tool calls": ("n_tool_calls", fmt_num),
    "Tool errors": ("n_tool_errors", fmt_num),
    "Tokens": ("n_total_tokens", fmt_tokens),
    "Time [s]": ("duration_s", fmt_seconds),
}


def diff_effort(df: pd.DataFrame, out: Path):
    """What an edit costs and leaves untouched, by op, k_diff and model."""
    names = [column for column, _ in EFFORT_COLUMNS.values()]
    by = ["op", "k_diff", "model"]
    mean = df.reindex(columns=by + names).groupby(by).mean()
    groups = []
    for op in ops_in(df):
        for d in K_DIFF:
            models = [m for m in ordered(df["model"], MODELS) if (op, d, m) in mean.index]
            rows = [
                ["", "", m, *(fmt(mean.loc[(op, d, m), column]) for column, fmt in EFFORT_COLUMNS.values())]
                for m in models
            ]
            set_leading(rows, [OP_LABEL[op]] * len(rows), [str(d)] * len(rows))
            if rows:
                groups.append(rows)
    latex_table(
        out / "diff_effort.tex",
        "lll" + "c" * len(EFFORT_COLUMNS),
        [header_row(["Edit", "$k_{diff}$", LABELS["model"], *EFFORT_COLUMNS])],
        groups,
        r"Side effects and effort of incremental edits, means over all datasets and base query sizes."
        rf" {KEPT_TEXT}; Tokens: input and output tokens over all \gls{{lm}} calls of an edit."
        + mixed_note(df),
        "tab:diff_effort",
    )


def diff_generator(df: pd.DataFrame, out: Path):
    """Scores by the origin of the request (LLM or template), per model and op."""
    phrased_by = ", ".join(sorted({model_name(m) for m in df["generator_model"].dropna() if m}))
    mean = df.groupby(["model", "generator", "op"])[OVERALL_METRICS].mean()
    ops = ops_in(df)
    groups = []
    for model in ordered(df["model"], MODELS):
        generators = [g for g in GENERATOR_LABEL if any((model, g, op) in mean.index for op in ops)]
        rows = [
            [
                "",
                GENERATOR_LABEL[g],
                *(fmt_num(mean[m].get((model, g, op), float("nan"))) for op in ops for m in OVERALL_METRICS),
            ]
            for g in generators
        ]
        set_leading(rows, [model] * len(rows))
        groups.append(rows)
    n = len(OVERALL_METRICS)
    header = spanned([OP_LABEL[o] for o in ops], n, 3, 2) + [
        header_row([LABELS["model"], LABELS["generator"]] + [EDIT[m] + UP for m in OVERALL_METRICS] * len(ops))
    ]
    latex_table(
        out / "diff_generator.tex",
        "ll" + "c" * n * len(ops),
        header,
        groups,
        rf"Incremental edits by the origin of the request: phrased by an \gls{{lm}} ({phrased_by}) or by a template."
        r" Means over all datasets and sizes." + mixed_note(df),
        "tab:diff_generator",
        wide=False,
    )


def diff_tables(df: pd.DataFrame, tables: Path):
    diff_overall(df, tables)
    datasets = ordered(df["dataset"], DATASETS)
    diff_detail(df, tables / "diff_k.tex", ", ".join(datasets), "tab:diff_k")
    for d in datasets:
        part = df[df["dataset"] == d]
        name = slug(d)
        diff_detail(part, tables / f"diff_k_{name}.tex", d, f"tab:diff_k_{name}", ("edit_f1", "exact", "normed_ged"))
    diff_effort(df, tables)
    diff_generator(df, tables)

