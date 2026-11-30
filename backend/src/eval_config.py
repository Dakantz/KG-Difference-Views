"""Configuration loading for the Query Builder.

All configurations live in a single JSON file (``backend/config.json`` by
default, overridable through the ``ONSET_CONFIG`` environment variable)::

    {
      "default": "dbpedia",
      "defaults": { ...fields shared by every configuration... },
      "configs": {
        "dbpedia": {
          "name": "DBpedia",
          ...fields overriding the defaults...,
          "variants": [ { "name": "DBpedia Mistral", "model_id": "..." } ]
        }
      }
    }

Every configuration resolves to a list of ``EvalConfig`` objects: one per
variant (defaults <- config <- variant, nested objects such as ``agent`` or
``progressive`` merged field by field) followed by the base configuration
itself, so ``ALL_CONFIG_MAP[key][-1]`` is always the base configuration that
the API serves. String values may reference environment variables as
``${VAR}`` or ``${VAR:-fallback}``; fallbacks may reference variables in turn
(``${A:-${B:-x}:5434}``: A, else B with the port, else x with the port).
"""

import json
import os
import re
from enum import Enum
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any, Literal

from dotenv import load_dotenv
from pydantic import BaseModel, Field, field_validator


class SelectionDistribution(str, Enum):
    INSTANCES = "instances"
    UNIFORM = "uniform"


class MultimodalConfig(BaseModel):
    encoding_model: str = "clip-ViT-B-32"
    image_vector_properties: list[str] = ["dbo:thumbnail_embedding"]
    image_properties: list[str] = ["dbo:thumbnail"]
    image_types: list[str] = ["dbo:Image"]


class AgentConfig(BaseModel):
    """LLM backing the agent chat (agent/).

    The agent needs native tool calling, so it talks to an OpenAI-compatible
    server (e.g. a local ``llama-server --jinja``) instead of the in-process
    llama.cpp model used for grammar-constrained generation.
    """

    base_url: str = "http://localhost:8998/v1"
    api_key: str = "none"
    # served model id, the first model listed by the server if empty
    model: str | None = None
    # stream text/reasoning deltas to the client (Responses API events)
    stream: bool = True
    # LLM calls per user message before the turn is aborted
    max_steps: int = 12
    # results returned by the search tools
    retrieve_k: int = 5
    # expose the constraint tools (subqueries on property values / instances)
    constraint_tools: bool = True
    temperature: float | None = None

    @field_validator("model", mode="before")
    @classmethod
    def _empty_is_none(cls, value: Any) -> Any:
        return value or None


class ProgressiveConfig(BaseModel):
    """Progressive discovery (assistant/progressive/, POST /{config_id}/progressive/sample).

    By default every candidate modification is enumerated and counted: the sample sizes
    below are optional limits, None (the default; an empty string, e.g. an unset
    ``${VAR:-}``) for all candidates. A size (here or in a request, which overrides it)
    samples that many with the request's seed instead. No cap applies to a requested
    size, which never exceeds the candidates anyway; max_total_queries bounds the tree
    levels below the first.
    """

    # seconds per count query
    timeout: float = 10.0
    # concurrent queries per request
    parallelism: int = Field(4, ge=1)
    # links (or starting points) sampled of requests that do not send a size, None for all
    default_sample_size: int | None = Field(None, ge=1)
    # cap of the counts of requests that do not send one
    count_limit: int = Field(1_000_000, ge=1)
    # send the timeout to the endpoint as well (QLever's `timeout` parameter),
    # so it stops queries the sampler gave up on
    server_timeout: bool = True

    # constraint modifications (subqueries), defaults of requests that do not send them
    sample_constraints: bool = False
    # constrained properties (subject, property) with values in the query's results to
    # sample, each yields several modifications; None to try every one
    constraint_sample_size: int | None = Field(None, ge=0)
    # percentiles (0-100) of numeric/date values that become thresholds
    numeric_percentiles: list[Annotated[float, Field(ge=0, le=100)]] = Field(
        default_factory=lambda: [10, 25, 50, 75, 90]
    )
    # values sampled per categorical property (weighted by frequency) among its
    # max_categorical_values most frequent, None for all of them
    categorical_samples: int | None = Field(None, ge=1)
    max_categorical_values: int = Field(50, ge=1)
    # a property is categorical if a value occurs for at least this many counted results
    min_category_count: int = Field(2, ge=1)
    # distinct numeric/date values fetched at once (one GROUP BY), else percentiles by ORDER BY/OFFSET
    max_numeric_values: int = Field(10_000, ge=1)

    # tree expansion (request depth > 1): levels below the first expand `branching`
    # modifications of the previous level each, enumerating the links (and constrained
    # properties) of each expanded graph, or sampling child_sample_size links (and
    # child_constraint_sample_size constrained properties; 0 for none) if set
    max_depth: int = Field(3, ge=1)
    default_branching: int = Field(4, ge=1)
    max_branching: int = Field(16, ge=1)
    child_sample_size: int | None = Field(None, ge=1)
    child_constraint_sample_size: int | None = Field(None, ge=0)
    # endpoint queries (counts and value distributions) of a whole request; the first
    # level is always counted in full, deeper levels stop when the budget is spent
    max_total_queries: int = Field(400, ge=1)

    @field_validator(
        "default_sample_size", "constraint_sample_size", "categorical_samples",
        "child_sample_size", "child_constraint_sample_size", mode="before",
    )
    @classmethod
    def _empty_is_all(cls, value: Any) -> Any:
        # an empty (interpolated) size means all candidates
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("numeric_percentiles", mode="before")
    @classmethod
    def _split_percentiles(cls, value: Any) -> Any:
        # comma-separated in an environment variable
        if isinstance(value, str):
            return [v.strip() for v in value.split(",") if v.strip()]
        return value


