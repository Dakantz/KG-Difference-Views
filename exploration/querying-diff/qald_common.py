"""QALD-9-plus: gold queries (structure and answers) and the scoring of predicted graphs."""

import json
import re
import urllib.parse
import urllib.request
from collections import Counter
from dataclasses import dataclass

from bench_common import QUERIES, retried  # first, sets up the path

from rdflib import URIRef, Variable
from rdflib.namespace import RDF
from rdflib.paths import Path as PropertyPath
from rdflib.plugins.sparql import prepareQuery

from assistant.assistant_model import (
    AssistantSubQueryType,
    QueryGraph,
    SubjectSubQuery,
)
from assistant.sparql_gen import SparqlOptions, is_aggregated
from diff_ops import f1_counts

QALD_CSV = QUERIES / "qald9plus_{split}.csv"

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


def standard_sparql(query: str) -> str:
    """The gold query as SPARQL 1.1: some use Virtuoso's projection syntax or undeclared prefixes."""
    query = re.sub(r"(?i)^(.*?\bselect\s+(?:distinct\s+)?)count\s*\(\s*(distinct\s+)?(\?\w+)(?:\s+as\s+\?\w+)?\s*\)(?:\s+as\s+\?\w+)?",
                   lambda m: f"{m[1]}(COUNT({m[2] or ''}{m[3]}) AS ?count)", query, count=1, flags=re.S)
    query = re.sub(r"(?i)^(.*?\bselect\s+(?:distinct\s+)?)(xsd:\w+\(\s*\?\w+\s*\))(?!\s*as)",
                   lambda m: f"{m[1]}({m[2]} AS ?value)", query, count=1, flags=re.S)
    declared = {ns: p for p, ns in re.findall(r"(?i)prefix\s+([\w-]*):\s*<([^>]*)>", query)}
    for prefix, namespace in PREFIXES.items():
        if prefix in declared.values() or not re.search(rf"\b{prefix}:", query):
            continue
        if namespace in declared:
            # rdflib keeps only one prefix per namespace, so use the one there is
            query = re.sub(rf"\b{prefix}:", f"{declared[namespace]}:", query)
        else:
            query = f"PREFIX {prefix}: <{namespace}> {query}"
            declared[namespace] = prefix
    return query


# --- structure ---


@dataclass
class GoldStructure:
    classes: list[str]
    properties: list[str]
    entities: list[str]
    n_triples: int
    qtype: str
    union: bool


def _collect(node, triples: list, names: set):
    names.add(getattr(node, "name", None))
    if isinstance(node, dict):
        # not .get(): CompValue returns the key itself if it is missing
        triples.extend(node["triples"] if "triples" in node else [])
        for key, value in node.items():
            if key not in ("triples", "_vars"):
                _collect(value, triples, names)
    elif isinstance(node, (list, tuple, set)):
        for value in node:
            _collect(value, triples, names)


def _path_iris(path) -> list[str]:
    if isinstance(path, URIRef):
        return [str(path)]
    if isinstance(path, PropertyPath):
        parts = getattr(path, "args", None) or [getattr(path, "arg", None) or getattr(path, "path", None)]
        return [iri for part in parts for iri in _path_iris(part)]
    return []


def gold_structure(query: str) -> GoldStructure:
    """Classes, properties and entities a gold query uses, and its question type."""
    algebra = prepareQuery(query).algebra
    triples, names = [], set()
    _collect(algebra, triples, names)
    classes, properties, entities = set(), set(), set()
    for s, p, o in triples:
        if p == RDF.type:
            classes |= {str(o)} if isinstance(o, URIRef) else set()
            nodes = [s]
        else:
            properties |= set(_path_iris(p))
            nodes = [s, o]
        entities |= {str(n) for n in nodes if isinstance(n, URIRef)}
    if algebra.name == "AskQuery":
        qtype = "boolean"
    elif re.search(r"(?i)^[^{]*\bcount\s*\(", query):
        qtype = "count"
    elif "OrderBy" in names:
        qtype = "superlative"
    elif names & {"Filter", "Having"} or re.search(r"(?i)\b(filter|having)\b", query):
        qtype = "filter"
    else:
        qtype = "single" if len(triples) == 1 else "multi"
    return GoldStructure(
        sorted(classes), sorted(properties), sorted(entities), len(triples), qtype, "Union" in names
    )


