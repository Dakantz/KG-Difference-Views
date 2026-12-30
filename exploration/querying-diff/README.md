# Incremental edits and QALD-9-plus

Two benchmarks of the graph editing agent. They need the services of the query-generation
benchmark (`../querying`): the KG's QLever endpoint, Postgres initialised by
`../querying/init-db.py`, Redis, the embedding model, and the agents configured as
`AGENT_LLM_{MODEL,BASE_URL,API_KEY}_{1,2,3}` in `../querying/.env`.

| Step | Script | Slurm | Output |
|---|---|---|---|
| Edit queries | `diffgen.py --dataset dbpedia` | `slurm_diffgen.sh` | `queries/diff_queries_<KG>.csv` |
| Edit runs | `diff-eval-agent.py --dataset dbpedia --agent 3` | `slurm_eval_diff.sh` | `results/diff_results_*.csv`, `diff_history_*.jsonl` |
| QALD questions | `prepare_qald.py` (done) | | `queries/qald9plus_{test,train}.csv` |
| QALD runs | `qald-eval.py --system agent --agent 3` | `slurm_eval_qald.sh` | `results/qald_results_*.csv`, `qald_history_*.jsonl` |
| Re-scoring | `rescore-diff.py` (after changes to `bench/diff/scoring.py`; no agent, endpoint or database) | | the `diff_results_*.csv` in place |
| Tables, figures | `make_tables.py` | | `tables/`, `figures/` (tikz), `figures/rendered/` (PNG) |

Submit the slurm scripts from `slurm/` (needs a `slurm/logs/` directory). `--n_samples 5` gives a smoke test; it writes to the same
file, and full runs continue from it. Runs resume by `row_id`: delete a results file to start over. A results file
whose rows are not those of the queries (another `response` or graph under the same `row_id`) is refused.
`../copy_to_diff.py` copies tables and figures to the paper. Tests (offline, backend fakes, in `tests/`):
`../../backend/.venv/bin/python -m pytest -q`.

An outage is not scored as a wrong answer: SPARQL requests are retried, and after a failure the service is
probed. If the endpoint or LLM server is down, the run stops (exit status 1) and the remaining rows are left
for the next start; if the endpoint refused requests of a row (rate limit, gateway error), that row is left out
and retried by the next start. A failed agent turn or a predicted query that cannot be generated or executed is
a result, recorded with its error. Rows that raise are reported and left out (retried by the next start).

## What was run

- **Model.** Agent and phraser are the same model, `Qwen3.8-27B-Q4_0.gguf` served by llama.cpp (Responses API),
  instead of the planned Qwen Flash (`agent_model` and `generator_model` in the CSVs). As the phraser is also the
  agent evaluated, read the LLM-phrased requests against the templated ones.
- **DBpedia** runs against the public QLever endpoint `https://qlever.dev/api/dbpedia`. Its rate limits are met by
  one SPARQL throttle shared by all workers (concurrency 2, `Retry-After` or jittered backoff); HTTP 500 is retried
  3 times. Rate-limited QALD rows are not scored and are re-run by the next start, so a few test questions may stay
  unscored: the final count is that of `results/qald_results_test_*.csv`. The schema DB was built locally with the
  same ontology (790 classes, 4812 links), but `dbo:Image` has 0 instances there, unlike in the authors' DB, which
  biases the comparison with their results.
- **UniProt** is ontology-only: `core.owl` (release 2024_06, 2835 triples) served by a local QLever, 288 classes and
  170 links, all instance counts zero.
- Topics and the LLMQuery examples were skipped when initialising both DBs.
- **Edits.** DBpedia: 16 edits per condition (`--n_examples 16`, 928 rows with both phrasings); UniProt: 32 (1856
  rows), see `queries/diff_queries_<KG>.csv`. Mixed edits (k_diff 2-3 only) take adds and removes in a random order
  with at least one of each, so the add/remove split is uneven; seeds whose edit is isomorphic to its start are skipped.
- **Backend errors during the runs**, seen by the agent as failed tool calls (`n_tool_errors`; runs
  continue), fixed in the backend after the runs, so the agent runs did not have the fixes:
  rdflib's `SPARQLStore` returns an HTTP error of the endpoint as a `(code, message, None)` tuple, which
  `restrict_to_instance` (via `get_instances`) hit as `AttributeError: 'tuple' object has no attribute 'vars'`;
  `get_instances` also sent unwrapped class IRIs. And the agent passed IRIs without the closing `>`
  (`<http://dbpedia.org/ontology/capital`), which `wrap_iri` left as they were, so `add_link`/`add_subject`
  sent SPARQL that failed with `ParseException: Expected SelectQuery` (66 calls in the DBpedia edit runs).
  `OntologyManager` now raises `SparqlEndpointError` on endpoint errors, and `wrap_iri` repairs the brackets.

## Code

The entry points (the scripts above, run from this directory) stay at the top level; the
code they share is in packages:

