"""Set-up shared by the scripts of the incremental-edit (diff) and QALD-9-plus benchmarks.

Import this module before any other of the benchmarks: it loads the agents' settings (.env) and
puts backend/src and exploration/querying (eval_common, agent_eval) on sys.path.
"""

import csv
import os
import re
import sys
from pathlib import Path

import dotenv

HERE = Path(__file__).resolve().parent
QUERYING = HERE.parent / "querying"
BACKEND_SRC = HERE.parent.parent / "backend" / "src"
QUERIES = HERE / "queries"
RESULTS = HERE / "results"

# the AGENT_LLM_*_n of query-eval-agent.py; variables that are already set win
for env_file in (HERE / ".env", QUERYING / ".env"):
    dotenv.load_dotenv(env_file)
sys.path[:0] = [str(HERE), str(QUERYING), str(BACKEND_SRC)]

# the ERLs and agent histories in the CSVs are longer than csv's default field limit
csv.field_size_limit(sys.maxsize)

from eval_config import AgentConfig  # noqa: E402 (needs the path above)

# AgentConfig field -> environment variable, suffixed by _<n> for the n-th agent
AGENT_VARS = {
    "model": "AGENT_LLM_MODEL",
    "base_url": "AGENT_LLM_BASE_URL",
    "api_key": "AGENT_LLM_API_KEY",
}


def agent_config(base: AgentConfig, n: int | None) -> AgentConfig:
    """``base`` with the settings of the n-th configured agent (AGENT_LLM_*_n), as in
    querying/slurm/slurm_eval_agentic.sh; None keeps the unsuffixed AGENT_LLM_*.

    As in that script, an unsuffixed setting does not leak into agent n: without
    AGENT_LLM_MODEL_n the model is the one the server reports.
    """
    if n is None:
        return base
    if n < 1:
        raise SystemExit(f"Agents are numbered from 1, got {n}")
    values = {field: os.environ.get(f"{var}_{n}") for field, var in AGENT_VARS.items()}
    if not values["model"] and not values["base_url"]:
        raise SystemExit(
            f"Agent {n} is not configured: set AGENT_LLM_MODEL_{n} / AGENT_LLM_BASE_URL_{n}"
            f" in {QUERYING / '.env'} or the environment."
        )
    update = {field: value for field, value in values.items() if value}
    update["model"] = values["model"] or None
    return base.model_copy(update=update)


def file_slug(name: str) -> str:
    """File-name-safe form of a configuration or model name, e.g. "/gguf/Q 1.gguf" -> "gguf_Q_1.gguf"."""
    return re.sub(r"[^\w.-]+", "_", name).strip("_")
