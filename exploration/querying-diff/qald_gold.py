"""QALD-9-plus gold data: the gold queries as SPARQL 1.1, their structure and their answers."""

import re
from dataclasses import dataclass
from pathlib import Path

import pandas as pd
from rdflib import URIRef
from rdflib.namespace import RDF
from rdflib.paths import Path as PropertyPath
from rdflib.plugins.sparql import prepareQuery

from bench_common import QUERIES

SPLITS = ("test", "train")

PREFIXES = {
    "rdf": "http://www.w3.org/1999/02/22-rdf-syntax-ns#",
    "rdfs": "http://www.w3.org/2000/01/rdf-schema#",
    "xsd": "http://www.w3.org/2001/XMLSchema#",
    "foaf": "http://xmlns.com/foaf/0.1/",
    "dct": "http://purl.org/dc/terms/",
    "dbo": "http://dbpedia.org/ontology/",
    "dbp": "http://dbpedia.org/property/",
    "dbr": "http://dbpedia.org/resource/",
    "res": "http://dbpedia.org/resource/",
    "dbc": "http://dbpedia.org/resource/Category:",
    "yago": "http://dbpedia.org/class/yago/",
}
RESOURCE = PREFIXES["dbr"]
RDFS_LABEL = PREFIXES["rdfs"] + "label"

# the columns of queries/qald9plus_<split>.csv
QUESTION_COLUMNS = [
    "row_id", "response", "sparql", "answers",
    "classes", "properties", "entities", "n_triples", "qtype", "union",
]


def questions_path(split: str) -> Path:
    if split not in SPLITS:
        raise ValueError(f"Unknown split {split!r}, expected one of {SPLITS}")
    return QUERIES / f"qald9plus_{split}.csv"


def load_questions(split: str) -> pd.DataFrame:
    """The questions of a split (prepare_qald.py), with the columns checked."""
    path = questions_path(split)
    questions = pd.read_csv(path)
    if list(questions.columns) != QUESTION_COLUMNS:
        raise SystemExit(f"{path} has the columns {list(questions.columns)}, expected {QUESTION_COLUMNS}")
    if not questions["row_id"].is_unique:
        raise SystemExit(f"{path} has repeated row_ids")
    return questions


# --- SPARQL 1.1 ---

# SELECT [DISTINCT] COUNT([DISTINCT] ?x [AS ?y]) [AS ?y], Virtuoso's projection of a count
VIRTUOSO_COUNT = re.compile(
    r"(?i)^(.*?\bselect\s+(?:distinct\s+)?)count\s*\(\s*(distinct\s+)?(\?\w+)(?:\s+as\s+\?\w+)?\s*\)(?:\s+as\s+\?\w+)?",
    flags=re.S,
)
# SELECT [DISTINCT] xsd:date(?x) without AS
VIRTUOSO_CAST = re.compile(r"(?i)^(.*?\bselect\s+(?:distinct\s+)?)(xsd:\w+\(\s*\?\w+\s*\))(?!\s*as)", flags=re.S)
DECLARED_PREFIX = re.compile(r"(?i)prefix\s+([\w-]*):\s*<([^>]*)>")


def _count_projection(match: re.Match) -> str:
    return f"{match[1]}(COUNT({match[2] or ''}{match[3]}) AS ?count)"


def _cast_projection(match: re.Match) -> str:
    return f"{match[1]}({match[2]} AS ?value)"


def declare_prefixes(query: str) -> str:
    """Declares the PREFIXES the query uses without declaring them. Where the namespace is
    declared under another prefix, that one is used, as rdflib keeps one prefix per namespace."""
    declared = {namespace: prefix for prefix, namespace in DECLARED_PREFIX.findall(query)}
    for prefix, namespace in PREFIXES.items():
        if prefix in declared.values() or not re.search(rf"\b{prefix}:", query):
            continue
        if namespace in declared:
            query = re.sub(rf"\b{prefix}:", f"{declared[namespace]}:", query)
        else:
            query = f"PREFIX {prefix}: <{namespace}> {query}"
            declared[namespace] = prefix
    return query


