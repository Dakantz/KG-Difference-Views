"""Aggregate query-generation eval results into the paper's tables and figures.

Groups only by dataset, model and system (raw / aligned / agent).
Run from anywhere: `uv run --project backend python exploration/querying/result_parse.py`.
"""

import glob
import json
import os
import re
from collections import Counter
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import scipy.stats as stats
import tikzplotlib

os.chdir(Path(__file__).parent)

MODEL_MAP = {
    "NousResearch Hermes 3 Llama 3.2 3B": "Hermes 3 3B",
    "NousResearch Hermes 3 Llama 3.1 8B": "Hermes 3 8B",
    "NousResearch Hermes 3 Llama 3.1 70B": "Hermes 3 70B",
    "bartowski Mistral Small Instruct": "Mistral Small 24B",
    "bartowski Qwen2.5 Coder 32B": "Qwen2.5 Coder 32B",
    "bartowski Qwen2.5 32B Instruct": "Qwen2.5 Instruct 32B",
    "Qwen3.8 27B Q4": "Qwen3.8 27B",
    "unsloth Qwen3.8 27B GGUF": "Qwen3.8 27B",
    "qwen3.8 flash next": "Qwen3.8 Flash Next",
    "LiquidAI LFM3 1.7B": "LFM3 1.7B",
    "LFM3 1.7B": "LFM3 1.7B",
}
MODELS = ["LFM3 1.7B", "Qwen3.8 27B", "Qwen3.8 Flash Next"]  # plot/table order
# cfg_name -> name shown in the tables
DATASET_MAP = {"HERO Phenoclinical": "HERO Phenoc."}
DATASETS = ["DBpedia", "UniProt", "HERO Phenoc."]
SYSTEMS = ["raw", "aligned", "agent"]
# Paul Tol "bright": colour-blind safe, distinct in greyscale too.
SYSTEM_COLORS = {"raw": "#BBBBBB", "aligned": "#4477AA", "agent": "#EE6677"}
METRICS = ["f1_score", "f1_score_rel", "normed_ged"]
LABELS = {
    "f1_score": "$F_{1,node}$",
    "f1_score_rel": "$F_{1,rel.}$",
    "normed_ged": r"$\GED$",  # math-mode macro defined in the paper
    "dataset": "Dataset",
    "model": "\\gls{lm}",
    "system": "System",
    "stat": "Statistic",
    "generator": "Query Origin",
}


def slug(name: str) -> str:
    """File-name-safe dataset name, e.g. 'HERO Phenoc.' -> 'HERO_Phenoc'."""
    return re.sub(r"\W+", "_", name).strip("_")


def model_of(f: str) -> str:
    """Display model name from a results/history file name."""
    name = (
        re.findall(r"eval_(?:results|history)_[\w ]+_(.+)\.csv", f)[0]
        .replace("_", " ")
        .replace("-", " ")
    )
    return next((v for k, v in MODEL_MAP.items() if name.startswith(k)), name)


def load() -> pd.DataFrame:
    dfs = []
    for f in glob.glob("results_agents/eval_results_*.csv"):
        try:
            df = pd.read_csv(f, index_col=0)
            df["model"] = model_of(f)
            dfs.append(df)
        except Exception as e:
            print(f"Error reading {f}: {e}")
    df = pd.concat(dfs, ignore_index=True)
    df["dataset"] = df["cfg_name"].str.strip().replace(DATASET_MAP)
    df = df.rename(columns={"stage": "system"})
    df = df[
        df["model"].isin(MODELS)
        & df["dataset"].isin(DATASETS)
        & df["system"].isin(SYSTEMS)
    ]
    df = df.dropna(subset=METRICS)
    for col, prefix in [("erl", "exp"), ("predicted_erl", "ins")]:
        erl = df[col].map(lambda x: json.loads(x) if isinstance(x, str) else {})
        df[f"{prefix}_nodes"] = erl.map(lambda e: len(e.get("entities") or []))
        df[f"{prefix}_links"] = erl.map(lambda e: len(e.get("relations") or []))
    return df


def summarize(df: pd.DataFrame) -> pd.DataFrame:
    """Q1/median/Q3/mean per (dataset, model, system), stat as last index level."""
    g = df.groupby(["dataset", "model", "system"])[METRICS]
    q = g.quantile([0.25, 0.5, 0.75]).rename(
        index={0.25: "Q1", 0.5: "median", 0.75: "Q3"}
    )
    m = g.mean().assign(stat="mean").set_index("stat", append=True)
    out = pd.concat([q.rename_axis(m.index.names), m]).reset_index()
    order = {
        "dataset": DATASETS,
        "model": MODELS,
        "system": SYSTEMS,
        "stat": ["Q1", "median", "Q3", "mean"],
    }
    out = out.sort_values(
        list(order), key=lambda c: c.map({v: i for i, v in enumerate(order[c.name])})
    )
    return out.set_index(list(order))


