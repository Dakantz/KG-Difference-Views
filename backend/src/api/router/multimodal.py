from dataclasses import dataclass
import io
from typing import Any
import requests

from fastapi import (
    APIRouter,
    Body,
)

from api.config import ManManDep
from explorative.data_tensor import DataTensorResp
from PIL import Image
from base64 import b64decode
import re
from fastapi.responses import Response
from pydantic import BaseModel

from explorative.dim_reduction import DimensionalityReducer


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
