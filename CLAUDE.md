# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

Query Builder: a FastAPI backend plus a Vue 3/Vuetify frontend. With it, users explore knowledge graphs served by QLever SPARQL endpoints and build queries visually or from natural language, using a local llama.cpp model with grammar-constrained output. It calls no hosted LLM API. See README.md for the full setup.

## Commands

Backend (Python 3.13, `uv`, run from `backend/src` because imports are relative to that directory):
```bash
cd backend && CMAKE_ARGS="-DGGML_CUDA=on" uv sync          # -DGGML_METAL=on on macOS
cd backend/src && uv run python -m uvicorn api:app --reload --port 8123
```
Port 8123 is what `frontend/.env.development` (`ONSET_API_BASE_URL`), the VS Code launch config and `npm run generate-client` expect. The README says 8001, which only matches `generate-client-mac`.

Frontend (`frontend/`):
```bash
npm install && npm run dev
npm run build          # vue-tsc type-check + vite build in parallel
npm run type-check
npm run generate-client   # regenerate src/api/client.ts/Api.ts from the running backend's /dbpedia/openapi.json
```

Infrastructure: `cd docker/onset-data && docker compose up -d` starts Postgres (pgvector/PostGIS) and Redis. Each KG is a QLever instance started from its `docker/<kg>-data` folder (`qlever get-data && qlever index && qlever start`). DBpedia runs on port 7012.

Backend tests: `cd backend && uv run pytest` (offline fakes in `tests/fakes.py`; `-m live` for tests against real services; refresh OpenAPI snapshots with `ONSET_UPDATE_SNAPSHOTS=1`).

## Architecture

**Configurations drive everything.** `backend/config.json` (overridable via `ONSET_CONFIG`) defines one entry per KG: SPARQL endpoint, Postgres `conn_str`, LLM model and multimodal settings. Values may contain `${VAR:-fallback}`. `backend/src/eval_config.py` resolves each entry as `defaults <- config <- variant` (nested objects merged field by field). Sub-models: `multimodal_config`, `agent`, `progressive` (progressive discovery timeout/parallelism/sample and count caps, env-overridable as `ONSET_PROGRESSIVE_<FIELD>` through `${VAR:-fallback}` in `config.json`). `CONFIG_FILE.base(key)` / `get_config(key)` returns the base config that the API serves. `ALL_CONFIG_MAP` lists variants, which the evaluation scripts use.

**Per-config service bundle ("ManMan").** `backend/src/api/app.py` mounts a sub-app at `/{config_id}`. Every route under it takes `ManManDep`, which resolves the config from the URL. `api/config.py` lazily builds one `ManMan` per config (an LRU capped by `ONSET_MAX_LOADED_CONFIGS`). A ManMan wires up:
- `OntologyManager` (`ontology.py`): rdflib `Graph` over a `SPARQLStore`. Handles class hierarchy, instances, labels and SPARQL→DataFrame.
- `GuidanceManager` (`explorative/explorative_support.py`): sentence embeddings stored in Postgres/pgvector (SQLAlchemy models in `explorative/exp_model.py`), fuzzy class/link search, topic tree. It lazily loads the llama.cpp model and the embedding models from the Hugging Face Hub.
- `LLMQuery` (`explorative/llm_query.py`): NL → entities/relations/constraints → prototype query graph, with a grammar restricted to ontology classes/relations (via the `llama-cpp-agent` fork). The results are cached in Redis.
- `IterativeAssistant` (`assistant/`, under active development): a turn-based agent. It takes an NL request plus the current editor `QueryGraph` and returns `Operations` (add/remove subjects/links) to apply to the graph. The steps are: candidate retrieval → constrained op generation → correction. It is exposed at `POST /{config_id}/classes/search/assistant` and cached in Redis.
- `InitatorManager` (`initiator.py`): registers components that need one-time DB/embedding initialisation.

Routers live in `api/router/`: `classes` (hierarchy, search, instances, LLM search), `nlp` (embeddings/manifold), `search` (multimodal text/image encoding, dim-reduction). `GET /configs` is the only top-level, unscoped endpoint. `query_session` (`/{config_id}/query-sessions`, `query_session.py`) saves the explore view's sessions (query, serialized visual query, edit history) as JSON under `query_session_dir`; it needs no ManMan. The random session id is the only access to a session: `GET /query-sessions` summarises only the `ids` the client sends (never all sessions), and the frontend keeps its own ids in localStorage (`knownQuerySessions` in `utils/sparql/querySession.ts`). Both editors' edit histories are made in the frontend and saved per session through `session_history.py` (opaque entries keyed by their client `timestamp`, plus server `created_at`/`updated_at`), synced as diffs by `frontend/src/utils/historySync.ts`; the builder keeps its history in `<session>.history.json` next to the session state.