class EvalConfig(BaseModel):
    model_id: str = Field(
        "NousResearch/Hermes-3-Llama-3.1-8B-GGUF"
    )  # NousResearch/Hermes-3-Llama-3.1-8B-GGUF or NousResearch/Hermes-3-Llama-3.2-3B-GGUF
    conn_str: str = "postgresql+psycopg://postgres:postgres@localhost:5434/onset"
    sparql_endpoint: str = Field("http://localhost:7012")
    name: str = "DBpedia"
    description: str = ""
    selection_distribution: SelectionDistribution = SelectionDistribution.INSTANCES
    model_quant: str = "*.Q8_0.gguf"
    device: str = "cuda"  # "cuda", "cpu", "mps", etc.
    redis_cache_url: str = "redis://localhost:6379/1"
    ontology_extension: str = ""
    multimodal_config: MultimodalConfig | None = None
    agent: AgentConfig = Field(default_factory=AgentConfig)
    progressive: ProgressiveConfig = Field(default_factory=ProgressiveConfig)
    save_named_individuals: bool = True
    additional_namespaces: dict[str, str] = Field(default_factory=dict)

    @field_validator("ontology_extension", mode="before")
    @classmethod
    def _join_lines(cls, value: Any) -> Any:
        # Allow multi-line turtle snippets to be written as a list of lines in JSON
        if isinstance(value, list):
            return "\n".join(value)
        return value


class TextSetConfig(BaseModel):
    """Where the documents of an ontology builder come from (builder/corpus.py).

    ``files``: every file matching ``glob`` below ``path`` is one document (e-mails are
    parsed: subject as title, plain text body). ``json``: ``path`` is a JSON object
    (or list) of records, or a directory whose files matching ``glob`` are each such
    a JSON file; ``jsonl``: the same with one JSON record per line; ``llms4ol``: an LLMs4OL
    Text2Onto split, ``path`` its directory (``documents.jsonl`` and the gold annotation of
    each document, ``gold.json`` or ``gold``) or documents file, ids from ``id_field`` "id".
    ``title_field``, ``text_fields`` and ``id_field`` select the text and id, dotted paths
    (``metadata.title``) reach into nested records.
    Relative paths are resolved against the config file's directory.
    """

    format: Literal["files", "json", "jsonl", "llms4ol"] = "files"
    path: str
    # files below a directory ``path``; None: "**/*" (files), "**/*.json" (json), "**/*.jsonl" (jsonl)
    glob: str | None = None
    title_field: str = "title"
    text_fields: list[str] = Field(default_factory=lambda: ["text"])
    # record field holding the document id (used as is, also across files); None or a record
    # without it: its key (json object), index (json list) or line number (jsonl), prefixed
    # with its file below a directory ``path``
    id_field: str | None = None
    # llms4ol: the gold annotation file ``{doc_id: annotation}``, None for the split's gold.json
    gold: str | None = None
    # documents loaded (in sorted path/key order), None (the default; an empty string,
    # e.g. an unset ``${VAR:-}``) for all
    max_documents: int | None = Field(None, ge=1)
    # characters of a document given to the extraction model
    max_chars: int = Field(4000, ge=100)

    @field_validator("max_documents", mode="before")
    @classmethod
    def _empty_is_all(cls, value: Any) -> Any:
        return None if value == "" else value


