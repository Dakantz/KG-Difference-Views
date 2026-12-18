from dataclasses import dataclass
import io
from typing import Any
import requests

from fastapi import (
    APIRouter,
    Body,
    HTTPException,
)

from api.config import ManManDep
from explorative.data_tensor import DataTensorResp
from PIL import Image
from base64 import b64decode
import re
from fastapi.responses import Response
from pydantic import BaseModel

from explorative.attribute_features import attribute_features, first_value
from explorative.dim_reduction import DimensionalityReducer
from assistant.assistant_model import AssistantSubQueryType, QueryGraph
from assistant.progressive.attributes import AttributeSpec, context_graph, fetch_attribute
from assistant.progressive.concurrency import JobPool
from assistant.progressive.runners import Term
from rdflib import URIRef


multimodal_router = APIRouter(prefix="/search")


@multimodal_router.post("/encode/text")
def encode_text(
    manman: ManManDep,
    text: str = Body(...),
) -> DataTensorResp:
    return manman.guidance_man.encode(text=text).to_resp()


@multimodal_router.post("/encode/image")
def encode_image(manman: ManManDep, image: str = Body(...)) -> DataTensorResp:
    # url encoded base 64 data
    image_data = re.match(r"^data:image/([^;]+);base64,(.*)$", image)
    if not image_data:
        raise ValueError("Invalid image data")
    print("Decoding image data of:", format(image_data.group(1)))
    image_content = b64decode(image_data.group(2))
    image_pil = Image.open(io.BytesIO(image_content))
    image_pil = image_pil.convert("RGB")
    return manman.guidance_man.encode(image=image_pil).to_resp()


class DimReduceQuery(BaseModel):
    query: str
    target_properties: list[str]


@multimodal_router.post("/dim-reduce")
def dim_reduce(
    manman: ManManDep,
    query: str = Body(...),
    target_properties: list[str] = Body(...),
    algorithm: str = Body("umap"),
    remove_vectors: bool = Body(True),
    compare: list[DimReduceQuery] = Body([]),
) -> list[dict[str, Any]]:
    """
    2D coordinates (`dim_reduced`) of the target tensors of the query's results. The results
    of the `compare` queries are reduced in the same fit (records tagged by `query_index`, 0
    for `query`, i + 1 for compare[i]), e.g. for the previous query of a difference view.
    """
    dim_reducer = DimensionalityReducer(oman=manman.ontology_manager, method=algorithm)
    queries = [(query, target_properties)] + [
        (c.query, c.target_properties) for c in compare
    ]
    result = dim_reducer.fit_transform_from_queries(queries)
    if remove_vectors:
        for record in result:
            for prop in queries[record["query_index"]][1]:
                record.pop(prop, None)
    return result


class AttributeReduceGraph(BaseModel):
    graph: QueryGraph
    # the subject whose instances are the points (graph id), None for the first
    subject_id: str | None = None


class AttributeReduceRequest(AttributeReduceGraph):
    # the attributes: ids of the graph's query prop subqueries (of any subject)
    features: list[str]
    algorithm: str = "umap"
    # earlier graphs (difference view) reduced in the same fit, with the same attributes
    compare: list[AttributeReduceGraph] = []


class AttributePoint(BaseModel):
    # 0 for the request's graph, i + 1 for compare[i]
    query_index: int
    # the instance (n3, as the query results give it)
    instance: str
    dim_reduced: list[float]
    # a value of each attribute (feature id), for hover texts and colours
    values: dict[str, str | float | None]


class AttributeFeature(BaseModel):
    id: str
    label: str
    # used: the attribute had values (and some variation); ordered: numbers/dates
    used: bool
    ordered: bool = False
    categories: list[str] = []
    # the values reached the row cap: some instances may lack them
    truncated: bool = False


class AttributeReduction(BaseModel):
    points: list[AttributePoint]
    features: list[AttributeFeature]