# --- answers ---


def norm_value(value) -> str:
    """Comparable form of an answer: IRIs as they are, numbers and dates by value."""
    if isinstance(value, dict):
        value = value["value"]
    text = str(value).strip()
    if text.startswith(("http://", "https://")):
        return text
    if re.fullmatch(r"[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?", text):
        return f"{float(text):.10g}"
    # xsd:dateTime at midnight is the date
    return re.sub(r"^(\d{4}-\d{2}-\d{2})(T00:00:00(\.0+)?)?(Z|[+-]00:00)?$", r"\1", text)


def answer_set(result: dict) -> list[str]:
    """Sorted distinct answers of a SPARQL JSON result; booleans as ["true"]/["false"]."""
    if "boolean" in result:
        return [str(bool(result["boolean"])).lower()]
    bindings = (result.get("results") or {}).get("bindings") or []
    variables = (result.get("head") or {}).get("vars") or []
    # the answer is the first variable, others are helpers (e.g. a count to sort by)
    var = variables[0] if variables else None
    return sorted({norm_value(b[var]) for b in bindings if var in b})


def sparql_json(endpoint: str, query: str, timeout: float) -> dict:
    request = urllib.request.Request(
        endpoint,
        data=urllib.parse.urlencode({"query": query}).encode(),
        headers={"Accept": "application/sparql-results+json", "Content-Type": "application/x-www-form-urlencoded"},
    )
    # a timeout is the query's own cost here, but it may as well be the endpoint's load
    with retried(urllib.request.urlopen, tries=3)(request, timeout=timeout) as response:
        return json.load(response)


def score_answers(gold: list[str], predicted: list[str] | None) -> dict:
    """P/R/F1 of a question. ``*_qald`` follows the QALD convention: no answer to an answerable
    question has precision 1 (its macro F1 is built from the macro precision and recall)."""
    gold_set, found = set(gold), set(predicted or [])
    if not gold_set or not found:
        f1 = p = r = float(gold_set == found)
        p_qald = 1.0 if not found else 0.0
    else:
        tp = len(gold_set & found)
        p_qald = p = tp / len(found)
        r = tp / len(gold_set)
        f1 = 2 * p * r / (p + r) if tp else 0.0
    return {"f1": f1, "precision": p, "recall": r, "precision_qald": p_qald}


# --- predicted graphs ---

MAX_ROWS = 100_000


def graph_answers(
    graph: QueryGraph, options: SparqlOptions, endpoint: str, timeout: float, boolean: bool
) -> tuple[dict[str, list[str]], list[str]]:
    """Distinct values per output of the graph (by subject/subquery id) and the errors.

    For yes/no questions the only output is "" with whether the graph has a match.
    """
    if not graph.subjects:
        return {}, []
    errors: list[str] = []

    def bindings(**changes) -> tuple[dict, list]:
        generated = graph.sparql(options.model_copy(update=changes))
        try:
            return sparql_json(endpoint, generated.query, timeout), generated.outputs
        except Exception as e:
            errors.append(f"{type(e).__name__}: {e}")
            return {}, []

    if boolean:
        # an aggregate query always has a row, matches are counted instead
        result, _ = bindings(mode="count", limit=1)
        rows = (result.get("results") or {}).get("bindings") or []
        if not rows:
            return {}, errors
        return {"": [str(float(next(iter(rows[0].values()))["value"]) > 0).lower()]}, errors

    ids = [s.id for s in graph.subjects] + [
        sq.id
        for s in graph.subjects
        for sq in s.subqueries
        if sq.type in (AssistantSubQueryType.QUERY_PROP, AssistantSubQueryType.IMAGE_PROP)
    ]
    aggregated = any(is_aggregated(x) for s in graph.subjects for x in (s, *s.subqueries))
    answers: dict[str, list[str]] = {}
    # one projected query per output: the full join of several outputs can be huge
    for projection in [None] if aggregated else [[i] for i in ids]:
        result, outputs = bindings(projection=projection, limit=MAX_ROWS)
        rows = (result.get("results") or {}).get("bindings") or []
        for output in outputs:
            key = output.subject_id if output.kind == "subject" else output.element_id
            # the outputs also list what is not projected
            if output.kind in ("subject", "property", "image") and (projection is None or key in projection):
                answers[key] = sorted({norm_value(r[output.var]) for r in rows if output.var in r})
    return answers, errors


