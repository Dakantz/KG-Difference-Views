"""Library of the incremental-edit (diff) and QALD-9-plus benchmarks.

Importing the package (any of its modules) loads the agents' settings (.env) and
puts backend/src and exploration/querying (eval_common, agent_eval) on sys.path.
"""

import csv
import sys
from pathlib import Path

import dotenv

HERE = Path(__file__).resolve().parents[1]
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
