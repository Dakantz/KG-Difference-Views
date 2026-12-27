"""The services a benchmark run depends on: the KG's SPARQL endpoint and the LLM server.

The backend turns failed SPARQL requests into empty results and an agent turn whose LLM
request failed into an "error" turn, so an outage would be scored as a wrong answer. Here,
requests are retried, and after a failure the service is probed: if it is down, ServiceDown
stops the run; if the endpoint refused requests of a row (rate limits), EndpointBusy leaves
the row for the next start. Either way the row is not scored.
"""

import json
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


def retried(send: Callable, tries: int = 5, failures: SparqlFailures | None = None) -> Callable:
    """``send`` (an urlopen) repeated with exponential backoff on retryable errors; the
    requests that fail for good are counted in ``failures``."""

    def with_retries(*args, **kwargs):
        for attempt in range(tries):
            try:
                return send(*args, **kwargs)
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                if attempt == tries - 1 or not is_retryable(e):
                    if failures is not None:
                        failures.add(e)
                    raise
                print(f"SPARQL request failed ({e}), retrying", flush=True)
                time.sleep(2**attempt)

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