ANSWER_LINE = re.compile(r"(?im)^\W*answer\W*:\s*\W*([\w-]+)")
QUESTION_PROMPT = """Build the query graph that answers this question: {question}

When the graph is complete, end your summary with one line "ANSWER: <id>", where <id> is the id of the subject or property in the graph whose values (or count) are the answer. Leave the line out for yes/no questions, they are answered by whether the graph has any match."""


def stated_answer(text: str, answers: dict[str, list[str]]) -> str | None:
    """The output the agent named, else the first one that is not fixed by the question."""
    for match in reversed(ANSWER_LINE.findall(text)):
        if match in answers:
            return match
    return None


def default_answer(graph: QueryGraph, answers: dict[str, list[str]]) -> str | None:
    """Without a stated answer: the first subject that is not restricted to an instance."""
    for subject in graph.subjects:
        fixed = any(isinstance(sq, SubjectSubQuery) and sq.instance_id for sq in subject.subqueries)
        if subject.id in answers and not fixed:
            return subject.id
    return next(iter(answers), None)


def expand(term: str, namespaces: dict[str, str]) -> str:
    """Full IRI of an IRI, wrapped IRI or prefixed name."""
    term = term.strip()
    if term.startswith("<") and term.endswith(">"):
        return term[1:-1]
    prefix, _, local = term.partition(":")
    if "://" not in term and prefix in namespaces:
        return str(namespaces[prefix]) + local
    return term


def _f1(gold, found) -> float:
    return f1_counts(Counter(set(gold)), Counter(set(found)))[0]


def score_structure(graph: QueryGraph, gold: dict[str, list[str]], namespaces: dict[str, str]) -> dict:
    """F1 of the ontology terms against the gold query's. The graph types every node while the
    gold query rarely does, so classes only count as recall, where the gold query has any."""
    full = lambda term: expand(term, namespaces)
    classes = {full(s.uri) for s in graph.subjects if s.uri}
    properties = {full(l.uri) for l in graph.links if l.uri} | {
        full(sq.property_id) for s in graph.subjects for sq in s.subqueries if sq.property_id
    }
    entities = {
        full(sq.instance_id)
        for s in graph.subjects
        for sq in s.subqueries
        if isinstance(sq, SubjectSubQuery) and sq.instance_id
    }
    local = lambda iris: [re.split(r"[/#]", iri)[-1].casefold() for iri in iris]
    # the graph can express neither categories nor other IRIs as instances
    gold_entities = [e for e in gold["entities"] if e.startswith(RESOURCE)]
    properties -= {RDFS_LABEL} - set(gold["properties"])
    return {
        "class_recall": len(classes & set(gold["classes"])) / len(gold["classes"]) if gold["classes"] else None,
        "f1_property": _f1(gold["properties"], properties) if gold["properties"] else None,
        # dbo:/dbp: variants of a property count as the same
        "f1_property_local": _f1(local(gold["properties"]), local(properties)) if gold["properties"] else None,
        "f1_entity": _f1(gold_entities, entities) if gold_entities else None,
    }