def write_tex(df: pd.DataFrame, path: str, caption: str, label: str):
    df = df.rename(columns=LABELS).rename_axis(
        [LABELS.get(n, n) for n in df.index.names]
    )
    Path(path).write_text(
        df.to_latex(float_format="%.2f", caption=caption, label=label)
    )


HIGHER_BETTER = {
    "f1_score": True,
    "f1_score_rel": True,
    "normed_ged": True,
}  # 1 - GED/size, a similarity
# Systems compared in the agent-vs-structured table, with their display names.
AGENT_TABLE_SYSTEMS = {
    "aligned": r"Constrained \gls{lm}~\cite{Kantz2025graph}",
    "agent": "Agent (ours)",
}


def fmt_num(v: float) -> str:
    return "--" if pd.isna(v) else f"{v:.2f}"


def fmt_tokens(v: float) -> str:
    """18000 -> 18k, 1.2e6 -> 1.2M."""
    if pd.isna(v):
        return "--"
    return f"{v / 1e6:.1f}M" if v >= 1e6 else f"{v / 1e3:.0f}k" if v >= 1e3 else f"{v:.0f}"


# Plain means (no ranking) in the per-k table: header -> cell from the row of means.
# No expected |N| column, it equals k.
COUNTS = ["ins_nodes", "ins_links", "exp_links", "n_total_tokens", "n_tool_errors"]
COUNT_COLS = {
    r"ins.\ $|N|$": lambda r: fmt_num(r["ins_nodes"]),
    r"ins./exp.\ $|E|$": lambda r: rf"{fmt_num(r['ins_links'])}\,/\,{fmt_num(r['exp_links'])}",
    "Tokens": lambda r: fmt_tokens(r["n_total_tokens"]),
    "Tool errors": lambda r: fmt_num(r["n_tool_errors"]),
}
K_TABLE_KS = [2, 3, 5, 7]
CAPTION = (
    r"Mean\,$\pm$\,standard deviation of our agent and the constrained \gls{lm} pipeline"
    r" per model over DBpedia, UniProt, and HERO Phenoclinical on the text-to-graph-query benchmark"
    r" for graph reconstruction (pipeline and benchmark from~\cite{Kantz2025graph}). $\uparrow$: higher is better; per dataset,"
    r" the best mean is \textbf{bold}, the runner-up \underline{underlined}."
)
K_CAPTION = (
    r"Mean\,$\pm$\,standard deviation of our agent per model and number of query nodes $k$ over DBpedia,"
    r" UniProt, and HERO Phenoclinical on the text-to-graph-query benchmark for graph"
    r" reconstruction~\cite{Kantz2025graph}."
    r" ins.\ $|N|$: mean number of nodes the agent inserted (expected: $k$);"
    r" ins./exp.\ $|E|$: mean number of links the agent inserted / of the expected query graph;"
    r" Tokens: mean input and output tokens summed over all \gls{lm} calls of a query;"
    r" Tool errors: mean number of tool calls per query that returned an error."
    r" $\uparrow$: higher is better; per $k$ and dataset, the best"
    r" mean is \textbf{bold}, the runner-up \underline{underlined}."
)
ARROW = {m: r"$\uparrow$" if HIGHER_BETTER[m] else r"$\downarrow$" for m in METRICS}


def metric_cells(df: pd.DataFrame, keys: list[str], rank_levels: list[int]):
    """cell(key, metric) -> 'mean ± std'; best mean per `rank_levels` group bold, runner-up underlined."""
    g = df.groupby(keys)[METRICS]
    mean, std = g.mean(), g.std().fillna(0)
    rank = pd.concat(
        [
            mean[m].groupby(level=rank_levels).rank(ascending=not HIGHER_BETTER[m], method="min")
            for m in METRICS
        ],
        axis=1,
    )

    def cell(key, m):
        if key not in mean.index:
            return "--"
        v = f"{mean.loc[key, m]:.2f}"
        v = {1: rf"\textbf{{{v}}}", 2: rf"\underline{{{v}}}"}.get(rank.loc[key, m], v)
        return rf"{v}\,{{\scriptsize$\pm${std.loc[key, m]:.2f}}}"

    return mean.index, cell


