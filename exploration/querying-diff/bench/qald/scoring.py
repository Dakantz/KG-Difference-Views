"""QALD-9-plus: answers of a predicted query graph and their scores against the gold ones."""

import json
import re
from collections import Counter

from assistant.assistant_model import AssistantSubQueryType, QueryGraph, SubjectSubQuery
from assistant.sparql_gen import SparqlOptions, is_aggregated
from bench.diff.scoring import f1_counts
from bench.qald.gold import RDFS_LABEL, RESOURCE, answer_set, bindings, norm_value
from bench.services import Services, sparql_json

# rows fetched per output of a predicted graph
MAX_ROWS = 100_000

QUESTION_PROMPT = """Build the query graph that answers this question: {question}

When the graph is complete, end your summary with one line "ANSWER: <id>", where <id> is the id of the subject or property in the graph whose values (or count) are the answer. Leave the line out for yes/no questions, they are answered by whether the graph has any match."""
ANSWER_LINE = re.compile(r"(?im)^\W*answer\W*:\s*\W*([\w-]+)")

# the answers of a graph by output: subject/subquery id -> sorted distinct values
Answers = dict[str, list[str]]


def score_answers(gold: list[str], predicted: list[str] | None) -> dict:
    """P/R/F1 of a question. ``precision_qald`` follows the QALD convention: no answer to an
    answerable question has precision 1 (its macro F1 is built from the macro P and R)."""
    gold_set, found = set(gold), set(predicted or [])
    if not gold_set or not found:
        f1 = precision = recall = float(gold_set == found)
        precision_qald = 1.0 if not found else 0.0
    else:
        tp = len(gold_set & found)
        precision_qald = precision = tp / len(found)
        recall = tp / len(gold_set)
        f1 = 2 * precision * recall / (precision + recall) if tp else 0.0
    return {"f1": f1, "precision": precision, "recall": recall, "precision_qald": precision_qald}


# --- answers of a predicted graph ---


class GraphQueries:
    """Runs the SPARQL queries of a graph; a query that cannot be generated or executed is an
    error of the prediction, collected in ``errors``."""

    def __init__(self, graph: QueryGraph, options: SparqlOptions, endpoint: str, timeout: float):
        self.graph = graph
        self.options = options
        self.endpoint = endpoint
        self.timeout = timeout
        self.errors: list[str] = []

    def run(self, **changes) -> tuple[list[dict], list]:
        """The rows and outputs of the graph's query with the ``changes`` of the options;
        none if it failed."""
        try:
            generated = self.graph.sparql(self.options.model_copy(update=changes))
            return bindings(sparql_json(self.endpoint, generated.query, self.timeout)), generated.outputs
        except Exception as e:
            self.errors.append(f"{type(e).__name__}: {e}")
            return [], []


def output_ids(graph: QueryGraph) -> list[str]:
    """The subjects and the property subqueries of a graph, the possible answers."""
    properties = [
        sq.id
        for s in graph.subjects
        for sq in s.subqueries
        if sq.type in (AssistantSubQueryType.QUERY_PROP, AssistantSubQueryType.IMAGE_PROP)
    ]
    return [s.id for s in graph.subjects] + properties


def output_key(output) -> str:
    return output.subject_id if output.kind == "subject" else output.element_id


def boolean_answers(queries: GraphQueries) -> Answers:
    """A yes/no answer: whether the graph has a match. Counted, as an aggregate query always
    has a row."""
    rows, _ = queries.run(mode="count", limit=1)
    if not rows:
        return {}
    count = float(next(iter(rows[0].values()))["value"])
    return {"": [str(count > 0).lower()]}


def graph_answers(
    graph: QueryGraph, options: SparqlOptions, endpoint: str, timeout: float, boolean: bool
) -> tuple[Answers, list[str]]:
    """Distinct values per output of the graph (by subject/subquery id) and the query errors.

    For yes/no questions the only output is "" with whether the graph has a match.
    """
    if not graph.subjects:
        return {}, []
    queries = GraphQueries(graph, options, endpoint, timeout)
    if boolean:
        return boolean_answers(queries), queries.errors
    aggregated = any(is_aggregated(x) for s in graph.subjects for x in (s, *s.subqueries))
    # one projected query per output: the full join of several outputs can be huge
    projections = [None] if aggregated else [[i] for i in output_ids(graph)]
    answers: Answers = {}
    for projection in projections:
        rows, outputs = queries.run(projection=projection, limit=MAX_ROWS)
        for output in outputs:
            key = output_key(output)
            # the outputs also list what is not projected
            if output.kind in ("subject", "property", "image") and (projection is None or key in projection):
                answers[key] = sorted({norm_value(r[output.var]) for r in rows if output.var in r})
    return answers, queries.errors


def stated_answer(text: str, answers: Answers) -> str | None:
    """The output the agent named in its last ANSWER line that names one."""
    for match in reversed(ANSWER_LINE.findall(text)):
        if match in answers:
            return match
    return None


def default_answer(graph: QueryGraph, answers: Answers) -> str | None:
    """Without a stated answer: the first subject that is not restricted to an instance."""
    for subject in graph.subjects:
        fixed = any(isinstance(sq, SubjectSubQuery) and sq.instance_id for sq in subject.subqueries)
        if subject.id in answers and not fixed:
            return subject.id
    return next(iter(answers), None)


def chosen_answer(graph: QueryGraph, text: str, answers: Answers) -> tuple[str | None, bool]:
    """The output taken as the answer and whether it was not guessed: the yes/no output or
    the one the agent named."""
    if "" in answers:
        return "", True
    stated = stated_answer(text, answers)
    if stated is not None:
        return stated, True
    return default_answer(graph, answers), False