def standard_sparql(query: str) -> str:
    """The gold query as SPARQL 1.1: some use Virtuoso's projection syntax or undeclared prefixes."""
    query = VIRTUOSO_COUNT.sub(_count_projection, query, count=1)
    query = VIRTUOSO_CAST.sub(_cast_projection, query, count=1)
    return declare_prefixes(query)


# --- structure ---


@dataclass
class GoldStructure:
    classes: list[str]
    properties: list[str]
    entities: list[str]
    n_triples: int
    qtype: str
    union: bool


def collect(node, triples: list, names: set):
    """The triple patterns and the algebra operator names below an algebra node."""
    names.add(getattr(node, "name", None))
    if isinstance(node, dict):
        # not .get(): CompValue returns the key itself if it is missing
        if "triples" in node:
            triples.extend(node["triples"])
        for key, value in node.items():
            if key not in ("triples", "_vars"):
                collect(value, triples, names)
    elif isinstance(node, (list, tuple, set)):
        for value in node:
            collect(value, triples, names)


def path_iris(path) -> list[str]:
    """The IRIs of a predicate, also of the parts of a property path."""
    if isinstance(path, URIRef):
        return [str(path)]
    if isinstance(path, PropertyPath):
        parts = getattr(path, "args", None) or [getattr(path, "arg", None) or getattr(path, "path", None)]
        return [iri for part in parts for iri in path_iris(part)]
    return []


def question_type(query: str, algebra_name: str, names: set, n_triples: int) -> str:
    if algebra_name == "AskQuery":
        return "boolean"
    if re.search(r"(?i)^[^{]*\bcount\s*\(", query):
        return "count"
    if "OrderBy" in names:
        return "superlative"
    if names & {"Filter", "Having"} or re.search(r"(?i)\b(filter|having)\b", query):
        return "filter"
    return "single" if n_triples == 1 else "multi"


def gold_structure(query: str) -> GoldStructure:
    """Classes, properties and entities a gold query uses, and its question type."""
    algebra = prepareQuery(query).algebra
    triples, names = [], set()
    collect(algebra, triples, names)
    classes, properties, entities = set(), set(), set()
    for s, p, o in triples:
        if p == RDF.type:
            if isinstance(o, URIRef):
                classes.add(str(o))
            nodes = [s]
        else:
            properties |= set(path_iris(p))
            nodes = [s, o]
        entities |= {str(n) for n in nodes if isinstance(n, URIRef)}
    return GoldStructure(
        sorted(classes),
        sorted(properties),
        sorted(entities),
        len(triples),
        question_type(query, algebra.name, names, len(triples)),
        "Union" in names,
    )


# --- answers ---

NUMBER = re.compile(r"[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?")
# xsd:dateTime at midnight
MIDNIGHT = re.compile(r"^(\d{4}-\d{2}-\d{2})(T00:00:00(\.0+)?)?(Z|[+-]00:00)?$")


def norm_value(value) -> str:
    """Comparable form of an answer: IRIs as they are, numbers by value, a date at midnight
    as the date."""
    if isinstance(value, dict):
        value = value["value"]
    text = str(value).strip()
    if text.startswith(("http://", "https://")):
        return text
    if NUMBER.fullmatch(text):
        return f"{float(text):.10g}"
    return MIDNIGHT.sub(r"\1", text)


def bindings(result: dict) -> list[dict]:
    """The rows of a SPARQL JSON SELECT result; raises if it is none."""
    if not isinstance(result.get("results"), dict) or not isinstance(result["results"].get("bindings"), list):
        raise ValueError(f"Not a SPARQL JSON result: {str(result)[:200]}")
    return result["results"]["bindings"]


def answer_set(result: dict) -> list[str]:
    """Sorted distinct answers of a SPARQL JSON result; booleans as ["true"]/["false"].
    The answer is the first variable, others are helpers (e.g. a count to sort by)."""
    if "boolean" in result:
        return [str(bool(result["boolean"])).lower()]
    rows = bindings(result)
    variables = (result.get("head") or {}).get("vars") or []
    if not variables:
        if rows:
            raise ValueError(f"A SPARQL JSON result with rows but no variables: {str(result)[:200]}")
        return []
    var = variables[0]
    return sorted({norm_value(row[var]) for row in rows if var in row})