def agent_k_table(df: pd.DataFrame) -> str:
    """Agent only, rows k/dataset/model: metrics plus mean expected/inserted nodes and links, tokens, tool errors."""
    keys = ["n_nodes", "dataset", "model"]
    df = df[df["system"].eq("agent") & df["n_nodes"].isin(K_TABLE_KS)]
    index, cell = metric_cells(df, keys, [0, 1])
    # reindex: token counts are missing in runs from before they were recorded
    counts = df.reindex(columns=keys + list(COUNTS)).groupby(keys).mean()
    ncol = 3 + len(METRICS) + len(COUNT_COLS)
    lines = [
        r"\begin{table*}[t]",
        r"\centering",
        r"\footnotesize",
        r"\caption{" + K_CAPTION + "}",
        r"\label{tab:compare_agent_k}",
        r"\setlength{\tabcolsep}{4pt}",
        r"\resizebox{\textwidth}{!}{%",
        r"\begin{tabular}{@{}lll" + "c" * (len(METRICS) + len(COUNT_COLS)) + "@{}}",
        r"\toprule",
        " & ".join(
            ["$k$", LABELS["dataset"], LABELS["model"]]
            + [f"{LABELS[m]} {ARROW[m]}" for m in METRICS]
            + list(COUNT_COLS)
        )
        + r" \\",
    ]
    for k in K_TABLE_KS:
        rows = [(k, d, mo) for d in DATASETS for mo in MODELS if (k, d, mo) in index]
        if not rows:
            continue
        lines.append(r"\midrule")
        for i, key in enumerate(rows):
            d = key[1]
            new_d = i == 0 or rows[i - 1][1] != d
            if i and new_d:
                lines.append(rf"\cmidrule(l){{2-{ncol}}}")
            cells = [
                rf"\multirow{{{len(rows)}}}{{*}}{{{k}}}" if i == 0 else "",
                rf"\multirow{{{sum(r[1] == d for r in rows)}}}{{*}}{{{d}}}" if new_d else "",
                key[2],
            ]
            cells += [cell(key, m) for m in METRICS]
            cells += [f(counts.loc[key]) for f in COUNT_COLS.values()]
            lines.append(" & ".join(cells) + r" \\")
    lines += [r"\bottomrule", r"\end{tabular}}", r"\end{table*}", ""]
    return "\n".join(lines)


def agent_structured_table(df: pd.DataFrame) -> str:
    """Two-column (table*) booktabs table of mean ± std: rows model/system, column groups per dataset.

    Best mean per dataset and metric bold, runner-up underlined. Needs \\usepackage{booktabs, multirow, graphicx}.
    """
    df = df[df["system"].isin(AGENT_TABLE_SYSTEMS)]
    index, cell = metric_cells(df, ["dataset", "model", "system"], [0])
    arrow = ARROW

    n = len(METRICS)
    lines = [
        r"\begin{table*}[t]",
        r"\centering",
        r"\footnotesize",
        r"\caption{" + CAPTION + "}",
        r"\label{tab:compare_agent_structured}",
        r"\setlength{\tabcolsep}{4pt}",
        r"\resizebox{\textwidth}{!}{%",
        r"\begin{tabular}{@{}ll" + "c" * n * len(DATASETS) + "@{}}",
        r"\toprule",
        " & "
        + "".join(rf" & \multicolumn{{{n}}}{{c}}{{{d}}}" for d in DATASETS)
        + r" \\",
        " ".join(
            rf"\cmidrule(lr){{{3 + i * n}-{2 + (i + 1) * n}}}"
            for i in range(len(DATASETS))
        ),
        " & ".join(
            [LABELS["model"], LABELS["system"]]
            + [f"{LABELS[m]} {arrow[m]}" for m in METRICS] * len(DATASETS)
        )
        + r" \\",
        r"\midrule",
    ]
    for mi, mo in enumerate(MODELS):
        ss = [
            s
            for s in AGENT_TABLE_SYSTEMS
            if any((d, mo, s) in index for d in DATASETS)
        ]
        if mi and ss:
            lines.append(rf"\cmidrule(l){{2-{2 + n * len(DATASETS)}}}")
        for si, s in enumerate(ss):
            ms = rf"\multirow{{{len(ss)}}}{{*}}{{{mo}}}" if si == 0 else ""
            cells = [cell((d, mo, s), m) for d in DATASETS for m in METRICS]
            lines.append(" & ".join([ms, AGENT_TABLE_SYSTEMS[s]] + cells) + r" \\")
    lines += [r"\bottomrule", r"\end{tabular}}", r"\end{table*}", ""]
    return "\n".join(lines)


