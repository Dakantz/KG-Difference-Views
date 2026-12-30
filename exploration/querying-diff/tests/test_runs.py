"""Agent runs, the resumable row loop and the service checks (bench/runs.py, bench/services.py)."""

import json
import urllib.error

import pytest

from bench.diff import edits
from bench import services as services_module
from agent.llm import LLMError
from conftest import script, services_up, up
from bench.diff.queries import query_row
from bench.diff.edits import Sample
from fakes import ResponseDone, ScriptedLLM, dbo, final_answer, function_call
from bench.diff.phrasing import templated_text
from bench.runs import run_rows
from bench.services import EndpointBusy, ServiceDown, Services


def down():
    raise ConnectionRefusedError("connection refused")


def edit_row(full) -> dict:
    sample = Sample(0, 2, 1, edits.add_edit(full, 2, 1))
    return query_row(sample, "templated", templated_text(sample.edit), "")


def add_person_script():
    def add_link(history):
        out = [json.loads(m["output"]) for m in history if m.get("type") == "function_call_output"]
        call = function_call("c2", "add_link", from_id="ship_1", to_id=out[-1]["id"], uri=dbo("commander"))
        return [ResponseDone(output=[call])]

    first = ResponseDone(output=[function_call("c1", "add_subject", uri=dbo("Person"))], usage={"total_tokens": 7})
    return [[first], add_link, final_answer("done")]


def test_agent_run_end_to_end(full, manman, services):
    evaluate = script("diff-eval-agent").evaluate
    row = edit_row(full)
    manman.llm = ScriptedLLM(add_person_script())
    result, history = evaluate(row, manman, {"cfg_name": "DBpedia"}, services)
    assert result["exact"] == result["edit_f1"] == result["preserved"] == 1
    assert result["done_reason"] == "completed" and result["error"] is None
    assert result["n_tool_calls"] == 2 and result["n_total_tokens"] == 7 and result["n_llm_turns"] == 3
    assert json.loads(result["tool_call_counts"]) == {"add_subject": 1, "add_link": 1}
    # the model saw the base graph
    assert '"ship_1"' in manman.llm.calls[0][1]["content"]
    assert history[-1]["type"] == "message" and any(item.get("role") == "user" for item in history)


class FailingLLM(ScriptedLLM):
    def respond(self, messages, tools):
        raise LLMError("LLM request to http://llm failed: Connection error.")


def test_failed_turn_is_a_result_only_if_the_llm_server_is_up(full, manman):
    evaluate = script("diff-eval-agent").evaluate
    row = edit_row(full)
    manman.llm = FailingLLM([])
    result, _ = evaluate(row, manman, {}, services_up())
    assert result["done_reason"] == "error" and "Connection error" in result["error"]
    assert result["changed"] == 0
    with pytest.raises(ServiceDown, match="LLM server down"):
        evaluate(row, manman, {}, Services(probe_endpoint=up, probe_llm=down))


def test_failed_sparql_requests_check_the_endpoint():
    checks = []
    service = Services(probe_endpoint=lambda: checks.append("probe"), probe_llm=up)
    bad_query = urllib.error.HTTPError("", 400, "", {}, None)
    with service.watching_sparql():
        pass
    assert checks == []
    # a bad query is the agent's: probed, scored
    with service.watching_sparql():
        services_module.SPARQL_FAILURES.add(bad_query)
    assert checks == ["probe"]
    # a refused one is not scored
    with pytest.raises(EndpointBusy, match="refused 1"):
        with service.watching_sparql():
            services_module.SPARQL_FAILURES.add(urllib.error.HTTPError("", 429, "", {}, None))
    with pytest.raises(ServiceDown, match="SPARQL endpoint down after 1 failed"):
        with Services(probe_endpoint=down, probe_llm=up).watching_sparql():
            services_module.SPARQL_FAILURES.add(bad_query)


def test_rows_are_resumed_and_failures_retried(tmp_path):
    out = tmp_path / "r.csv"
    calls = []

    def run(row):
        calls.append(row["row_id"])
        if row["row_id"] == "b" and calls.count("b") == 1:
            raise RuntimeError("flaky")
        return {"row_id": row["row_id"], "response": row["response"], "x": 1}, [{"role": "user"}]

    rows = [{"row_id": "a", "response": "q a"}, {"row_id": "b", "response": "q b"}]
    assert run_rows(rows, run, out, tmp_path / "h.jsonl", check_columns=["response"]) == 1
    assert run_rows(rows, run, out, tmp_path / "h.jsonl", check_columns=["response"]) == 0
    assert calls == ["a", "b", "b"]
    assert [json.loads(line)["row_id"] for line in (tmp_path / "h.jsonl").read_text().splitlines()] == ["a", "b"]
    # results of other queries are not mixed in
    with pytest.raises(SystemExit, match="other queries"):
        run_rows([{"row_id": "a", "response": "changed"}, rows[1]], run, out, check_columns=["response"])
    with pytest.raises(SystemExit, match="not queries"):
        run_rows(rows[:1], run, out)