DisambiguationMode = Literal["off", "normalized", "levenshtein", "llm_judge"]


class DisambiguationSettings(BaseModel):
    """How a builder session merges extracted instances of a class that name the same entity
    (builder/disambiguate.py). The modes form a chain, each adds a step to the previous ones:

    - ``off``: an instance per IRI slug (so case and punctuation variants still meet),
    - ``normalized``: names equal after case folding and whitespace/punctuation normalization,
    - ``levenshtein``: also names within ``max_distance`` edits (and ``max_ratio`` of the longer name),
    - ``llm_judge``: also the ``judge_candidates`` closest names (char n-gram TF-IDF, cosine at
      least ``judge_min_similarity``) that the judge model says are the same entity (its
      P(yes) of a yes/no answer at least ``judge_threshold``).
    """

    mode: DisambiguationMode = "normalized"
    max_distance: int = Field(2, ge=0, le=20)
    # edits relative to the longer normalized name, so short names ("Bob"/"Rob") stay apart
    max_ratio: float = Field(0.2, ge=0.0, le=1.0)
    judge_min_similarity: float = Field(0.4, ge=0.0, le=1.0)
    judge_candidates: int = Field(1, ge=1, le=5)
    # LFM2.5-350M gave same-entity pairs P(yes) ~0.8, different ones ~0.4-0.55
    judge_threshold: float = Field(0.65, ge=0.0, le=1.0)


class BuilderConfig(BaseModel):
    """One ontology builder (``builders`` in config.json, served under /onto-builder)."""

    name: str
    description: str = ""
    text_set: TextSetConfig
    # grammar-constrained extraction model (llama.cpp GGUF from the Hugging Face Hub)
    extract_model_id: str = "LiquidAI/LFM2-350M-Extract-GGUF"
    extract_model_quant: str = "*Q8_0.gguf"
    extract_n_ctx: int = 8192
    # model instances in the extraction pool, i.e. documents extracted at once (~1 GB VRAM each)
    extract_instances: int = Field(4, ge=1)
    # default IRI prefix of new ontologies
    prefix: str = "http://example.org/onto/"
    # snippets returned by a text search
    search_k: int = 8
    # where saved sessions (TTL) are kept
    save_dir: str = "builder-saves"
    agent: AgentConfig = Field(default_factory=AgentConfig)
    # keep only extracted names that occur in their document (drops names a small extraction
    # model copies from the prompt's descriptions or few-shot examples)
    grounded_names: bool = True
    # triple store of the sessions' KGs: Tentris where available ("auto"), or always Tentris /
    # rdflib's memory store ("memory": slower on large KGs, but a malformed agent query cannot
    # crash the process, as Tentris' native query can)
    store: Literal["auto", "tentris", "memory"] = "auto"
    # extract documents longer than this in pieces of whole sentences of at most this many
    # characters (a small extraction model stops early on long texts), None: whole documents
    extract_chunk_chars: int | None = Field(None, ge=100)
    # disambiguation settings of new sessions (each session keeps and saves its own)
    disambiguation: DisambiguationSettings = Field(default_factory=DisambiguationSettings)
    # yes/no "same entity?" judge of the llm_judge disambiguation, loaded on its first use
    judge_model_id: str = "LiquidAI/LFM2.5-350M-GGUF"
    judge_model_quant: str = "*Q8_0.gguf"
    judge_n_ctx: int = 2048
    # judge models in the pool shared by the extraction threads (1: one model behind a lock)
    judge_instances: int = Field(1, ge=1)
    # annotated example documents (e.g. an llms4ol train split) for the agent's get_annotated_examples
    examples: TextSetConfig | None = None


CONFIG_PATH_ENV = "ONSET_CONFIG"
DEFAULT_CONFIG_PATH = Path(__file__).resolve().parent.parent / "config.json"

# innermost references first: a fallback holds no ${...} of its own (they are resolved before)
_ENV_PATTERN = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?::-([^${}]*))?\}")


