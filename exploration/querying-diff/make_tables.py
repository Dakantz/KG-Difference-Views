"""Aggregates the runs in results/ into tables/*.tex and figures/ (tikz .tex, PNGs in figures/rendered).

    python make_tables.py [--results results] [--out .]

What has no runs is skipped. Names, colours and formats are those of querying/result_parse.py.
"""

import argparse
import os
import re
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
import tikzplotlib

HERE = Path(__file__).resolve().parent
sys.path.append(str(HERE.parent / "querying"))
_cwd = os.getcwd()
import result_parse as base  # changes the working directory

os.chdir(_cwd)
from result_parse import DATASET_MAP, DATASETS, LABELS, MODELS, fmt_num, fmt_tokens, slug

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

EDIT = {"edit_f1": "$F_{1,edit}$", "exact": "Exact", "f1_score": LABELS["f1_score"],
        "f1_score_rel": LABELS["f1_score_rel"], "normed_ged": LABELS["normed_ged"], "preserved": "Kept"}
EDIT_TEXT = (
    r"$F_{1,edit}$: $F_1$ of the node and link changes the agent made against the requested ones;"
    r" Exact: share of results isomorphic to the target query graph;"
    r" Kept: share of the elements to be kept that are left untouched"
)
QTYPES = {"single": "Single triple", "multi": "Multiple triples", "filter": "Filter", "count": "Count",
          "superlative": "Superlative", "boolean": "Yes/no"}
SYSTEM_LABEL = {"constrained": r"Constrained \gls{lm}~\cite{Kantz2025graph}", "agent": "Agent (ours)"}
UP = r" $\uparrow$"


def ops_in(df: pd.DataFrame) -> list[str]:
    """The edit operations with runs, in the paper's order."""
    return [op for op in OPS if op in set(df["op"])]
BOLD = r"the best mean is \textbf{bold}, the runner-up \underline{underlined}"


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
    frames = [pd.read_csv(f) for f in sorted(results.glob(pattern))]
    if not frames:
        return pd.DataFrame()
    df = pd.concat(frames, ignore_index=True)
    df["model"] = df[next(c for c in ("agent_model", "model") if c in df)].map(model_name)
    if "cfg_name" in df:
        df["dataset"] = df["cfg_name"].str.strip().replace(DATASET_MAP)
    if "done_reason" in df:
        # kept in the scores (an aborted turn is a failed one), but a down server must be noticed
        aborted = df[df["done_reason"].eq("error")]
        if len(aborted):
            print(f"WARNING: {len(aborted)} of {len(df)} runs in {pattern} ended with an LLM error:")
            print(aborted.groupby(["model"]).size().to_string())
    return df


# --- LaTeX ---


def ranked(values: list[float | None]) -> list[str]:
    """Values with the best bold and the runner-up underlined (ties share the rank)."""
    rank = pd.Series(values, dtype=float).round(2).rank(ascending=False, method="min")
    text = [fmt_num(v) for v in values]
    if rank.count() < 2:
        return text
    return [{1: rf"\textbf{{{t}}}", 2: rf"\underline{{{t}}}"}.get(r, t) for t, r in zip(text, rank)]


def latex_table(path: Path, columns: str, header: list[str], groups: list[list[list[str]]],
                caption: str, label: str, wide: bool = True):
    """Booktabs table; ``groups`` of rows are separated by rules."""
    env, width = ("table*", r"\textwidth") if wide else ("table", r"\columnwidth")
    lines = [
        rf"\begin{{{env}}}[t]", r"\centering", r"\footnotesize", rf"\caption{{{caption}}}", rf"\label{{{label}}}",
        r"\setlength{\tabcolsep}{4pt}", rf"\resizebox{{{width}}}{{!}}{{%",
        rf"\begin{{tabular}}{{@{{}}{columns}@{{}}}}", r"\toprule", *header,
    ]
    for group in groups:
        lines.append(r"\midrule")
        lines += [" & ".join(row) + r" \\" for row in group]
    lines += [r"\bottomrule", r"\end{tabular}}", rf"\end{{{env}}}", ""]
    path.write_text("\n".join(lines))
    print("wrote", path)


