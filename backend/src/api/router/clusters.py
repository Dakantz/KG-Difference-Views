"""Clusters of a 2D projection: suggested clusters of its points, and the cluster search for
attributes of the knowledge graph that recreate the (corrected) clusters
(assistant/progressive/clusters.py).

``POST /clusters/suggest`` clusters points (explorative/clustering.py);
``WS /clusters/ws`` streams the rules of a search as they are scored (the protocol is
documented in assistant/progressive/clusters.py), ``POST /clusters/search`` returns the
whole result at once.
"""

import asyncio

from fastapi import APIRouter, Body, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, ValidationError

from api.config import ManMan, ManManDep
from api.router.progressive import _Connection, _Run
from assistant.progressive import SamplingCancelled
from assistant.progressive.clusters import (
    ClusterSearchDone,
    ClusterSearchRequest,
    ClusterSearchResult,
    search_clusters,
)
from explorative.clustering import ClusterSuggestion, ClusterSuggestRequest, suggest_clusters

clusters_router = APIRouter(prefix="/clusters")


@clusters_router.post("/suggest")
def suggest(request: ClusterSuggestRequest = Body(...)) -> ClusterSuggestion:
    try:
        return suggest_clusters(request)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))


@clusters_router.post("/search")
def search(manman: ManManDep, request: ClusterSearchRequest = Body(...)) -> ClusterSearchResult:
    try:
        return search_clusters(manman.progressive, request)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))


class ClusterSearchMessage(BaseModel):
    """Client message: ``search`` starts a search (cancelling the running one), ``cancel`` stops it."""

    type: str
    request_id: str | None = None
    request: ClusterSearchRequest | None = None


class ClusterSearchError(BaseModel):
    type: str = "error"
    request_id: str | None = None
    message: str


async def _search(connection: _Connection, manman: ManMan, run: _Run, request: ClusterSearchRequest):
    """Runs the (blocking) search in a worker thread and forwards its events as they come."""
    loop = asyncio.get_running_loop()
    queue: asyncio.Queue = asyncio.Queue()

    def work():
        try:
            return search_clusters(
                manman.progressive, request,
                emit=lambda event: loop.call_soon_threadsafe(queue.put_nowait, event), cancel=run.token,
            )
        finally:
            loop.call_soon_threadsafe(queue.put_nowait, None)

    worker = loop.run_in_executor(None, work)
    done = None
    while (event := await queue.get()) is not None:
        if isinstance(event, ClusterSearchDone):
            done = event
        else:
            await connection.send(run, event)
    try:
        await worker
    except SamplingCancelled:
        return
    except ValueError as e:
        await connection.send(run, ClusterSearchError(message=str(e)))
        return
    except Exception as e:
        print("Cluster search failed:", repr(e))
        await connection.send(run, ClusterSearchError(message=f"Search failed: {e}"))
        return
    if done is not None:
        await connection.send(run, done)


@clusters_router.websocket("/ws")
async def clusters_ws(websocket: WebSocket, manman: ManManDep):
    await websocket.accept()
    connection = _Connection(websocket)
    run: _Run | None = None
    tasks: set[asyncio.Task] = set()
    try:
        while True:
            raw = await websocket.receive_text()
            try:
                message = ClusterSearchMessage.model_validate_json(raw)
            except ValidationError as e:
                await connection.send(_Run(None), ClusterSearchError(message=f"Invalid message: {e}"))
                continue
            # a new search or a cancel stops the running one
            if run is not None:
                run.token.cancel()
                run = None
            if message.type == "search" and message.request is not None:
                run = _Run(message.request_id)
                task = asyncio.create_task(_search(connection, manman, run, message.request))
                tasks.add(task)
                task.add_done_callback(tasks.discard)
    except WebSocketDisconnect:
        pass
    finally:
        connection.open = False
        if run is not None:
            run.token.cancel()