@multimodal_router.post("/dim-reduce/attributes")
def dim_reduce_attributes(manman: ManManDep, request: AttributeReduceRequest = Body(...)) -> AttributeReduction:
    """2D projection of the instances of a subject by attributes selected in the graph
    (explorative/attribute_features.py). Each attribute's values are fetched per instance
    in the context of the graph (assistant/progressive/attributes.py), so instances lacking
    some attributes are kept (their values imputed) and multi-valued attributes do not
    multiply the points. Instances without any attribute value are left out."""
    sampler = manman.progressive.metered()
    graphs = [AttributeReduceGraph(graph=request.graph, subject_id=request.subject_id), *request.compare]
    specs: list[tuple[str, AttributeSpec, str]] = []
    for feature in request.features:
        found = [
            (subject, sq) for subject in request.graph.subjects for sq in subject.subqueries
            if sq.id == feature and sq.type in (AssistantSubQueryType.QUERY_PROP, AssistantSubQueryType.IMAGE_PROP)
        ]
        if not found:
            raise HTTPException(status_code=422, detail=f"No query prop {feature} in the graph")
        subject, subquery = found[0]
        label = subquery.property_label or subquery.property_id
        specs.append((feature, AttributeSpec(key=f"{subject.id}|{subquery.property_id}", value_kind="attribute",
                                              subject_id=subject.id, prop=subquery.property_id), label))
    jobs, keys = [], []
    for index, entry in enumerate(graphs):
        graph = entry.graph
        subject_id = entry.subject_id or (graph.subjects[0].id if graph.subjects else None)
        if subject_id is None or not graph.has_subject(subject_id):
            if index == 0:
                raise HTTPException(status_code=422, detail=f"The subject {subject_id} is not in the graph")
            continue
        context = context_graph(graph)
        for feature, spec, _ in specs:
            if not graph.has_subject(spec.subject_id):
                continue
            jobs.append(lambda c=context, s=subject_id, sp=spec: fetch_attribute(sampler, c, s, sp, 3 * sampler.config.timeout))
            keys.append((index, feature))
    pool = JobPool(sampler.config.parallelism, name="attributes")
    try:
        fetched = pool.run_all(jobs, 6 * sampler.config.timeout)
    finally:
        pool.close()
    attributes: dict[str, dict[str, list]] = {feature: {} for feature, _, _ in specs}
    instances: dict[str, None] = {}
    truncated: set[str] = set()
    for (index, feature), values in zip(keys, fetched):
        if values is None:
            raise HTTPException(status_code=504, detail=f"The values of {feature} could not be fetched")
        if getattr(values, "truncated", False):
            truncated.add(feature)
        for instance, terms in values.items():
            row = f"{index}\x00{instance}"
            attributes[feature][row] = terms
            instances[row] = None
    rows = list(instances)
    X, columns = attribute_features(rows, attributes)
    used = {c.key: c for c in columns}
    features = [
        AttributeFeature(id=feature, label=label, used=feature in used, ordered=used[feature].ordered if feature in used else False,
                         categories=used[feature].categories if feature in used else [], truncated=feature in truncated)
        for feature, _, label in specs
    ]
    if X.shape[1] == 0 or len(rows) == 0:
        return AttributeReduction(points=[], features=features)
    try:
        coords = DimensionalityReducer(oman=manman.ontology_manager, method=request.algorithm).fit_transform(X)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    points = []
    for row, xy in zip(rows, coords.tolist()):
        index, instance = row.split("\x00", 1)
        points.append(AttributePoint(
            query_index=int(index),
            instance=manman.ontology_manager.to_readable(URIRef(instance)),
            dim_reduced=[float(xy[0]), float(xy[1])],
            values={feature: first_value(attributes[feature].get(row)) for feature, _, _ in specs},
        ))
    return AttributeReduction(points=points, features=features)


class TableReduceRequest(BaseModel):
    # rows x attributes of query results (None: unbound), e.g. the groups of an aggregate query
    values: list[list[str | float | int | bool | None]]
    algorithm: str = "umap"


class TableReduction(BaseModel):
    # 2D coordinates per row, None for rows without any attribute value
    coords: list[list[float] | None]
    # per attribute: used (it had values and some variation), ordered (numbers/dates)
    used: list[bool]
    ordered: list[bool]


@multimodal_router.post("/dim-reduce/table")
def dim_reduce_table(manman: ManManDep, request: TableReduceRequest = Body(...)) -> TableReduction:
    """2D projection of result rows by their attribute values (one value per cell), with the
    features of the attribute projection (explorative/attribute_features.py). For results whose
    rows are not instances of one subject, e.g. the groups of an aggregate query."""
    width = max((len(row) for row in request.values), default=0)
    rows = [str(i) for i in range(len(request.values))]
    attributes: dict[str, dict[str, list[Term]]] = {str(j): {} for j in range(width)}
    for i, row in enumerate(request.values):
        for j, value in enumerate(row):
            if value is None or (isinstance(value, str) and value == ""):
                continue
            if isinstance(value, bool):
                term = Term(str(value).lower())
            elif isinstance(value, (int, float)):
                term = Term(repr(float(value)), datatype="http://www.w3.org/2001/XMLSchema#double")
            else:
                term = Term(value, iri=value.startswith("<") or value.startswith("http"))
            attributes[str(j)][str(i)] = [term]
    present = [r for r in rows if any(r in values for values in attributes.values())]
    X, columns = attribute_features(present, attributes)
    used = {c.key: c for c in columns}
    coords: list[list[float] | None] = [None] * len(rows)
    if X.shape[1] > 0 and present:
        try:
            reduced = DimensionalityReducer(oman=manman.ontology_manager, method=request.algorithm).fit_transform(X)
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e))
        for row, xy in zip(present, reduced.tolist()):
            coords[int(row)] = [float(xy[0]), float(xy[1])]
    return TableReduction(
        coords=coords,
        used=[str(j) in used for j in range(width)],
        ordered=[str(j) in used and used[str(j)].ordered for j in range(width)],
    )


@dataclass
class ImgCacheEntry:
    content: bytes
    media_type: str
    failed: bool = False


img_cache: dict[str, ImgCacheEntry] = {}


@multimodal_router.get("/wikimedia/proxy")
def wikimedia_proxy(url: str) -> Response:
    if url in img_cache:
        if img_cache[url].failed:
            raise ValueError("Failed to fetch Wikimedia page previously.")
        return Response(
            content=img_cache[url].content, media_type=img_cache[url].media_type
        )
    assert url.startswith("https://commons.wikimedia.org/wiki/")
    resp = requests.get(url, headers={"User-Agent": "QueryBuilder/1.0"})
    if resp.status_code != 200:
        img_cache[url] = ImgCacheEntry(content=b"", media_type="", failed=True)
        raise ValueError(f"Failed to fetch Wikimedia page: {resp.status_code}")
    # Extract the image URL from the Wikimedia page
    assert resp.headers["Content-Type"].startswith("image/")
    img_cache[url] = ImgCacheEntry(
        content=resp.content, media_type=resp.headers["Content-Type"]
    )
    return Response(content=resp.content, media_type=resp.headers["Content-Type"])