def test_service_down_stops_the_run(tmp_path):
    out = tmp_path / "r.csv"

    def run(row):
        if row["row_id"] == "b":
            raise ServiceDown("LLM server down")
        return {"row_id": row["row_id"]}, None

    rows = [{"row_id": "a"}, {"row_id": "b"}, {"row_id": "c"}]
    with pytest.raises(SystemExit, match="Stopped: LLM server down"):
        run_rows(rows, run, out)
    # what was done is kept, the rest is left for the next start; rows run in parallel, so
    # none may be done when b fails
    assert not out.exists() or "b" not in out.read_text()


def test_retries(monkeypatch):
    monkeypatch.setattr(services_module.time, "sleep", lambda s: None)

    def failing(code, times):
        errors = [urllib.error.HTTPError("", code, "", {}, None)] * times

        def send():
            if errors:
                raise errors.pop()
            return "ok"

        return services_module.retried(send, tries=3, busy_tries=4, failures=counter, throttle=throttle)

    throttle = services_module.Throttle(1)

    counter = services_module.SparqlFailures()
    assert failing(429, 2)() == "ok"
    assert counter.counts() == (0, 0)
    # a refused request gets busy_tries, another server error tries
    assert failing(503, 3)() == "ok"
    for code, times in ((503, 4), (502, 4), (504, 4), (501, 3), (400, 1)):
        with pytest.raises(urllib.error.HTTPError):
            failing(code, times)()
    assert counter.counts() == (5, 3)

    # a 500, QLever's answer to a bad query, is tried three times only
    calls = []

    def bad_query():
        calls.append(1)
        raise urllib.error.HTTPError("", 500, "", {}, None)

    with pytest.raises(urllib.error.HTTPError):
        services_module.retried(bad_query, tries=8, failures=counter, throttle=throttle)()
    assert len(calls) == 3
    assert counter.counts() == (6, 3)


def test_backoff_and_throttle(monkeypatch):
    import email.message

    headers = email.message.Message()
    headers["Retry-After"] = "7"
    limited = urllib.error.HTTPError("", 429, "", headers, None)
    assert services_module.backoff(limited, 0) == 7
    assert 4 <= services_module.backoff(urllib.error.HTTPError("", 503, "", {}, None), 2) <= 6
    assert services_module.backoff(ConnectionResetError(), 20) <= 1.5 * services_module.MAX_BACKOFF

    # a refused request pauses the other threads' requests too
    now = [100.0]
    slept = []
    monkeypatch.setattr(services_module.time, "monotonic", lambda: now[0])

    def sleep(seconds):
        slept.append(seconds)
        now[0] += seconds

    monkeypatch.setattr(services_module.time, "sleep", sleep)
    throttle = services_module.Throttle(2)
    throttle.pause(5)
    with throttle.slot():
        pass
    assert slept == [5]


def test_unavailable_requests():
    assert services_module.is_unavailable(urllib.error.HTTPError("", 429, "", {}, None))
    assert services_module.is_unavailable(urllib.error.URLError(ConnectionRefusedError()))
    assert not services_module.is_unavailable(urllib.error.HTTPError("", 500, "", {}, None))
    assert not services_module.is_unavailable(TimeoutError("read timed out"))
    assert not services_module.is_unavailable(urllib.error.URLError(TimeoutError()))


def test_agent_settings(monkeypatch):
    from bench.common import agent_config
    from eval_config import AgentConfig

    base = AgentConfig(model="base", base_url="http://base")
    assert agent_config(base, None) is base
    monkeypatch.setenv("AGENT_LLM_BASE_URL_2", "http://two")
    monkeypatch.delenv("AGENT_LLM_MODEL_2", raising=False)
    two = agent_config(base, 2)
    assert two.base_url == "http://two" and two.model is None
    monkeypatch.delenv("AGENT_LLM_BASE_URL_7", raising=False)
    monkeypatch.delenv("AGENT_LLM_MODEL_7", raising=False)
    with pytest.raises(SystemExit, match="Agent 7 is not configured"):
        agent_config(base, 7)
