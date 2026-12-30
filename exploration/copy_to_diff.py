#!/bin/python

import os
import shutil
import sys
import argparse
from pathlib import Path


def main():
    argparser = argparse.ArgumentParser(
        description="Copy figures and tables to target directory."
    )
    argparser.add_argument(
        "--target_dir",
        type=str,
        default=os.path.expanduser("~/tugraz/cgv/papers/2027/swj-diffviews/generated"),
        help="Target directory to copy figures and tables to.",
    )
    argparser.add_argument(
        "--in-dirs",
        nargs="+",
        default=[
            "querying/figures",
            "querying/tables",
            "querying-diff/figures",
            "querying-diff/tables",
            "figures/out",
        ],
        help="Input directories to copy from.",
    )
    args = argparser.parse_args()
    target_dir = Path(args.target_dir)
    missing = [d for d in args.in_dirs if not os.path.exists(d)]
    for in_dir in args.in_dirs:
        if in_dir in missing:
            continue
        t = Path(target_dir).joinpath(*Path(in_dir).parts[-2:])
        t.mkdir(parents=True, exist_ok=True)
        print(f"Copying from {in_dir} to {t}")
        shutil.copytree(in_dir, t, dirs_exist_ok=True)
    if missing:
        print(f"Not copied, as they do not exist: {', '.join(missing)}")
        sys.exit(1)


if __name__ == "__main__":
    main()
