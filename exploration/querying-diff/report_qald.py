"""Tables of the QALD-9-plus benchmark."""

from pathlib import Path

import pandas as pd

from report_common import BOLD, LABELS, MODELS, QTYPES, SYSTEM_LABEL, UP, ordered
from report_latex import header_row, latex_table, ranked, set_leading

ANSWER_COLUMNS = ["precision_endpoint", "recall_endpoint", "f1_endpoint", "best_f1_endpoint"]
STRUCTURE_COLUMNS = ["class_recall", "f1_property", "f1_entity"]
# header -> column of qald_overall
OVERALL_COLUMNS = {
    "P": "precision_endpoint",
    "R": "recall_endpoint",
    "$F_1$": "f1_endpoint",
    "$F_1$ QALD": "f1_qald",
    "$F_{1,best}$": "best_f1_endpoint",
    "$F_{1,data}$": "f1_dataset",
    "$R_{class}$": "class_recall",
    "$F_{1,prop.}$": "f1_property",
    "$F_{1,entity}$": "f1_entity",
}


def qald_means(df: pd.DataFrame, by: list[str]) -> pd.DataFrame:
    """P/R/F1 over the questions with gold answers on the endpoint; F1 QALD (from the macro
    P and R of the QALD convention) over all with an executable gold query."""
    run = df[df["f1_endpoint"].notna()]
    answerable = run[run["n_gold_endpoint"] > 0]
    out = answerable.groupby(by)[ANSWER_COLUMNS].mean()
    macro = run.groupby(by)[["precision_qald_endpoint", "recall_endpoint"]].mean()
    p, r = macro["precision_qald_endpoint"], macro["recall_endpoint"]
    out["f1_qald"] = (2 * p * r / (p + r)).fillna(0)
    out["n"] = answerable.groupby(by).size()
    dataset = df[df["n_gold_dataset"] > 0].groupby(by)["f1_dataset"].mean()
    structure = df.groupby(by)[STRUCTURE_COLUMNS].mean()
    return out.join(dataset, how="outer").join(structure, how="outer")


def by_system(rows: list[list[str]]) -> list[list[list[str]]]:
    """Row groups, a new one where the (multirow) system cell is set."""
    groups: list[list[list[str]]] = []
    for row in rows:
        if row[0]:
            groups.append([])
        groups[-1].append(row)
    return groups


def system_rows(keys: list[tuple[str, str]], columns: list[list[str]]) -> list[list[str]]:
    """A row per (system, model) with its cells of every column, systems merged."""
    rows = [[SYSTEM_LABEL[s], m, *(column[i] for column in columns)] for i, (s, m) in enumerate(keys)]
    set_leading(rows, [row[0] for row in rows])
    return rows


def qald_overall(df: pd.DataFrame, out: Path):
    mean = qald_means(df, ["system", "model"])
    keys = [(s, m) for s in SYSTEM_LABEL for m in ordered(df["model"], MODELS) if (s, m) in mean.index]
    columns = [ranked([mean.loc[k, c] for k in keys]) for c in OVERALL_COLUMNS.values()]
    rows = system_rows(keys, columns)
    header = [
        r" & & \multicolumn{6}{c}{Answers} & \multicolumn{3}{c}{Query structure} \\",
        r"\cmidrule(lr){3-8} \cmidrule(lr){9-11}",
        header_row([LABELS["system"], LABELS["model"], *(c + UP for c in OVERALL_COLUMNS)]),
    ]
    latex_table(
        out / "qald_overall.tex",
        "ll" + "c" * len(OVERALL_COLUMNS),
        header,
        by_system(rows),
        r"QALD-9-plus (DBpedia, English test questions). P, R, $F_1$: macro precision, recall and $F_1$ of the answers"
        rf" against those the gold query has on our endpoint, over the {int(mean['n'].max())} questions with any;"
        r" $F_1$ QALD: from macro P and R with the QALD convention (no answer has precision 1), over all executable"
        r" gold queries; $F_{1,best}$: if the best fitting variable of the graph is taken as the answer;"
        r" $F_{1,data}$: against the answers in the dataset; $R_{class}$, $F_{1,prop.}$, $F_{1,entity}$: classes,"
        rf" properties and entities of the gold query found. Per column, {BOLD}.",
        "tab:qald_overall",
    )


def question_count(counts: pd.Series, qtype: str) -> int:
    n = counts.get(qtype, 0)
    return 0 if pd.isna(n) else int(n)


def qald_types(df: pd.DataFrame, out: Path):
    types = [t for t in QTYPES if t in set(df["qtype"])]
    mean = qald_means(df, ["system", "model", "qtype"])
    runs = set(zip(df["system"], df["model"], strict=True))
    keys = [(s, m) for s in SYSTEM_LABEL for m in ordered(df["model"], MODELS) if (s, m) in runs]
    counts = mean["n"].groupby("qtype").max()
    columns = [ranked([mean["f1_endpoint"].get((*k, t)) for k in keys]) for t in types]
    rows = system_rows(keys, columns)
    type_headers = [rf"{QTYPES[t]} ({question_count(counts, t)})" for t in types]
    latex_table(
        out / "qald_types.tex",
        "ll" + "c" * len(types),
        [header_row([LABELS["system"], LABELS["model"], *type_headers])],
        by_system(rows),
        r"Macro $F_1$ of the answers on QALD-9-plus by the form of the gold query (number of questions"
        r" with gold answers on our endpoint). Superlatives (ORDER BY/LIMIT) cannot be expressed by"
        rf" the query graph. Per column, {BOLD}.",
        "tab:qald_types",
    )


def qald_tables(df: pd.DataFrame, tables: Path):
    qald_overall(df, tables)
    qald_types(df, tables)