# Tool error message -> reason (first match wins).
ERROR_REASONS = {
    "filter": r"needs either a class_uri",
    "args": r"Unknown arguments|required positional argument",
    "internal": r"^Tool \S+ raised",
    "id": r"is not in the query graph",
    "class": r"^Class .* does not exist",
    "property": r"^Property .* does not exist",
}
# Table column -> (reasons summed, caption explanation). Internal errors are bugs in our tools,
# not agent mistakes, so the table leaves them out.
ERROR_COLUMNS = {
    "Invalid calls": (
        ["filter", "args", "id"],
        "tool calls with missing or unknown arguments, \\texttt{search\\_links} without a class or"
        " subject to filter by, or ids not in the query graph",
    ),
    "Class": (["class"], "class invalid w.r.t.\\ the ontology"),
    "Prop.": (["property"], "property invalid w.r.t.\\ the ontology"),
}


def error_reason(error: str) -> str:
    return next((r for r, pat in ERROR_REASONS.items() if re.search(pat, error)), "other")


def load_tool_errors() -> pd.DataFrame:
    """Failed tool calls per query and reason, from the agent chat histories."""
    rows = []
    for f in glob.glob("results_agents/eval_history_*.csv"):
        h = pd.read_csv(f, usecols=["cfg_name", "history"])
        for cfg, history in zip(h["cfg_name"], h["history"]):
            reasons = Counter()
            for item in json.loads(history):
                if item.get("type") != "function_call_output":
                    continue
                try:
                    error = json.loads(item["output"]).get("error")
                except (ValueError, AttributeError):
                    continue
                if error:
                    reasons[error_reason(str(error))] += 1
            rows.append({"dataset": DATASET_MAP.get(cfg.strip(), cfg.strip()), "model": model_of(f), **reasons})
    cols = [*ERROR_REASONS, "other"]
    return pd.DataFrame(rows).reindex(columns=["dataset", "model", *cols]).fillna({c: 0 for c in cols})


def tool_error_table(errors: pd.DataFrame) -> str:
    """Single-column table: mean failed tool calls per query by reason, rows dataset/model."""
    mean = errors.groupby(["dataset", "model"]).mean(numeric_only=True)
    expl = "; ".join(f"{c}: {e}" for c, (_, e) in ERROR_COLUMNS.items())
    lines = [
        r"\begin{table}[t]",
        r"\centering",
        r"\footnotesize",
        r"\caption{Mean number of failed tool calls per query of our agent by reason, per dataset and"
        rf" model. {expl}.}}",
        r"\label{tab:tool_errors}",
        r"\setlength{\tabcolsep}{3pt}",
        r"\resizebox{\columnwidth}{!}{%",
        r"\begin{tabular}{@{}ll" + "c" * len(ERROR_COLUMNS) + "@{}}",
        r"\toprule",
        " & ".join([LABELS["dataset"], LABELS["model"], *ERROR_COLUMNS]) + r" \\",
    ]
    for d in DATASETS:
        rows = [mo for mo in MODELS if (d, mo) in mean.index]
        if not rows:
            continue
        lines.append(r"\midrule")
        for i, mo in enumerate(rows):
            v = mean.loc[(d, mo)]
            cells = [rf"\multirow{{{len(rows)}}}{{*}}{{{d}}}" if i == 0 else "", mo]
            cells += [f"{v[rs].sum():.2f}" for rs, _ in ERROR_COLUMNS.values()]
            lines.append(" & ".join(cells) + r" \\")
    lines += [r"\bottomrule", r"\end{tabular}}", r"\end{table}", ""]
    return "\n".join(lines)


