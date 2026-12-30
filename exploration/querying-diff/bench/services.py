"""The services a benchmark run depends on: the KG's SPARQL endpoint and the LLM server.

The backend turns failed SPARQL requests into empty results and an agent turn whose LLM
request failed into an "error" turn, so an outage would be scored as a wrong answer. Here,
requests are retried, and after a failure the service is probed: if it is down, ServiceDown
stops the run; if the endpoint refused requests of a row (rate limits), EndpointBusy leaves
the row for the next start. Either way the row is not scored.
"""

import json
import os
import random
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from contextlib import contextmanager
from functools import partial
from typing import Callable

from eval_common import wait_for_endpoint

# seconds a probe may take
PROBE_TIMEOUT = 30


class ServiceDown(RuntimeError):
    """The endpoint or LLM server does not answer: the run stops, its row is not scored."""


class EndpointBusy(RuntimeError):
    """The endpoint answers, but refused requests of a row (rate limit, gateway error, lost
    connection): the row is not scored but left for the next start."""


def is_unavailable(error: Exception) -> bool:
    """Whether a failed request says that the endpoint did not serve it, rather than that the
    query is bad (4xx, 500) or too expensive (a read timeout)."""
    code = getattr(error, "code", None)
    if code is not None:
        return code in (429, 502, 503, 504)
    reason = getattr(error, "reason", error)
    return not isinstance(reason, TimeoutError)


class SparqlFailures:
    """Requests that failed for good (after their retries), over all threads: all of them and
    those the endpoint did not serve."""

    def __init__(self):
        self._failed = 0
        self._unavailable = 0
        self._lock = threading.Lock()

    def add(self, error: Exception):
        with self._lock:
            self._failed += 1
            self._unavailable += is_unavailable(error)

    def counts(self) -> tuple[int, int]:
        with self._lock:
            return self._failed, self._unavailable


# the SPARQL requests of the backend (rdflib's connector, see open_manman) and of sparql_json
SPARQL_FAILURES = SparqlFailures()


def is_retryable(error: Exception) -> bool:
    """Rate limits, server errors and lost connections; not the errors of a bad request."""
    code = getattr(error, "code", None)
    return code is None or code == 429 or code >= 500


class Throttle:
    """Shared by all threads: at most ``concurrency`` SPARQL requests at a time, and after a
    request was refused (rate limit, gateway error), a pause of all of them.

    Public endpoints such as qlever.dev limit the requests per client; backing off per thread
    alone lets the other threads keep the limit exhausted.
    """

    def __init__(self, concurrency: int):
        self._slots = threading.BoundedSemaphore(concurrency)
        self._lock = threading.Lock()
        self._paused_until = 0.0

    def pause(self, seconds: float):
        with self._lock:
            self._paused_until = max(self._paused_until, time.monotonic() + seconds)

    @contextmanager
    def slot(self):
        with self._slots:
            while (wait := self._paused_until - time.monotonic()) > 0:
                time.sleep(wait)
            yield


# the throttle of the SPARQL requests, see retried
SPARQL_THROTTLE = Throttle(int(os.environ.get("ONSET_BENCH_SPARQL_CONCURRENCY", "2")))

# longest wait before a retry, in seconds
MAX_BACKOFF = 60


def backoff(error: Exception, attempt: int) -> float:
    """Seconds to wait before retry ``attempt`` (from 0): the endpoint's Retry-After if it gives
    one, else exponential with jitter, so that threads refused together do not retry together."""
    headers = getattr(error, "headers", None)
    retry_after = headers.get("Retry-After") if headers else None
    if retry_after and retry_after.strip().isdigit():
        return min(float(retry_after), MAX_BACKOFF)
    return min(2**attempt, MAX_BACKOFF) * random.uniform(1, 1.5)


