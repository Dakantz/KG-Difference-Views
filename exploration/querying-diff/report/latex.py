"""LaTeX tables (booktabs) of the benchmarks."""

from pathlib import Path

import pandas as pd

from report.common import fmt_num

Row = list[str]


def ranked(values: list[float | None]) -> list[str]:
    """Values with the best bold and the runner-up underlined (ties share the rank)."""
    rank = pd.Series(values, dtype=float).round(2).rank(ascending=False, method="min")
    text = [fmt_num(v) for v in values]
    if rank.count() < 2:
        return text
    style = {1: r"\textbf{{{}}}", 2: r"\underline{{{}}}"}
    return [style[r].format(t) if r in style else t for t, r in zip(text, rank, strict=True)]


def latex_table(
    path: Path,
    columns: str,
    header: list[str],
    groups: list[list[Row]],
    caption: str,
    label: str,
    wide: bool = True,
):
    """A booktabs table; ``groups`` of rows are separated by rules."""
    env, width = ("table*", r"\textwidth") if wide else ("table", r"\columnwidth")
    lines = [
        rf"\begin{{{env}}}[t]",
        r"\centering",
        r"\footnotesize",
        rf"\caption{{{caption}}}",
        rf"\label{{{label}}}",
        r"\setlength{\tabcolsep}{4pt}",
        rf"\resizebox{{{width}}}{{!}}{{%",
        rf"\begin{{tabular}}{{@{{}}{columns}@{{}}}}",
        r"\toprule",
        *header,
    ]
    for group in groups:
        lines.append(r"\midrule")
        lines += [" & ".join(row) + r" \\" for row in group]
    lines += [r"\bottomrule", r"\end{tabular}}", rf"\end{{{env}}}", ""]
    path.write_text("\n".join(lines))
    print("wrote", path)


def header_row(cells: list[str]) -> str:
    return " & ".join(cells) + r" \\"


def multirow(values: list[str]) -> list[str]:
    """Consecutive equal values as one \\multirow cell (blank cells below it)."""
    out = []
    for i, value in enumerate(values):
        if i and values[i - 1] == value:
            out.append("")
            continue
        end = next((j for j in range(i, len(values)) if values[j] != value), len(values))
        n = end - i
        out.append(rf"\multirow{{{n}}}{{*}}{{{value}}}" if n > 1 else value)
    return out


def set_leading(rows: list[Row], *columns: list[str]):
    """Fills the first cells of ``rows`` with the given columns, merged by multirow."""
    for i, column in enumerate(columns):
        for row, cell in zip(rows, multirow(column), strict=True):
            row[i] = cell


def spanned(names: list[str], span: int, first: int, lead: int) -> list[str]:
    """A header row of column groups of ``span`` columns from column ``first``, after
    ``lead`` empty cells, and the rules under the groups."""
    head = header_row([""] * lead + [rf"\multicolumn{{{span}}}{{c}}{{{n}}}" for n in names])
    rules = " ".join(
        rf"\cmidrule(lr){{{first + i * span}-{first + (i + 1) * span - 1}}}" for i in range(len(names))
    )
    return [head, rules]


def with_std(cells: list[str], values: list, stds: list) -> list[str]:
    """Ranked cells followed by their small standard deviation, where there is a value."""
    return [
        cell if value is None or pd.isna(value) else rf"{cell}\,{{\scriptsize$\pm${std:.2f}}}"
        for cell, value, std in zip(cells, values, stds, strict=True)
    ]