def tables(df: pd.DataFrame):
    summary = summarize(df)
    Path("tables/compare_agent_structured.tex").write_text(agent_structured_table(df))
    Path("tables/compare_agent_k.tex").write_text(agent_k_table(df))
    errors = load_tool_errors()
    # the histories must count the same failures as n_tool_errors in the results
    keys = ["dataset", "model"]
    from_results = df[df["system"].eq("agent")].groupby(keys)["n_tool_errors"].mean()
    from_history = errors.groupby(keys).mean(numeric_only=True).sum(axis=1)
    assert np.allclose(from_results, from_history.reindex(from_results.index)), "tool error counts differ"
    Path("tables/tool_errors.tex").write_text(tool_error_table(errors))
    for dataset in DATASETS:
        write_tex(
            summary.xs(dataset),
            f"tables/compare_model_{slug(dataset)}.tex",
            f"Comparison of models for {dataset}",
            f"tab:compare_model_{dataset}",
        )
    merged = (
        summary.unstack("dataset")
        .swaplevel(axis=1)
        .reindex(summary.droplevel("dataset").index.unique())
    )
    merged = merged.reindex(
        columns=pd.MultiIndex.from_product([DATASETS, METRICS])
    ).dropna(how="all")
    merged.columns = [f"{d} {LABELS[m]}" for d, m in merged.columns]
    write_tex(
        merged,
        "tables/compare_model_merged.tex",
        f"Comparison of models for {', '.join(DATASETS)}",
        "tab:compare_model_merged",
    )

    # Query origin comparison (smallest model, DBpedia).
    qg = df[
        df["model"].eq("LFM3 1.7B")
        & df["dataset"].eq("DBpedia")
        & df["system"].ne("agent")
    ]
    write_tex(
        qg.groupby(["generator", "system"])[["f1_score", "normed_ged"]]
        .mean()
        .add_prefix("Mean "),
        "tables/compare_gen_query.tex",
        "Comparison of query generation methods for LFM3 1.7B on DBpedia with one shot prompts.",
        "tab:compare_gen_query",
    )
    aligned = qg[qg["system"] == "aligned"]
    human = aligned.loc[aligned["generator"] == "human", "f1_score"]
    for origin in ["llama", "templated"]:
        t = stats.ttest_ind(
            aligned.loc[aligned["generator"] == origin, "f1_score"],
            human,
            equal_var=False,
        )
        print(
            f"Welch t-test {origin} vs human (aligned F1): t={t.statistic:.3f}, p={t.pvalue:.3f}"
        )


def figures(df: pd.DataFrame):
    plt.rcParams.update(
        {"figure.facecolor": "white", "axes.facecolor": "white", "font.size": 9}
    )
    g = df.groupby(["dataset", "model", "system"])[METRICS]
    mean, sem = g.mean(), g.sem().fillna(0)
    width = 0.26
    for dataset in DATASETS:
        for metric in METRICS:
            fig, ax = plt.subplots(figsize=(3.4, 2.0))
            for xi, model in enumerate(MODELS):
                present = [s for s in SYSTEMS if (dataset, model, s) in mean.index]
                for j, system in enumerate(present):
                    key = (dataset, model, system)
                    ax.bar(
                        xi + (j - (len(present) - 1) / 2) * width,
                        mean.loc[key, metric],
                        width * 0.9,
                        yerr=1.96 * sem.loc[key, metric],
                        color=SYSTEM_COLORS[system],
                        ecolor="#333333",
                        capsize=2,
                        label=system,
                    )
            ax.set_xticks(range(len(MODELS)), MODELS)
            ax.set_ylabel(f"Mean {LABELS[metric]}")
            ax.set_ylim(0, 1)
            ax.set_yticks(np.linspace(0, 1, 5))
            ax.grid(axis="y", color="#DDDDDD", linewidth=0.5)
            ax.set_axisbelow(True)
            ax.spines[["top", "right"]].set_visible(False)
            # dedupe legend entries (raw/aligned appear once per model)
            handles = dict(zip(*reversed(ax.get_legend_handles_labels())))

            def save(suffix: str):
                tikzplotlib.save(
                    f"figures/compare_{slug(dataset)}_{metric}{suffix}.tex",
                    axis_width="\\linewidth",
                    axis_height="0.55\\linewidth",
                    extra_axis_parameters=[
                        "legend style={font=\\footnotesize, draw=none, fill=none, at={(0.5,1.02)}, anchor=south}",
                        "ybar legend",
                    ],
                )

            save("")
            ax.legend(
                handles.values(),
                handles.keys(),
                ncols=3,
                frameon=False,
                loc="lower center",
                bbox_to_anchor=(0.5, 1.0),
            )
            save("_legend")
            if preview := os.environ.get("PREVIEW_DIR"):
                fig.tight_layout()
                fig.savefig(f"{preview}/compare_{dataset}_{metric}.png", dpi=150)
            plt.close(fig)


if __name__ == "__main__":
    df = load()
    print(df.groupby(["dataset", "model", "system"]).size().to_string())
    tables(df)
    figures(df)
