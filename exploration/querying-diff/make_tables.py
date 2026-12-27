"""Aggregates the runs in results/ into tables/*.tex and figures/ (tikz .tex, PNGs in figures/rendered).

    python make_tables.py [--results results] [--out .]

What has no runs is skipped. Names, colours and formats are those of querying/result_parse.py.
"""

import argparse
from pathlib import Path

from report_common import HERE, load
from report_figures import diff_figures, qald_figures
from report_diff import diff_tables
from report_qald import qald_tables


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--results", type=Path, default=HERE / "results")
    parser.add_argument("--out", type=Path, default=HERE, help="directory of tables/ and figures/")
    args = parser.parse_args()
    if not args.results.is_dir():
        raise SystemExit(f"No results directory {args.results}")
    tables, figures = args.out / "tables", args.out / "figures"
    tables.mkdir(parents=True, exist_ok=True)
    figures.mkdir(parents=True, exist_ok=True)

    diff = load(args.results, "diff_results_*.csv")
    if len(diff):
        print(diff.groupby(["dataset", "model", "op", "k_diff"]).size().unstack().to_string())
        diff_tables(diff, tables)
        diff_figures(diff, figures)
    else:
        print("No diff runs in", args.results)

    qald = load(args.results, "qald_results_test_*.csv")
    if len(qald):
        print(qald.groupby(["system", "model"]).size().to_string())
        qald_tables(qald, tables)
        qald_figures(qald, figures)
    else:
        print("No QALD runs in", args.results)


if __name__ == "__main__":
    main()