def retried(
    send: Callable,
    tries: int = 8,
    busy_tries: int = 12,
    failures: SparqlFailures | None = None,
    throttle: Throttle | None = SPARQL_THROTTLE,
) -> Callable:
    """``send`` (an urlopen) through ``throttle``, repeated with backoff on retryable errors; a
    refused request pauses all requests of the throttle. The requests that fail for good are
    counted in ``failures``.

    A request the endpoint did not serve (rate limit, gateway error) is sent up to ``busy_tries``
    times, about 6 min of backoff: qlever.dev's limit outlasts the 2.5 min of 8 tries, and a row
    with a refused request has to run again. Other errors are sent up to ``tries`` times."""

    def attempt_once(*args, **kwargs):
        if throttle is None:
            return send(*args, **kwargs)
        with throttle.slot():
            return send(*args, **kwargs)

    def with_retries(*args, **kwargs):
        for attempt in range(max(tries, busy_tries)):
            try:
                return attempt_once(*args, **kwargs)
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                # QLever answers a bad query with 500: worth a quick retry, not a long wait
                server_error = getattr(e, "code", None) == 500
                limit = busy_tries if is_unavailable(e) else tries
                if attempt >= limit - 1 or not is_retryable(e) or (server_error and attempt >= 2):
                    if failures is not None:
                        failures.add(e)
                    raise
                wait = 1.0 if server_error else backoff(e, attempt)
                if throttle is not None and is_unavailable(e):
                    throttle.pause(wait)
                print(f"SPARQL request failed ({e}), retrying in {wait:.0f} s", flush=True)
                time.sleep(wait)

    return with_retries


def sparql_json(endpoint: str, query: str, timeout: float) -> dict:
    """The SPARQL JSON result of ``query``; raises if it fails (also after retries)."""
    request = urllib.request.Request(
        endpoint,
        data=urllib.parse.urlencode({"query": query}).encode(),
        headers={
            "Accept": "application/sparql-results+json",
            "Content-Type": "application/x-www-form-urlencoded",
        },
    )
    # a timeout is the query's own cost here, but it may as well be the endpoint's load
    send = retried(urllib.request.urlopen, tries=3, failures=SPARQL_FAILURES)
    with send(request, timeout=timeout) as response:
        return json.load(response)


class Services:
    """Probes of the endpoint and the LLM server; each probe raises if its service is down."""

    def __init__(self, probe_endpoint: Callable[[], None], probe_llm: Callable[[], None]):
        self.probe_endpoint = probe_endpoint
        self.probe_llm = probe_llm

    @classmethod
    def of(cls, endpoint: str, llm) -> "Services":
        """Probes of a SPARQL endpoint URL and of an agent.llm.AgentLLM's server."""
        return cls(partial(probe_endpoint, endpoint), partial(probe_llm, llm))

    def check_endpoint(self, after: str):
        """Raises ServiceDown if the endpoint does not answer; ``after`` says what failed."""
        try:
            self.probe_endpoint()
        except Exception as e:
            raise ServiceDown(f"SPARQL endpoint down after {after}: {e}") from e

    def check_llm(self, after: str):
        """Raises ServiceDown if the LLM server does not answer; ``after`` says what failed."""
        try:
            self.probe_llm()
        except Exception as e:
            raise ServiceDown(f"LLM server down after {after}: {e}") from e

    @contextmanager
    def watching_sparql(self):
        """Checks the SPARQL requests that failed for good during the block (in any thread: a
        check too many is cheap, a missed outage is not). If the endpoint is down, ServiceDown;
        if it refused requests, EndpointBusy, as the backend turned them into empty results."""
        failed_before, unavailable_before = SPARQL_FAILURES.counts()
        yield
        failed, unavailable = SPARQL_FAILURES.counts()
        failed, unavailable = failed - failed_before, unavailable - unavailable_before
        if failed:
            self.check_endpoint(f"{failed} failed SPARQL request(s)")
        if unavailable:
            raise EndpointBusy(f"the endpoint refused {unavailable} SPARQL request(s), the row is not scored")


def probe_endpoint(endpoint: str):
    """One ASK {} without waiting for the endpoint to come up."""
    wait_for_endpoint(endpoint, timeout=0, interval=PROBE_TIMEOUT)


def probe_llm(llm):
    """Lists the models of the server of an AgentLLM, without the client's retries."""
    llm.client.with_options(timeout=PROBE_TIMEOUT, max_retries=0).models.list()


def open_manman(config_id: str, setup):
    """The ManMan of a configuration, with retried SPARQL requests, checked to have a schema.

    A stored schema of other data finds nothing at all, which would also be scored as
    mistakes of the agent.
    """
    import api.config  # sets rdflib's urlopen to one with a timeout, wrapped here
    import rdflib.plugins.stores.sparqlconnector as connector

    connector.urlopen = retried(connector.urlopen, failures=SPARQL_FAILURES)
    manman = api.config.ManMan(config_id, setup)
    if not manman.guidance_man.schema_index().classes:
        raise SystemExit(
            f"No stored schema for {setup.name} ({setup.conn_str}), run ../querying/init-db.py"
        )
    return manman