def _interpolate_env(value: Any) -> Any:
    if isinstance(value, str):

        def replace(match: re.Match) -> str:
            name, fallback = match.group(1), match.group(2)
            resolved = os.getenv(name, fallback)
            if resolved is None:
                raise KeyError(
                    f"Environment variable '{name}' referenced in config is not set"
                )
            return resolved

        # until no reference is left, so nested fallbacks resolve from the inside out
        while True:
            resolved_value = _ENV_PATTERN.sub(replace, value)
            if resolved_value == value:
                return resolved_value
            value = resolved_value
    if isinstance(value, list):
        return [_interpolate_env(v) for v in value]
    if isinstance(value, dict):
        return {k: _interpolate_env(v) for k, v in value.items()}
    return value


def _merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """``base`` updated by ``override``, nested objects (e.g. ``agent``) field by field."""
    merged = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            value = _merge(merged[key], value)
        merged[key] = value
    return merged


class OnsetConfigFile(BaseModel):
    default: str
    defaults: dict[str, Any] = {}
    configs: dict[str, dict[str, Any]]
    # ontology builders (builder/), they share the ``agent`` of the defaults
    builders: dict[str, dict[str, Any]] = {}
    # where the query sessions of the explore view are saved (query_session.py), relative to base_dir
    query_session_dir: str = "query-sessions"
    # directory of the config file, relative builder paths resolve against it
    base_dir: str = "."

    @field_validator("configs")
    @classmethod
    def _non_empty(cls, value: dict) -> dict:
        if not value:
            raise ValueError("At least one configuration has to be defined")
        return value

    def model_post_init(self, __context: Any) -> None:
        if self.default not in self.configs:
            raise ValueError(
                f"Default configuration '{self.default}' is not one of {list(self.configs)}"
            )

    def keys(self) -> list[str]:
        return list(self.configs.keys())

    def resolve(self, key: str) -> list[EvalConfig]:
        """All configurations for ``key``: its variants followed by the base config."""
        raw = self.configs[key]
        base = _merge(self.defaults, {k: v for k, v in raw.items() if k != "variants"})
        variants = [EvalConfig(**_merge(base, v)) for v in raw.get("variants", [])]
        return variants + [EvalConfig(**base)]

    def base(self, key: str) -> EvalConfig:
        return self.resolve(key)[-1]

    def query_session_path(self) -> Path:
        return Path(self.base_dir) / self.query_session_dir

    def builder(self, key: str) -> BuilderConfig:
        """The ontology builder ``key`` (KeyError if unknown), paths made absolute."""
        raw = _merge({"agent": self.defaults.get("agent", {})}, self.builders[key])
        config = BuilderConfig(**raw)
        for text_set in filter(None, [config.text_set, config.examples]):
            text_set.path = str(Path(self.base_dir) / text_set.path)
            if text_set.gold:
                text_set.gold = str(Path(self.base_dir) / text_set.gold)
        config.save_dir = str(Path(self.base_dir) / config.save_dir)
        return config


@lru_cache
def load_config_file(path: str | os.PathLike | None = None) -> OnsetConfigFile:
    path = Path(path or os.getenv(CONFIG_PATH_ENV) or DEFAULT_CONFIG_PATH)
    # secrets such as AGENT_LLM_API_KEY live in an (untracked) .env next to the config,
    # variables set in the environment win
    load_dotenv(path.resolve().parent / ".env", override=False)
    with open(path) as f:
        raw = json.load(f)
    print(f"Loading config file {path}:")
    cfg = OnsetConfigFile(**_interpolate_env(raw), base_dir=str(path.resolve().parent))
    dump = json.dumps(cfg.model_dump(), indent=2)
    print("Interpolated config:", re.sub(r'("api_key": )"[^"]*"', r'\1"***"', dump))
    return cfg


def get_configs(key: str) -> list[EvalConfig]:
    return CONFIG_FILE.resolve(key)


def get_config(key: str | None = None, idx: int = -1) -> EvalConfig:
    return CONFIG_FILE.resolve(key or CONFIG_FILE.default)[idx]


CONFIG_FILE = load_config_file()
ALL_CONFIG_MAP: dict[str, list[EvalConfig]] = {
    key: CONFIG_FILE.resolve(key) for key in CONFIG_FILE.keys()
}