| Module | Purpose |
|---|---|
| `bench/__init__.py` | paths, `.env`, `sys.path` (set up by importing anything from `bench`) |
| `bench/common.py` | agent selection (`AGENT_LLM_*_n`), file names |
| `bench/services.py` | retried SPARQL requests, probes of endpoint and LLM server, `open_manman` |
| `bench/runs.py` | an agent turn as result columns, the resumable parallel loop over rows |
| `bench/graphs.py` | ERL <-> editor `QueryGraph`, graph ids |
| `bench/diff/edits.py` | add/remove/mixed edits of `choose_graph`'s graphs, sampling over seeds |
| `bench/diff/phrasing.py` | template and LLM phrasing of edits |
| `bench/diff/queries.py` | `queries/diff_queries_<KG>.csv`: columns, `row_id`, appending, validation |
| `bench/diff/scoring.py` | `score_edit` (edit F1, exact, kept, no-op floors) |
| `bench/qald/gold.py`, `bench/qald/scoring.py` | QALD gold queries and answers; executing and scoring predicted graphs |
| `report/` | tables (`diff`, `qald`, `latex`) and figures (`figures`) of `make_tables.py` |
| `tests/` | offline tests (`conftest.py`: fakes of `backend/tests`, fixtures) |

Shared with `../querying`: `agent_eval.py` (agent turn, history statistics, agent graph as ERL, also used by
`query-eval-agent.py`) and `eval_common.py` (`score_erl`, `graph_from_erl`, `f1k`, `wait_for_endpoint`).

## Incremental edits

Per seed, one graph is sampled with `choose_graph`. Its first `k_query` (2, 3, 5, 7) nodes are the
base query, which the agent finds in the editor. The edit then

- `add`s the next `k_diff` (1, 2, 3) sampled nodes with their links,
- `remove`s `k_diff` leaves with their links (at least one node is left, so `k_diff < k_query`), or
- does both (`mixed`): `k_diff` (2, 3) steps in a random order (seeded by seed, `k_query`, `k_diff`),
  at least one of each. The adds are the next sampled nodes, the removes leaves of the base query;
  a removed node is neither added by the same edit nor one an added node hangs on, and edits whose
  target is isomorphic to the base (a node replaced by one of the same class at the same place) are
  skipped. Unlike the pure edits, the mixed ones of a seed are not nested.

Every edit is phrased by a template and by an LLM (`generator_model` in the CSV): agent 3 (Qwen Flash)
by default. Add and remove edits are phrased with the few-shot prompt they had before mixed edits existed,
mixed edits with one that also explains and shows a mixed change (`bench/diff/phrasing.py`).
The queries in `queries/` were phrased by another model (see [What was run](#what-was-run)).
32 edits per condition make 21 add/remove conditions x 32 x 2 = 1344 runs per KG and agent (`--n_examples`),
plus 8 mixed conditions x 32 x 2 = 512.

`diffgen.py` extends an existing queries file: its rows stay byte for byte, only missing `row_id`s are
sampled and phrased (`--ops mixed` for just the mixed edits). It exits with status 1 if an edit could not be
phrased; running it again phrases the missing ones. The edits of one op do not depend on the
others sampled, so the add/remove rows of a file made before mixed existed are still those of the code.

Most of the target is already there, so the node/link F1 and GED of the query-generation benchmark
are high without doing anything. Read them against `noop_*`, the score of the unchanged query, and use

- `edit_f1`: F1 of the changes made against the requested ones (a node that is deleted and
  re-created counts as two changes). The requested changes are taken up to equivalent node choices,
  the best match scored: interchangeable start nodes (same class and links, e.g. two equal leaves, so
  removing either one is the edit) and, where the target removes a node and adds one of its class,
  keeping the node and changing its links (the same graph with fewer changes),
- `exact`: the result is isomorphic to the target,
- `preserved`: share of the elements to be kept that were left untouched.

## QALD-9-plus

The English questions over DBpedia of <https://github.com/KGQA/QALD_9_plus> (CC BY 4.0, Perevalov
et al., 2022; commit b9fb038). `standard_sparql` only repairs Virtuoso syntax and undeclared prefixes
of the gold queries. The agent runs with its constraint tools and names the variable that answers the
question (`ANSWER: <id>`); without that line, the first subject not fixed to an instance is taken.

- `*_endpoint`: against the answers of the gold query on our endpoint, whose DBpedia version differs
  from the dataset's; `*_dataset`: against the answers in the dataset (35 of 150 test questions have none).
- `best_f1_*`: the best fitting variable of the graph, an upper bound.
- `class_recall`, `f1_property`, `f1_entity`: terms shared with the gold query.

Limits: superlatives (ORDER BY/LIMIT) and UNION cannot be expressed in the query graph. The constrained
LLM pipeline extracts classes and links but neither instances nor values, so on most questions only its
structure scores are meaningful.