**Frontend.** Routes are `/:configId/{explore,circles,graph,linked-circles}`. A router guard in `src/router/index.ts` sets the active config. A single generated `Api` client (`src/utils/api.ts`) rewrites each request's base URL to `${BACKEND_URL}/${activeConfigId}`. `src/api/client.ts/Api.ts` is generated: regenerate it, don't hand-edit it, after backend schema changes. The visual query editor's model is in `src/utils/sparql/`: node/link representation, `NodeLinkRepository` store, diff/history, and `querymapper.ts`, which turns the graph into SPARQL. Visualisations use d3 (`utils/d3-man`) and three.js (`utils/three-man`).

**Ontology builder** (`backend/src/builder/`, `api/router/builder.py`, frontend `/onto-builder`). Builds an ontology for a text collection instead of querying a KG. The `builders` section of `config.json` (`BuilderConfig`) holds the text set (`files` glob, e.g. Enron maildir, `json`/`jsonl` records from one file or every file matching `glob` in a directory, e.g. GutBrainIE, or an `llms4ol` Text2Onto split directory with `documents.jsonl` + `gold.json`; `title_field`/`text_fields`/`id_field` take dotted paths; paths resolve against the config file's directory, `ONSET_TEXT_SETS` points to `data/text-sets`), optional annotated `examples` (another text set, e.g. the LLMs4OL train split) and the extraction model. `Corpus.load` picks `Corpus`/`JSONLSet`/`LLMs4OLSet` by format; `Corpus.annotation(doc_id)` is the gold annotation (None for unannotated sets). Each session (`BuilderSession`) holds an `Ontology` (classes with typed fields incl. closed-vocabulary `enum` fields, superclasses `parents` exported as `rdfs:subClassOf`, links, and few-shot extraction `examples` that precede every document in the extraction prompt), a SPARQL query and a triple store. The store is native Tentris where its wheel exists (x86_64 Linux) and rdflib's memory store elsewhere. Every schema change restarts a background build: `LlamaExtractor` (LFM2-350M-Extract, output constrained to `extraction_schema`) reads the documents from `extract_instances` threads (default 4), each borrowing one model of a lazily loaded pool, and queries see the partial KG. Its greedy grammar sampling (`builder/lazy_grammar.py`) checks only the argmax token and falls back to the full-vocabulary grammar check when that token is rejected: same output, about 4x faster. `BuilderAgent` reuses the `GraphAgent` loop (state hooks `describe_state`/`state_message`/`call_tool`). Its tools edit the ontology (incl. `set_superclasses`, `add_extraction_example`), search the text (`Corpus.search`, TF-IDF sentence snippets), summarise the KG (`get_kg_stats`), read annotated examples and check extraction against them (`get_annotated_examples`, `check_extraction`, tool group `examples`, only when the builder's `examples` have annotations), and map classes to annotation paths (`map_annotations` -> `Ontology.annotation_map`, `annotation_values`): `BuilderSession.extract_text` then prepends `retrieved_examples` few-shot examples per call (TF-IDF-nearest annotated sentences, outputs from the mapped values) and adds the `vocabulary_classes`' known values found in the text (`Vocabulary`), both leaving out `exclude_doc` when checking, set or read the query, and prepare downloads. Routes live on the main app under `/onto-builder`, which is included before the `/{config_id}` mount.

**Exploration / evaluation.** `exploration/` holds notebooks and the paper's query-generation evaluation (`exploration/querying/querygen.py`, `query-eval.py`, `init-db.py`, plus SLURM scripts). These scripts add `backend/src` to `sys.path` and use `ALL_CONFIG_MAP`. The generated `.tex` tables and figures are copied to the paper. `exploration/ontology/` evaluates the ontology builder agent (and users' saved sessions) against reference ontologies (`references/*.ttl`: GutBrainIE, Enron), GutBrainIE gold and the LLMs4OL 2025 Text2Onto splits (`prepare_llms4ol.py` → `data/text-sets/llms4ol-2025`); run its scripts with `./py.sh` (the backend's CUDA venv), see its README.md and REPORT.md. `exploration/figures/export_figures.py` renders the difference-views paper figures from the JSON specs in `exploration/figures/specs` through the hidden frontend route `/:configId/figure` (`views/FigureView.vue`, driven via `window.__figure`) with Selenium/Firefox (PNG + cropped print PDFs).

**Submodules / vendored.** `llama-cpp-agent` is a git submodule (Dakantz fork), but `uv` installs it from the `add-literal-support` branch on GitHub. `rdflib/` is a local checkout and is not wired into `pyproject.toml`.
