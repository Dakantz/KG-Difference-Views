"""Figures of both benchmarks: tikz (without and with legend) and PNGs in figures/rendered."""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402
import tikzplotlib  # noqa: E402

from report.common import (  # noqa: E402
    DATASETS, EDIT, K_DIFF, K_QUERY, LABELS, MODEL_STYLE, MODELS, OP_COLORS, OP_LABEL, QTYPES,
    SYSTEM_LABEL, ops_in, ordered, slug,
)

LEGEND_STYLE = "legend style={font=\\footnotesize, draw=none, fill=none, at={(0.5,1.02)}, anchor=south}"
X_LABEL = {"k_diff": "$k_{diff}$", "k_query": "$k_{query}$"}
# bars per question type in qald_figures, by column
QALD_OVERALL = {
    "f1_endpoint": "Answers",
    "best_f1_endpoint": "Best variable",
    "f1_property": "Properties",
    "f1_entity": "Entities",
}


def styles(n: int) -> list[tuple[str, str]]:
    """Colour and marker of n models (or bars)."""
    if n > len(MODEL_STYLE):
        raise ValueError(f"{n} models, but styles for only {len(MODEL_STYLE)}: extend MODEL_STYLE")
    return MODEL_STYLE[:n]


def save(fig, ax, out: Path, name: str):
    """Tikz without and with legend, and the PNG with it."""
    handles = dict(zip(*reversed(ax.get_legend_handles_labels()), strict=True))
    if legend := ax.get_legend():
        legend.remove()

    def tikz(suffix: str):
        tikzplotlib.save(
            str(out / f"{name}{suffix}.tex"),
            figure=fig,
            axis_width="\\linewidth",
            axis_height="0.55\\linewidth",
            extra_axis_parameters=[LEGEND_STYLE],
        )

    tikz("")
    ax.legend(
        handles.values(), handles.keys(), ncols=min(3, len(handles)), frameon=False,
        loc="lower center", bbox_to_anchor=(0.5, 1.0),
    )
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


def clipped(mean: pd.Series, err: pd.Series) -> list[pd.Series]:
    """Asymmetric error bars of a [0, 1] metric: the 95% interval cut at 0 and 1."""
    mean, err = mean.fillna(0), err.fillna(0)
    return [mean - (mean - err).clip(lower=0), (mean + err).clip(upper=1) - mean]


def line_figure(df: pd.DataFrame, x: str, ticks: list, metric: str, out: Path, name: str, floor: bool = False):
    """Mean with 95% interval per model over k_diff or k_query."""
    fig, ax = new_axes(f"Mean {EDIT[metric]}")
    models = ordered(df["model"], MODELS)
    for i, (model, (color, marker)) in enumerate(zip(models, styles(len(models)), strict=True)):
        values = df[df["model"] == model].groupby(x)[metric]
        mean, sem = values.mean(), values.sem().fillna(0)
        # the intervals of the models side by side
        offset = (i - (len(models) - 1) / 2) * 0.06
        at = [ticks.index(k) + offset for k in mean.index]
        ax.errorbar(at, mean, yerr=clipped(mean, 1.96 * sem), color=color, marker=marker, markersize=4, linewidth=1.3,
                    capsize=2, label=model)
    if floor:
        noop = df.groupby(x)["noop_normed_ged"].mean()
        ax.plot([ticks.index(k) for k in noop.index], noop, color="#777777", linestyle="--", linewidth=1,
                label="unchanged query")
    ax.set_xticks(range(len(ticks)), [str(t) for t in ticks])
    ax.set_xlabel(X_LABEL[x])
    save(fig, ax, out, name)


def bar_figure(table: pd.DataFrame, colors: dict, ylabel: str, out: Path, name: str,
               errors: pd.DataFrame | None = None, rotate=0):
    """Grouped bars: rows of ``table`` on the x axis, one bar per column."""
    fig, ax = new_axes(ylabel)
    width = 0.8 / len(table.columns)
    for j, column in enumerate(table.columns):
        at = [i + (j - (len(table.columns) - 1) / 2) * width for i in range(len(table))]
        ax.bar(at, table[column].fillna(0), width * 0.9, color=colors[column], label=column, ecolor="#333333",
               capsize=2, yerr=None if errors is None else clipped(table[column], errors[column]))
    ax.set_xticks(range(len(table)), table.index, rotation=rotate, ha="right" if rotate else "center")
    save(fig, ax, out, name)


def ops_table(series: pd.Series, models: list[str], ops: list[str]) -> pd.DataFrame:
    """A (model, op) series as table, models as rows and ops as columns."""
    return series.unstack("op").reindex(index=models, columns=ops).rename(columns=OP_LABEL)


def diff_figures(df: pd.DataFrame, out: Path):
    for op in ops_in(df):
        part = df[df["op"] == op]
        k_diff = [d for d in K_DIFF if d in set(part["k_diff"])]  # mixed edits have k_diff >= 2
        for x, ticks in (("k_diff", k_diff), ("k_query", K_QUERY)):
            for metric in ("edit_f1", "exact", "normed_ged"):
                line_figure(part, x, ticks, metric, out, f"diff_{op}_{metric}_by_{x}", floor=metric == "normed_ged")
        for d in ordered(part["dataset"], DATASETS):
            line_figure(part[part["dataset"] == d], "k_diff", k_diff, "edit_f1", out,
                        f"diff_{op}_edit_f1_by_k_diff_{slug(d)}")
    colors = {OP_LABEL[op]: color for op, color in OP_COLORS.items()}
    for metric in ("edit_f1", "exact"):
        for d in ordered(df["dataset"], DATASETS):
            part = df[df["dataset"] == d]
            values = part.groupby(["model", "op"])[metric]
            models, ops = ordered(part["model"], MODELS), ops_in(part)
            bar_figure(ops_table(values.mean(), models, ops), colors, f"Mean {EDIT[metric]}", out,
                       f"diff_overall_{metric}_{slug(d)}", ops_table(1.96 * values.sem(), models, ops))


def qtype_table(series: pd.Series, qtypes: list[str], models: list[str]) -> pd.DataFrame:
    """A (qtype, model) series as table, question types as rows and models as columns."""
    return series.unstack("model").reindex(index=qtypes, columns=models).rename(index=QTYPES)


def qald_figures(df: pd.DataFrame, out: Path):
    run = df[df["n_gold_endpoint"].fillna(0) > 0]
    systems = ordered(run["system"], list(SYSTEM_LABEL))
    for system in systems:
        part = run[run["system"] == system]
        models = ordered(part["model"], MODELS)
        qtypes = [t for t in QTYPES if t in set(part["qtype"])]
        values = part.groupby(["qtype", "model"])["f1_endpoint"]
        colors = {m: c for m, (c, _) in zip(models, styles(len(models)), strict=True)}
        bar_figure(qtype_table(values.mean(), qtypes, models), colors, "Mean answer $F_1$", out,
                   f"qald_types_{system}", qtype_table(1.96 * values.sem(), qtypes, models), rotate=25)
    colors = dict(zip(QALD_OVERALL.values(), (c for c, _ in styles(len(QALD_OVERALL))), strict=True))
    for system in systems:
        part = run[run["system"] == system]
        mean = part.groupby("model")[list(QALD_OVERALL)].mean().reindex(ordered(part["model"], MODELS))
        bar_figure(mean.rename(columns=QALD_OVERALL), colors, "Mean $F_1$", out, f"qald_overall_{system}")
