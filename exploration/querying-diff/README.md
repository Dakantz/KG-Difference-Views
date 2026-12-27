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
| Tables, figures | `make_tables.py` | | `tables/`, `figures/` (tikz), `figures/rendered/` (PNG) |

Submit the slurm scripts from `slurm/` (needs a `slurm/logs/` directory). `--n_samples 5` gives a smoke test; it writes to the same
file, and full runs continue from it. Runs resume by `row_id`: delete a results file to start over.
`../copy_to_diff.py` copies tables and figures to the paper. Tests: `../../backend/.venv/bin/python -m pytest`.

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
by default. The DBpedia queries in `queries/` were phrased by Qwen3.8 27B, as Flash was not available;
that model is then also the one evaluated, so check the templated requests separately. 32 edits per condition make 21
add/remove conditions x 32 x 2 = 1344 runs per KG and agent (`--n_examples`), plus 8 mixed conditions x 32 x 2 = 512.

`diffgen.py` extends an existing queries file: its rows stay byte for byte, only missing `row_id`s are
sampled and phrased (`--ops mixed` for just the mixed edits). The edits of one op do not depend on the
others sampled, so the add/remove rows of a file made before mixed existed are still those of the code.

Most of the target is already there, so the node/link F1 and GED of the query-generation benchmark
are high without doing anything. Read them against `noop_*`, the score of the unchanged query, and use

- `edit_f1`: F1 of the changes made against the requested ones (a node that is deleted and
  re-created counts as two changes),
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