# --- structure ---


def expand(term: str, namespaces: dict[str, str]) -> str:
    """Full IRI of an IRI, wrapped IRI or prefixed name."""
    term = term.strip()
    if term.startswith("<") and term.endswith(">"):
        return term[1:-1]
    prefix, _, local = term.partition(":")
    if "://" not in term and prefix in namespaces:
        return str(namespaces[prefix]) + local
    return term


def local_names(iris) -> list[str]:
    """The case-folded local names, so that dbo:/dbp: variants of a property match."""
    return [re.split(r"[/#]", iri)[-1].casefold() for iri in iris]


def set_f1(gold, found) -> float:
    return f1_counts(Counter(set(gold)), Counter(set(found)))[0]


def graph_terms(graph: QueryGraph, namespaces: dict[str, str]) -> tuple[set[str], set[str], set[str]]:
    """The full IRIs of the classes, properties and instances of a graph."""
    classes = {expand(s.uri, namespaces) for s in graph.subjects if s.uri}
    properties = {expand(link.uri, namespaces) for link in graph.links if link.uri}
    entities = set()
    for subject in graph.subjects:
        for sq in subject.subqueries:
            if sq.property_id:
                properties.add(expand(sq.property_id, namespaces))
            if isinstance(sq, SubjectSubQuery) and sq.instance_id:
                entities.add(expand(sq.instance_id, namespaces))
    return classes, properties, entities


def score_structure(graph: QueryGraph, gold: dict[str, list[str]], namespaces: dict[str, str]) -> dict:
    """F1 of the ontology terms against the gold query's. The graph types every node while the
    gold query rarely does, so classes only count as recall, where the gold query has any."""
    classes, properties, entities = graph_terms(graph, namespaces)
    # the graph can express neither categories nor other IRIs as instances
    gold_entities = [e for e in gold["entities"] if e.startswith(RESOURCE)]
    # every graph has labels, they only count where the gold query asks for them
    properties -= {RDFS_LABEL} - set(gold["properties"])
    gold_classes, gold_properties = gold["classes"], gold["properties"]
    return {
        "class_recall": len(classes & set(gold_classes)) / len(gold_classes) if gold_classes else None,
        "f1_property": set_f1(gold_properties, properties) if gold_properties else None,
        "f1_property_local": (
            set_f1(local_names(gold_properties), local_names(properties)) if gold_properties else None
        ),
        "f1_entity": set_f1(gold_entities, entities) if gold_entities else None,
    }


# --- a question ---


def gold_endpoint_answers(endpoint: str, sparql: str, timeout: float) -> tuple[list[str] | None, str | None]:
    """The answers of the gold query on our endpoint, or the error it fails with."""
    try:
        return answer_set(sparql_json(endpoint, sparql, timeout)), None
    except Exception as e:
        return None, f"{type(e).__name__}: {e}"


def answer_scores(answers: Answers, chosen: str | None, golds: dict[str, list[str] | None]) -> dict:
    """The scores of the chosen output per gold source, and the best output's F1 (an upper bound)."""
    predicted = answers.get(chosen) if chosen is not None else None
    scores: dict = {}
    for source, gold in golds.items():
        if gold is None:
            continue
        scored = score_answers(gold, predicted)
        scores |= {f"{k}_{source}": v for k, v in scored.items()}
        best = [score_answers(gold, a)["f1"] for a in answers.values()]
        scores[f"best_f1_{source}"] = max(best, default=scored["f1"])
        scores[f"n_gold_{source}"] = len(gold)
    return scores


def predicted_sparql(graph: QueryGraph, options: SparqlOptions, errors: list[str]) -> str:
    """The graph's query as the editor shows it; "" (and an error) if it cannot be made."""
    if not graph.subjects:
        return ""
    try:
        return graph.to_sparql(options)
    except Exception as e:
        errors.append(f"{type(e).__name__}: {e}")
        return ""


def score_graph(row: dict, graph: QueryGraph, text: str, manman, timeout: float, services: Services) -> dict:
    """Executes the predicted graph and scores its answers and terms against the question's
    gold. Failing queries are errors of the prediction, unless the endpoint is down."""
    endpoint = manman.db_config.sparql_endpoint
    om = manman.ontology_manager
    options = SparqlOptions.from_ontology(om, labels=False, order=False)

    answers, errors = graph_answers(graph, options, endpoint, timeout, row["qtype"] == "boolean")
    gold_endpoint, gold_error = gold_endpoint_answers(endpoint, row["sparql"], timeout)
    if errors or gold_error:
        services.check_endpoint(f"failed queries ({(errors or [gold_error])[0]})")
    chosen, stated = chosen_answer(graph, text, answers)
    golds = {"endpoint": gold_endpoint, "dataset": json.loads(row["answers"])}

    sparql = predicted_sparql(graph, options, errors)
    gold = {k: json.loads(row[k]) for k in ("classes", "properties", "entities")}
    namespaces = {str(k): str(v) for k, v in om.namespaces().items()}
    return {
        **answer_scores(answers, chosen, golds),
        **score_structure(graph, gold, namespaces),
        "answer_id": chosen,
        "answer_stated": stated,
        "n_answers": len(answers.get(chosen, [])) if chosen is not None else 0,
        "gold_error": gold_error,
        "query_errors": json.dumps(errors),
        "predicted_sparql": sparql,
        "predicted_graph": graph.model_dump_json(exclude_none=True),
    }