def multirow(values: list[str]) -> list[str]:
    """Consecutive equal values as one \\multirow cell."""
    out = []
    for i, value in enumerate(values):
        if i and values[i - 1] == value:
            out.append("")
            continue
        n = next((j for j in range(i, len(values)) if values[j] != value), len(values)) - i
        out.append(rf"\multirow{{{n}}}{{*}}{{{value}}}" if n > 1 else value)
    return out


def spanned(names: list[str], span: int, first: int, lead: int) -> list[str]:
    """Header row of column groups with their rules."""
    head = " & ".join([""] * lead + [rf"\multicolumn{{{span}}}{{c}}{{{n}}}" for n in names]) + r" \\"
    rules = " ".join(rf"\cmidrule(lr){{{first + i * span}-{first + (i + 1) * span - 1}}}" for i in range(len(names)))
    return [head, rules]


# --- incremental edits ---


def diff_overall(df: pd.DataFrame, out: Path):
    """Rows op/model plus the no-op floor, column groups per dataset."""
    metrics = ["edit_f1", "exact", "normed_ged"]
    datasets, models = ordered(df["dataset"], DATASETS), ordered(df["model"], MODELS)
    groups = []
    for title, part in [(OP_LABEL[op], df[df["op"] == op]) for op in ops_in(df)] + [("All", df)]:
        mean = part.groupby(["model", "dataset"])[metrics + ["noop_normed_ged"]].mean()
        std = part.groupby(["model", "dataset"])[metrics].std().fillna(0)
        columns = []
        for d in datasets:
            for m in metrics:
                values = [mean[m].get((mo, d)) for mo in models]
                cells = ranked(values)
                if m != "exact":  # a share, its deviation says nothing new
                    cells = [c if v is None or pd.isna(v) else rf"{c}\,{{\scriptsize$\pm${std.loc[(mo, d), m]:.2f}}}"
                             for c, v, mo in zip(cells, values, models)]
                columns.append(cells)
        rows = [["", mo, *(c[i] for c in columns)] for i, mo in enumerate(models)]
        floor = part.groupby("dataset")["noop_normed_ged"].mean()
        rows.append(["", r"\textit{unchanged query}",
                     *(x for d in datasets for x in ("0.00", "0.00", fmt_num(floor.get(d, float("nan")))))])
        for row, cell in zip(rows, multirow([title] * len(rows))):
            row[0] = cell
        groups.append(rows)
    n = len(metrics)
    header = spanned(datasets, n, 3, 2) + [
        " & ".join(["Edit", LABELS["model"]] + [EDIT[m] + UP for m in metrics] * len(datasets)) + r" \\"]
    latex_table(
        out / "diff_overall.tex", "ll" + "c" * n * len(datasets), header, groups,
        r"Incremental query edits: mean\,$\pm$\,standard deviation of our agent per model over all base query sizes"
        rf" $k_{{query}}$ and edit sizes $k_{{diff}}$. {EDIT_TEXT.rsplit(';', 1)[0]}; \textit{{unchanged query}}:"
        rf" the score of not editing at all, the floor of $\GED$."
        + (rf" {MIXED_TEXT}." if "mixed" in ops_in(df) else "")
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
        for q in K_QUERY:
            present = [m for m in models if any((op, q, d, m) in mean.index for d in K_DIFF)]
            if not present:
                continue
            columns = [ranked([mean[m].get((op, q, d, mo)) for mo in present]) for d in K_DIFF for m in metrics]
            rows = [["", "", mo, *(c[i] for c in columns)] for i, mo in enumerate(present)]
            for row, a, b in zip(rows, multirow([OP_LABEL[op]] * len(rows)), multirow([str(q)] * len(rows))):
                row[0], row[1] = a, b
            groups.append(rows)
    header = spanned([rf"$k_{{diff}}={d}$" for d in K_DIFF], len(metrics), 4, 3) + [
        " & ".join(["Edit", "$k_{query}$", LABELS["model"]] + [EDIT[m] + UP for m in metrics] * len(K_DIFF)) + r" \\"]
    latex_table(
        path, "lll" + "c" * len(metrics) * len(K_DIFF), header, groups,
        rf"Incremental query edits on {where} by base query size $k_{{query}}$ and number of added or removed nodes"
        rf" with their link $k_{{diff}}$ (at least one node is left, so $k_{{diff}}<k_{{query}}$ for removals)."
        + (rf" {MIXED_TEXT}." if "mixed" in ops_in(df) else "")
        + rf" {EDIT_TEXT.rsplit(';', 1)[0]}. Per row group and column, {BOLD}.",
        label,
    )


def diff_effort(df: pd.DataFrame, out: Path):
    """What an edit costs and leaves untouched, by op, k_diff and model."""
    columns = {
        EDIT["preserved"] + UP: ("preserved", fmt_num),
        LABELS["f1_score"] + UP: ("f1_score", fmt_num),
        LABELS["f1_score_rel"] + UP: ("f1_score_rel", fmt_num),
        "Tool calls": ("n_tool_calls", fmt_num),
        "Tool errors": ("n_tool_errors", fmt_num),
        "Tokens": ("n_total_tokens", fmt_tokens),
        "Time [s]": ("duration_s", lambda v: "--" if pd.isna(v) else f"{v:.1f}"),
    }
    names = [c for c, _ in columns.values()]
    mean = df.reindex(columns=["op", "k_diff", "model", *names]).groupby(["op", "k_diff", "model"]).mean()
    groups = []
    for op in ops_in(df):
        for d in K_DIFF:
            models = [m for m in ordered(df["model"], MODELS) if (op, d, m) in mean.index]
            rows = [["", "", m, *(fmt(mean.loc[(op, d, m), c]) for c, fmt in columns.values())] for m in models]
            for row, a, b in zip(rows, multirow([OP_LABEL[op]] * len(rows)), multirow([str(d)] * len(rows))):
                row[0], row[1] = a, b
            if rows:
                groups.append(rows)
    latex_table(
        out / "diff_effort.tex", "lll" + "c" * len(columns),
        [" & ".join(["Edit", "$k_{diff}$", LABELS["model"], *columns]) + r" \\"], groups,
        r"Side effects and effort of incremental edits, means over all datasets and base query sizes."
        rf" {EDIT_TEXT.rsplit('; ', 1)[1]}; Tokens: input and output tokens over all \gls{{lm}} calls of an edit."
        + (rf" {MIXED_TEXT}." if "mixed" in ops_in(df) else ""),
        "tab:diff_effort",
    )


def diff_generator(df: pd.DataFrame, out: Path):
    phrased_by = ", ".join(sorted({model_name(m) for m in df["generator_model"].dropna() if m}))
    metrics = ["edit_f1", "exact", "normed_ged"]
    mean = df.groupby(["model", "generator", "op"])[metrics].mean()
    ops = ops_in(df)
    groups = []
    for mo in ordered(df["model"], MODELS):
        gens = [g for g in GENERATOR_LABEL if any((mo, g, op) in mean.index for op in ops)]
        rows = [["", GENERATOR_LABEL[g], *(fmt_num(mean[m].get((mo, g, op), float("nan"))) for op in ops for m in metrics)]
                for g in gens]
        for row, cell in zip(rows, multirow([mo] * len(rows))):
            row[0] = cell
        groups.append(rows)
    header = spanned([OP_LABEL[o] for o in ops], len(metrics), 3, 2) + [
        " & ".join([LABELS["model"], LABELS["generator"]] + [EDIT[m] + UP for m in metrics] * len(ops)) + r" \\"]
    latex_table(
        out / "diff_generator.tex", "ll" + "c" * len(metrics) * len(ops), header, groups,
        rf"Incremental edits by the origin of the request: phrased by an \gls{{lm}} ({phrased_by}) or by a template."
        r" Means over all datasets and sizes." + (rf" {MIXED_TEXT}." if "mixed" in ops else ""),
        "tab:diff_generator", wide=False,
    )


# --- QALD ---


def qald_means(df: pd.DataFrame, by: list[str]) -> pd.DataFrame:
    """P/R/F1 over the questions with gold answers on the endpoint; F1 QALD (from the macro
    P and R of the QALD convention) over all with an executable gold query."""
    run = df[df["f1_endpoint"].notna()]
    answerable = run[run["n_gold_endpoint"] > 0]
    out = answerable.groupby(by)[["precision_endpoint", "recall_endpoint", "f1_endpoint", "best_f1_endpoint"]].mean()
    macro = run.groupby(by)[["precision_qald_endpoint", "recall_endpoint"]].mean()
    p, r = macro["precision_qald_endpoint"], macro["recall_endpoint"]
    out["f1_qald"] = (2 * p * r / (p + r)).fillna(0)
    out["n"] = answerable.groupby(by).size()
    dataset = df[df["n_gold_dataset"] > 0].groupby(by)["f1_dataset"].mean()
    structure = df.groupby(by)[["class_recall", "f1_property", "f1_entity"]].mean()
    return out.join(dataset, how="outer").join(structure, how="outer")


def by_system(rows: list[list[str]]) -> list[list[list[str]]]:
    """Row groups, a new one where the (multirow) system cell is set."""
    groups: list[list[list[str]]] = []
    for row in rows:
        if row[0]:
            groups.append([])
        groups[-1].append(row)
    return groups


def qald_overall(df: pd.DataFrame, out: Path):
    columns = {
        "P": "precision_endpoint", "R": "recall_endpoint", "$F_1$": "f1_endpoint", "$F_1$ QALD": "f1_qald",
        "$F_{1,best}$": "best_f1_endpoint", "$F_{1,data}$": "f1_dataset",
        "$R_{class}$": "class_recall", "$F_{1,prop.}$": "f1_property", "$F_{1,entity}$": "f1_entity",
    }
    mean = qald_means(df, ["system", "model"])
    keys = [(s, m) for s in SYSTEM_LABEL for m in ordered(df["model"], MODELS) if (s, m) in mean.index]
    cells = [ranked([mean.loc[k, c] for k in keys]) for c in columns.values()]
    rows = [[SYSTEM_LABEL[s], m, *(c[i] for c in cells)] for i, (s, m) in enumerate(keys)]
    for row, cell in zip(rows, multirow([r[0] for r in rows])):
        row[0] = cell
    header = [
        r" & & \multicolumn{6}{c}{Answers} & \multicolumn{3}{c}{Query structure} \\",
        r"\cmidrule(lr){3-8} \cmidrule(lr){9-11}",
        " & ".join([LABELS["system"], LABELS["model"], *(c + UP for c in columns)]) + r" \\",
    ]
    latex_table(
        out / "qald_overall.tex", "ll" + "c" * len(columns), header, by_system(rows),
        r"QALD-9-plus (DBpedia, English test questions). P, R, $F_1$: macro precision, recall and $F_1$ of the answers"
        rf" against those the gold query has on our endpoint, over the {int(mean['n'].max())} questions with any;"
        r" $F_1$ QALD: from macro P and R with the QALD convention (no answer has precision 1), over all executable"
        r" gold queries; $F_{1,best}$: if the best fitting variable of the graph is taken as the answer;"
        r" $F_{1,data}$: against the answers in the dataset; $R_{class}$, $F_{1,prop.}$, $F_{1,entity}$: classes,"
        rf" properties and entities of the gold query found. Per column, {BOLD}.",
        "tab:qald_overall",
    )


def qald_types(df: pd.DataFrame, out: Path):
    types = [t for t in QTYPES if t in set(df["qtype"])]
    mean = qald_means(df, ["system", "model", "qtype"])
    keys = [(s, m) for s in SYSTEM_LABEL for m in ordered(df["model"], MODELS) if (s, m) in set(zip(df["system"], df["model"]))]
    n = mean["n"].groupby("qtype").max()
    cells = [ranked([mean["f1_endpoint"].get((*k, t)) for k in keys]) for t in types]
    rows = [[SYSTEM_LABEL[s], m, *(c[i] for c in cells)] for i, (s, m) in enumerate(keys)]
    for row, cell in zip(rows, multirow([r[0] for r in rows])):
        row[0] = cell
    count = lambda t: 0 if pd.isna(n.get(t, 0)) else int(n.get(t, 0))
    latex_table(
        out / "qald_types.tex", "ll" + "c" * len(types),
        [" & ".join([LABELS["system"], LABELS["model"], *(rf"{QTYPES[t]} ({count(t)})" for t in types)]) + r" \\"], by_system(rows),
        r"Macro $F_1$ of the answers on QALD-9-plus by the form of the gold query (number of questions with gold answers"
        r" on our endpoint). Superlatives (ORDER BY/LIMIT) cannot be expressed by"
        rf" the query graph. Per column, {BOLD}.",
        "tab:qald_types",
    )


# --- figures ---


def save(fig, ax, out: Path, name: str):
    """Tikz without and with legend, and the PNG with it."""
    handles = dict(zip(*reversed(ax.get_legend_handles_labels())))
    if legend := ax.get_legend():
        legend.remove()

    def tikz(suffix: str):
        tikzplotlib.save(
            str(out / f"{name}{suffix}.tex"), figure=fig, axis_width="\\linewidth", axis_height="0.55\\linewidth",
            extra_axis_parameters=["legend style={font=\\footnotesize, draw=none, fill=none, at={(0.5,1.02)}, anchor=south}"],
        )

    tikz("")
    ax.legend(handles.values(), handles.keys(), ncols=min(3, len(handles)), frameon=False, loc="lower center", bbox_to_anchor=(0.5, 1.0))
    tikz("_legend")
    (out / "rendered").mkdir(exist_ok=True)
    # \\GED is a macro of the paper
    ax.set_ylabel(ax.get_ylabel().replace(LABELS["normed_ged"], "GED similarity"))
    fig.savefig(out / "rendered" / f"{name}.png", dpi=200, bbox_inches="tight")
    plt.close(fig)


def new_axes(ylabel: str):
    plt.rcParams.update({"figure.facecolor": "white", "axes.facecolor": "white", "font.size": 9})
    fig, ax = plt.subplots(figsize=(4.8, 2.8))
    ax.set_ylabel(ylabel)
    ax.set_ylim(0, 1.02)
    ax.set_yticks([0, 0.25, 0.5, 0.75, 1])
    ax.grid(axis="y", color="#DDDDDD", linewidth=0.5)
    ax.set_axisbelow(True)
    ax.spines[["top", "right"]].set_visible(False)
    return fig, ax


def line_figure(df: pd.DataFrame, x: str, ticks: list, metric: str, out: Path, name: str, floor: bool = False):
    """Mean with 95% interval per model over k_diff or k_query."""
    fig, ax = new_axes(f"Mean {EDIT[metric]}")
    models = ordered(df["model"], MODELS)
    for i, (model, (color, marker)) in enumerate(zip(models, MODEL_STYLE)):
        g = df[df["model"] == model].groupby(x)[metric]
        mean, sem = g.mean(), g.sem().fillna(0)
        at = [ticks.index(k) + (i - (len(models) - 1) / 2) * 0.06 for k in mean.index]  # intervals side by side
        ax.errorbar(at, mean, yerr=1.96 * sem, color=color, marker=marker, markersize=4, linewidth=1.3, capsize=2, label=model)
    if floor:
        g = df.groupby(x)["noop_normed_ged"].mean()
        ax.plot([ticks.index(k) for k in g.index], g, color="#777777", linestyle="--", linewidth=1, label="unchanged query")
    ax.set_xticks(range(len(ticks)), [str(t) for t in ticks])
    ax.set_xlabel({"k_diff": "$k_{diff}$", "k_query": "$k_{query}$"}[x])
    save(fig, ax, out, name)


def bar_figure(table: pd.DataFrame, colors: dict, ylabel: str, out: Path, name: str, errors: pd.DataFrame | None = None, rotate=0):
    """Grouped bars: rows of ``table`` on the x axis, one bar per column."""
    fig, ax = new_axes(ylabel)
    width = 0.8 / len(table.columns)
    for j, column in enumerate(table.columns):
        at = [i + (j - (len(table.columns) - 1) / 2) * width for i in range(len(table))]
        ax.bar(at, table[column].fillna(0), width * 0.9, color=colors[column], label=column, ecolor="#333333", capsize=2,
               yerr=None if errors is None else errors[column].fillna(0))
    ax.set_xticks(range(len(table)), table.index, rotation=rotate, ha="right" if rotate else "center")
    save(fig, ax, out, name)


def diff_figures(df: pd.DataFrame, out: Path):
    for op in ops_in(df):
        part = df[df["op"] == op]
        k_diff = [d for d in K_DIFF if d in set(part["k_diff"])]  # mixed edits have k_diff >= 2
        for x, ticks in (("k_diff", k_diff), ("k_query", K_QUERY)):
            for metric in ("edit_f1", "exact", "normed_ged"):
                line_figure(part, x, ticks, metric, out, f"diff_{op}_{metric}_by_{x}", floor=metric == "normed_ged")
        for d in ordered(part["dataset"], DATASETS):
            line_figure(part[part["dataset"] == d], "k_diff", k_diff, "edit_f1", out, f"diff_{op}_edit_f1_by_k_diff_{slug(d)}")
    for metric in ("edit_f1", "exact"):
        for d in ordered(df["dataset"], DATASETS):
            g = df[df["dataset"] == d].groupby(["model", "op"])[metric]
            index = ordered(df.loc[df["dataset"] == d, "model"], MODELS)
            ops = ops_in(df[df["dataset"] == d])
            shape = lambda s: s.unstack("op").reindex(index=index, columns=ops).rename(columns=OP_LABEL)
            bar_figure(shape(g.mean()), {OP_LABEL[o]: c for o, c in OP_COLORS.items()}, f"Mean {EDIT[metric]}", out,
                       f"diff_overall_{metric}_{slug(d)}", shape(1.96 * g.sem()))


def qald_figures(df: pd.DataFrame, out: Path):
    run = df[df["n_gold_endpoint"].fillna(0) > 0]
    for system in ordered(run["system"], list(SYSTEM_LABEL)):
        part = run[run["system"] == system]
        models = ordered(part["model"], MODELS)
        g = part.groupby(["qtype", "model"])["f1_endpoint"]
        shape = lambda s: s.unstack("model").reindex(index=[t for t in QTYPES if t in set(part["qtype"])], columns=models).rename(index=QTYPES)
        colors = {m: c for m, (c, _) in zip(models, MODEL_STYLE)}
        bar_figure(shape(g.mean()), colors, "Mean answer $F_1$", out, f"qald_types_{system}", shape(1.96 * g.sem()), rotate=25)
    names = {"f1_endpoint": "Answers", "best_f1_endpoint": "Best variable", "f1_property": "Properties", "f1_entity": "Entities"}
    colors = dict(zip(names.values(), (c for c, _ in MODEL_STYLE)))
    for system in ordered(run["system"], list(SYSTEM_LABEL)):
        part = run[run["system"] == system]
        mean = part.groupby("model")[list(names)].mean().reindex(ordered(part["model"], MODELS))
        bar_figure(mean.rename(columns=names), colors, "Mean $F_1$", out, f"qald_overall_{system}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--results", type=Path, default=HERE / "results")
    parser.add_argument("--out", type=Path, default=HERE, help="directory of tables/ and figures/")
    args = parser.parse_args()
    tables, figures = args.out / "tables", args.out / "figures"
    tables.mkdir(parents=True, exist_ok=True)
    figures.mkdir(parents=True, exist_ok=True)

    diff = load(args.results, "diff_results_*.csv")
    if len(diff):
        print(diff.groupby(["dataset", "model", "op", "k_diff"]).size().unstack().to_string())
        diff_overall(diff, tables)
        datasets = ordered(diff["dataset"], DATASETS)
        diff_detail(diff, tables / "diff_k.tex", ", ".join(datasets), "tab:diff_k")
        for d in datasets:
            diff_detail(diff[diff["dataset"] == d], tables / f"diff_k_{slug(d)}.tex", d, f"tab:diff_k_{slug(d)}", ("edit_f1", "exact", "normed_ged"))
        diff_effort(diff, tables)
        diff_generator(diff, tables)
        diff_figures(diff, figures)
    else:
        print("No diff runs in", args.results)

    qald = load(args.results, "qald_results_test_*.csv")
    if len(qald):
        print(qald.groupby(["system", "model"]).size().to_string())
        qald_overall(qald, tables)
        qald_types(qald, tables)
        qald_figures(qald, figures)
    else:
        print("No QALD runs in", args.results)


if __name__ == "__main__":
    main()
