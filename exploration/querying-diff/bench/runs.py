"""Agent turns as benchmark rows, and the resumable, parallel loop over the rows."""

import json
import traceback
from concurrent.futures import Future, ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Callable, Iterable

import pandas as pd
from tqdm import tqdm

from agent_eval import history_stats, run_turn
from bench.services import EndpointBusy, ServiceDown, Services

# the columns of agent_eval.history_stats the benchmarks keep
HISTORY_COLUMNS = ("n_llm_turns", "n_tool_calls", "tool_call_counts")

# run(row) -> (result row, chat history or None)
RowRun = Callable[[dict], tuple[dict, list[dict] | None]]


def run_agent(session, content: str, services: Services) -> dict:
    """One agent turn and its statistics (the columns of query-eval-agent.py plus ``error``).

    A turn that failed is a result, unless the LLM server is down (ServiceDown).
    """
    outcome = run_turn(session, content)
    if outcome.done_reason is None:
        raise RuntimeError(f"The agent turn ended without a done message ({outcome.error})")
    if outcome.done_reason == "error":
        services.check_llm(f"a failed agent turn ({outcome.error})")
    stats = history_stats(session.agent.history)
    return {
        **{column: stats[column] for column in HISTORY_COLUMNS},
        "n_tool_errors": outcome.n_tool_errors,
        "done_reason": outcome.done_reason,
        "error": outcome.error,
        "duration_s": outcome.duration_s,
        # summed over all LLM calls, so input tokens count the context once per step
        **{f"n_{k}": v for k, v in session.agent.usage.items()},
    }


def load_done(outfile: Path, rows: list[dict], check_columns: Iterable[str]) -> list[dict]:
    """The result rows already in ``outfile``, checked to belong to ``rows``: same row_ids
    and, in ``check_columns``, the same values (results of other queries must not be mixed in)."""
    if not outfile.exists():
        return []
    done = pd.read_csv(outfile)
    if "row_id" not in done:
        raise SystemExit(f"{outfile} has no row_id column, it is not a results file of this benchmark")
    duplicated = done["row_id"][done["row_id"].duplicated()].tolist()
    if duplicated:
        raise SystemExit(f"{outfile} has repeated row_ids: {duplicated[:5]}")
    by_id = {row["row_id"]: row for row in rows}
    unknown = [i for i in done["row_id"] if i not in by_id]
    if unknown:
        raise SystemExit(f"{outfile} has {len(unknown)} rows that are not queries, e.g. {unknown[:5]}")
    for column in check_columns:
        changed = [
            i for i, value in zip(done["row_id"], done[column], strict=True) if str(value) != str(by_id[i][column])
        ]
        if changed:
            raise SystemExit(
                f"{outfile} was made from other queries: {column} differs in {len(changed)} rows,"
                f" e.g. {changed[:5]}. Move it away to start over."
            )
    return done.to_dict("records")


def write_results(outfile: Path, results: list[dict]):
    """Rewrites the whole file (via a temporary one): later rows can bring new columns."""
    tmp = outfile.with_suffix(".tmp")
    pd.DataFrame(results).to_csv(tmp, index=False)
    tmp.replace(outfile)


def append_history(history_file: Path, row_id, history: list[dict]):
    with history_file.open("a") as f:
        f.write(json.dumps({"row_id": row_id, "history": history}, default=str) + "\n")


def run_rows(
    rows: Iterable[dict],
    run: RowRun,
    outfile: Path,
    history_file: Path | None = None,
    workers: int = 1,
    check_columns: Iterable[str] = (),
) -> int:
    """Runs ``run`` on every row not yet in ``outfile`` and appends the results; returns the
    number of rows that failed.

    Rows are identified by ``row_id``, so an aborted job continues where it stopped. A row
    that raises is reported and left out of the file, i.e. it is retried by the next start.
    ServiceDown stops the run (SystemExit) and leaves the remaining rows for the next start.
    """
    rows = list(rows)
    if workers < 1:
        raise SystemExit(f"--workers must be at least 1, got {workers}")
    outfile.parent.mkdir(parents=True, exist_ok=True)
    results = load_done(outfile, rows, check_columns)
    if results:
        done = {r["row_id"] for r in results}
        rows = [r for r in rows if r["row_id"] not in done]
        print(f"{outfile} has {len(done)} rows, {len(rows)} left")
    failed = 0
    with ThreadPoolExecutor(workers) as pool:
        # only this thread writes the files
        futures: dict[Future, object] = {pool.submit(run, row): row["row_id"] for row in rows}
        try:
            for future in tqdm(as_completed(futures), total=len(futures)):
                try:
                    result, history = future.result()
                except ServiceDown:
                    raise
                except EndpointBusy as e:
                    print(f"Row {futures[future]} left for the next start: {e}", flush=True)
                    failed += 1
                    continue
                except Exception:
                    print(f"Row {futures[future]} failed:", flush=True)
                    traceback.print_exc()
                    failed += 1
                    continue
                results.append(result)
                write_results(outfile, results)
                if history_file is not None and history is not None:
                    append_history(history_file, futures[future], history)
        except ServiceDown as e:
            pool.shutdown(cancel_futures=True)
            raise SystemExit(f"Stopped: {e}. {len(results)} rows in {outfile}, start again later.") from e
        except KeyboardInterrupt:
            pool.shutdown(cancel_futures=True)
            raise
    print(f"Done: {len(results)} rows in {outfile}, {failed} failed")
    if failed:
        print(f"WARNING: {failed} rows failed and are not in {outfile}, start again to retry them")
    return failed
