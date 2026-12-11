"""Offline agent and Responses protocol tests; no real credentials or network."""
import asyncio
import json
from collections import deque

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.embodiment_router.agent_core import AdapterError, DisabledAdapter
from backend.embodiment_router.agent_models import AgentStatus, ModelAction, ModelFinal, ModelToolCall
from backend.embodiment_router.main import create_app
from backend.embodiment_router.openai_adapter import LLMSettings, OpenAIResponsesAdapter, RESPONSES_URL
from backend.embodiment_router.storage import Repository


class FakeAdapter:
    def __init__(self, actions):
        self.actions = deque(actions)
        self.messages = []

    async def status(self):
        return AgentStatus(provider="openai_responses", enabled=True, available=True,
                           model="test-model", billing_mode="api", reason="test only")

    async def next_action(self, messages, *, timeout_s, allow_tools):
        self.messages.append((list(messages), allow_tools))
        action = self.actions.popleft()
        if isinstance(action, Exception):
            raise action
        return action


def tool(name, **arguments):
    return ModelAction(kind="tool", tool=ModelToolCall(name=name, arguments=arguments))


def final(status="planned", summary="Done", question=None, *, reason=None):
    return ModelAction(kind="final", final=ModelFinal(
        status=status, summary=summary, question=question, reason=reason,
    ))


def run_agent(tmp_path, adapter, *, prompt="Pass through low passage", budget=600):
    path = tmp_path / "agent.rl"
    with TestClient(create_app(path, agent_adapter=adapter)) as client:
        status = client.get("/api/agent/status")
        assert status.status_code == 200
        response = client.post("/api/agent/plan", json={"prompt": prompt, "budget": budget})
        assert response.status_code == 200, response.text
        result = response.json()
        assert client.get(f"/api/agent/runs/{result['id']}").json() == result
        return result, path


def test_disabled_does_not_call_provider_and_audits(tmp_path):
    result, path = run_agent(tmp_path, DisabledAdapter())
    assert result["status"] == "failed"
    assert result["error_code"] == "provider_disabled"
    assert result["tool_calls"] == []
    with Repository(path).connection() as conn:
        assert Repository.load_agent_run(conn, result["id"])["status"] == "failed"


@pytest.mark.parametrize("requested,effective", [(550, 550), (10000, 600), (None, 600)])
def test_graph_tools_budget_cap_and_audit_link(tmp_path, requested, effective):
    adapter = FakeAdapter([
        tool("query_hardware", task_id="low_passage"),
        tool("plan_configuration", task_id="low_passage", overrides={}, requested_budget=requested),
        final(summary="The graph and validator selected a robot"),
    ])
    result, path = run_agent(tmp_path, adapter)
    assert result["status"] == "planned"
    assert result["plan"]["status"] == "feasible"
    assert result["interpretation"]["task_id"] == "low_passage"
    budget_check = next(x for x in result["plan"]["validation"]["checks"] if x["code"] == "budget")
    assert budget_check["limit"] == effective
    assert [x["name"] for x in result["tool_calls"]] == ["query_hardware", "plan_configuration"]
    assert all(x["status"] == "completed" for x in result["tool_calls"])
    assert "Hard budget cap" in adapter.messages[0][0][0]["content"]
    assert adapter.messages[-1][1] is False  # final model turn has no tools
    with Repository(path).connection() as conn:
        link = conn.execute("MATCH (:AgentRun {id:$id})-[:GENERATED_PLAN]->(p:Plan) RETURN p.id AS id",
                            {"id": result["id"]}).single()
        assert link["id"] == result["plan"]["id"]


@pytest.mark.parametrize("model_status", ["planned", "unsupported"])
def test_supported_task_with_insufficient_budget_reports_infeasible(tmp_path, model_status):
    # Fix the model's actions so this tests server semantics, not language accuracy.
    adapter = FakeAdapter([
        tool("query_hardware", task_id="low_passage"),
        tool("plan_configuration", task_id="low_passage",
             overrides={"max_height_m": 0.7}, requested_budget=None),
        final(model_status, "構成の探索は完了しましたが、予算内の構成はありません。",
              reason="constraints_infeasible"),
    ])
    result, path = run_agent(
        tmp_path, adapter,
        prompt="高さ70センチの通路を通れるロボットを選んでください。予算の上限は100です。",
        budget=100,
    )

    # Establish a supported, fully specified task whose only blocker is budget.
    assert result["interpretation"]["task_id"] == "low_passage"
    assert [call["name"] for call in result["tool_calls"]] == [
        "query_hardware", "plan_configuration",
    ]
    assert all(call["status"] == "completed" for call in result["tool_calls"])
    assert result["error_code"] is None
    assert result["question"] is None
    plan = result["plan"]
    assert plan is not None
    assert plan["status"] == "infeasible"
    assert plan["configuration"] is None
    assert plan["validation"]["valid"] is False
    failed_checks = [check for check in plan["validation"]["checks"] if not check["passed"]]
    assert [check["code"] for check in failed_checks] == ["budget"]
    assert failed_checks[0]["limit"] == 100
    assert failed_checks[0]["actual"] > failed_checks[0]["limit"]

    # Planning must not execute anything, and an explicit execution must be rejected.
    with Repository(path).connection() as conn:
        assert conn.execute("MATCH (r:Run) RETURN count(r) AS n").single()["n"] == 0
    with TestClient(create_app(path, agent_adapter=DisabledAdapter())) as client:
        response = client.post("/api/execute", json={"plan_id": plan["id"]})
    assert response.status_code == 409, response.text
    with Repository(path).connection() as conn:
        assert conn.execute("MATCH (r:Run) RETURN count(r) AS n").single()["n"] == 0

    # New public contract: a completed search with no feasible assembly is explicit.
    # Keep this last so the red test first verifies the cause and execution boundary.
    assert result["status"] == "infeasible", (
        "Supported task has no budget-feasible configuration; the public outcome "
        f"must not inherit the model's {model_status!r} label."
    )


@pytest.mark.parametrize("make_plan,budget,ending", [
    pytest.param(True, 100, final("unsupported"), id="missing-reason"),
    pytest.param(False, 100, final("unsupported", reason="constraints_infeasible"),
                 id="missing-plan"),
    pytest.param(True, 600, final("unsupported", reason="constraints_infeasible"),
                 id="feasible-plan-contradicts-reason"),
    pytest.param(True, 100, final("needs_clarification", "Need height", "How high?",
                                 reason="constraints_infeasible"),
                 id="clarification-wins-over-conflicting-reason"),
    pytest.param(True, 100, final("unsupported", "Need height", "How high?",
                                 reason="constraints_infeasible"),
                 id="question-prevents-correction"),
])
def test_infeasible_correction_requires_unambiguous_evidence(tmp_path, make_plan, budget, ending):
    actions = [
        tool("query_hardware", task_id="low_passage"),
        tool("plan_configuration", task_id="low_passage", overrides={}, requested_budget=None),
    ] if make_plan else []
    result, path = run_agent(tmp_path, FakeAdapter([*actions, ending]), budget=budget)
    if make_plan:
        assert result["plan"]["status"] == ("infeasible" if budget == 100 else "feasible")
    else:
        assert result["plan"] is None
    assert result["status"] == ending.final.status
    assert result["summary"] == ending.final.summary
    assert result["error_code"] is None
    if ending.final.status == "needs_clarification":
        assert result["question"] == "How high?"
    with Repository(path).connection() as conn:
        assert conn.execute("MATCH (r:Run) RETURN count(r) AS n").single()["n"] == 0


def test_tool_allowlist_and_order_fail_closed(tmp_path):
    for action, code in [
        (tool("execute", plan_id="anything"), "tool_not_allowed"),
        (tool("plan_configuration", task_id="low_passage", overrides={}, requested_budget=None), "tool_order"),
    ]:
        result, _ = run_agent(tmp_path, FakeAdapter([action]))
        assert result["status"] == "failed" and result["error_code"] == code
        assert result["tool_calls"][0]["status"] == "failed"
        assert result["plan"] is None


def test_task_change_and_malformed_arguments_fail(tmp_path):
    for second, code in [
        (tool("plan_configuration", task_id="carry_item", overrides={}, requested_budget=None), "tool_order"),
        (tool("plan_configuration", task_id="low_passage", overrides={"payload_kg": -1}, requested_budget=None), "invalid_tool_arguments"),
    ]:
        adapter = FakeAdapter([tool("query_hardware", task_id="low_passage"), second])
        result, _ = run_agent(tmp_path, adapter)
        assert result["status"] == "failed" and result["error_code"] == code


def test_clarification_unsupported_missing_plan_and_provider_error(tmp_path):
    cases = [
        ([final("needs_clarification", "Need a shelf height", "How high is the shelf?")], "needs_clarification", None),
        ([final("unsupported", "Task is outside the catalog")], "unsupported", None),
        ([final("planned", "I found a robot")], "failed", "missing_plan"),
        ([AdapterError("provider_rate_limit", "Rate limit reached")], "failed", "provider_rate_limit"),
    ]
    for actions, expected_status, code in cases:
        result, _ = run_agent(tmp_path, FakeAdapter(actions))
        assert result["status"] == expected_status
        assert result["error_code"] == code
        assert result["plan"] is None
    result, _ = run_agent(tmp_path, FakeAdapter([final("needs_clarification", "Need height", "How high?")]))
    assert result["question"] == "How high?"


def test_model_timeout_is_bounded(tmp_path, monkeypatch):
    from backend.embodiment_router import agent_core
    monkeypatch.setattr(agent_core, "MODEL_CALL_TIMEOUT_S", 0.01)

    class SlowAdapter(FakeAdapter):
        async def next_action(self, messages, *, timeout_s, allow_tools):
            await asyncio.sleep(1)
            return final()

    result, _ = run_agent(tmp_path, SlowAdapter([]))
    assert result["status"] == "failed" and result["error_code"] == "model_timeout"


def test_openai_responses_native_call_contract_and_request_isolation():
    seen = []

    def handler(request: httpx.Request):
        assert str(request.url) == RESPONSES_URL
        assert request.headers["authorization"] == "Bearer fake-test-key"
        body = json.loads(request.content)
        assert body["store"] is False
        assert body["parallel_tool_calls"] is False
        assert body["max_output_tokens"] == 1200
        assert body["reasoning"] == {"effort": "none"}
        assert body["text"]["format"]["type"] == "json_schema"
        schema = body["text"]["format"]["schema"]
        assert "reason" in schema["required"]
        assert "out_of_scope" in schema["properties"]["reason"]["enum"]
        seen.append(body)
        prompt = next(x["content"] for x in body["input"] if x.get("role") == "user")
        call_id = "call_a" if prompt == "alpha" else "call_b"
        if body["tool_choice"] == "auto":
            output = [{"type": "function_call", "id": "fc_" + call_id,
                       "call_id": call_id, "name": "query_hardware",
                       "arguments": '{"task_id":"low_passage"}', "status": "completed"}]
        else:
            assert any(x.get("type") == "function_call_output" and x["call_id"] == call_id
                       for x in body["input"])
            assert all(x.get("call_id") != ("call_b" if call_id == "call_a" else "call_a")
                       for x in body["input"])
            output = [{"type": "message", "content": [{"type": "output_text", "text":
                        '{"status":"unsupported","summary":"No match","question":null,'
                        '"reason":"out_of_scope"}'}]}]
        return httpx.Response(200, json={"status": "completed", "model": "gpt-5.4-mini",
                                         "usage": {"input_tokens": 10, "output_tokens": 5, "total_tokens": 15},
                                         "output": output})

    adapter = OpenAIResponsesAdapter(LLMSettings(provider="openai_responses", model="gpt-5.4-mini",
                                                  allow_paid=True, api_key="fake-test-key"),
                                     transport=httpx.MockTransport(handler))

    async def one(prompt):
        messages = [{"role": "system", "content": "test"}, {"role": "user", "content": prompt}]
        first = await adapter.next_action(messages, timeout_s=5, allow_tools=True)
        assert first.tool.call_id in {"call_a", "call_b"}
        messages.append({"role": "response_items", "items": first.history_items})
        messages.append({"role": "tool", "name": first.tool.name, "call_id": first.tool.call_id,
                         "content": '{"ok":true}'})
        second = await adapter.next_action(messages, timeout_s=5, allow_tools=False)
        assert second.final.status == "unsupported"
        assert second.final.reason == "out_of_scope"
        assert second.usage["total_tokens"] == 15

    async def both():
        await asyncio.gather(one("alpha"), one("beta"))

    asyncio.run(both())
    assert len(seen) == 4


def test_openai_adapter_disabled_gate_never_uses_transport():
    called = False

    def handler(_request):
        nonlocal called
        called = True
        return httpx.Response(200, json={})

    adapter = OpenAIResponsesAdapter(LLMSettings(provider="openai_responses", allow_paid=False,
                                                  api_key="fake-test-key"),
                                     transport=httpx.MockTransport(handler))

    async def check():
        assert not (await adapter.status()).available
        with pytest.raises(AdapterError) as error:
            await adapter.next_action([], timeout_s=1, allow_tools=True)
        assert error.value.code == "provider_unavailable"

    asyncio.run(check())
    assert not called


@pytest.mark.parametrize("malformed", [[], 3, {"status": "completed", "output": ["bad"]},
                                      {"status": "completed", "output": [{"type": "message", "content": ["bad"]}] }])
def test_openai_malformed_response_is_explicit(malformed):
    def handler(_request):
        return httpx.Response(200, json=malformed)

    adapter = OpenAIResponsesAdapter(LLMSettings(provider="openai_responses", allow_paid=True,
                                                  api_key="fake-test-key"),
                                     transport=httpx.MockTransport(handler))

    async def check():
        with pytest.raises(AdapterError) as error:
            await adapter.next_action([{"role": "user", "content": "test"}], timeout_s=1,
                                      allow_tools=True)
        assert error.value.code in {"malformed_model_output", "incomplete_model_response"}

    asyncio.run(check())


def test_settings_read_only_target_project_and_environment_override(tmp_path, monkeypatch):
    from backend.embodiment_router.openai_adapter import load_settings
    (tmp_path / ".env").write_text("EMBODIMENT_LLM_PROVIDER=openai_responses\n"
                                   "EMBODIMENT_ALLOW_PAID_LLM=0\nOPENAI_API_KEY=fake-file-key\n")
    monkeypatch.setenv("EMBODIMENT_ALLOW_PAID_LLM", "1")
    settings = load_settings(tmp_path)
    assert settings.provider == "openai_responses"
    assert settings.allow_paid is True
    assert settings.api_key == "fake-file-key"
    assert "fake-file-key" not in repr(settings)


@pytest.mark.parametrize("budget,model_status,reason,plan_status,expected", [
    (550, "planned", None, "feasible", "planned"),
    (100, "unsupported", "constraints_infeasible", "infeasible", "infeasible"),
])
def test_full_responses_agent_loop_uses_real_relate_and_call_ids(
    tmp_path, budget, model_status, reason, plan_status, expected,
):
    seen = []

    def handler(request):
        body = json.loads(request.content)
        seen.append(body)
        prior = [x for x in body["input"] if x.get("type") == "function_call_output"]
        if not prior:
            output = [{"type": "function_call", "id": "fc_query", "call_id": "call_query",
                       "name": "query_hardware", "arguments": '{"task_id":"low_passage"}'}]
        elif len(prior) == 1:
            assert prior[0]["call_id"] == "call_query"
            assert "providers" in json.loads(prior[0]["output"])
            output = [{"type": "function_call", "id": "fc_plan", "call_id": "call_plan",
                       "name": "plan_configuration",
                       "arguments": '{"task_id":"low_passage","overrides":{"min_camera_height_m":null,"payload_kg":null,"max_height_m":null},"requested_budget":550}'}]
        else:
            assert [x["call_id"] for x in prior] == ["call_query", "call_plan"]
            planned = json.loads(prior[1]["output"])
            assert planned["effective_budget"] == budget
            assert planned["plan"]["status"] == plan_status
            output = [{"type": "message", "content": [{"type": "output_text", "text":
                        json.dumps({"status": model_status, "reason": reason,
                                    "summary": "Graph search completed", "question": None})}]}]
        return httpx.Response(200, json={"status": "completed", "model": "gpt-5.4-mini",
                                         "usage": {"input_tokens": 20, "output_tokens": 10, "total_tokens": 30},
                                         "output": output})

    adapter = OpenAIResponsesAdapter(LLMSettings(provider="openai_responses", allow_paid=True,
                                                  api_key="fake-test-key"),
                                     transport=httpx.MockTransport(handler))
    result, path = run_agent(tmp_path, adapter, budget=budget)
    assert len(seen) == 3
    assert result["status"] == expected
    assert result["usage"] == {"input_tokens": 60, "output_tokens": 30, "total_tokens": 90}
    assert next(x["limit"] for x in result["plan"]["validation"]["checks"] if x["code"] == "budget") == budget
    with Repository(path).connection() as conn:
        assert Repository.load_agent_run(conn, result["id"])["plan"]["id"] == result["plan"]["id"]
        assert conn.execute("MATCH (:AgentRun {id:$id})-[:GENERATED_PLAN]->(p:Plan) RETURN count(p) AS n",
                            {"id": result["id"]}).single()["n"] == 1


@pytest.mark.parametrize("response,expected", [
    (httpx.Response(401, text="secret-like upstream body"), "provider_auth"),
    (httpx.Response(429, text="secret-like upstream body"), "provider_rate_limit"),
    (httpx.Response(200, json={"status": "completed", "output": [
        {"type": "message", "content": [{"type": "refusal", "refusal": "secret-like upstream body"}]}]}),
     "model_refusal"),
    (httpx.Response(200, json={"status": "incomplete", "output": []}), "incomplete_model_response"),
    (httpx.Response(200, content=b"x" * (64 * 1024 + 1)), "model_output_too_large"),
])
def test_provider_failures_are_audited_without_retry_or_body_leak(tmp_path, response, expected):
    count = 0

    def handler(_request):
        nonlocal count
        count += 1
        return response

    adapter = OpenAIResponsesAdapter(LLMSettings(provider="openai_responses", allow_paid=True,
                                                  api_key="fake-test-key"),
                                     transport=httpx.MockTransport(handler))
    result, _ = run_agent(tmp_path, adapter)
    assert count == 1
    assert result["status"] == "failed" and result["error_code"] == expected
    assert result["usage"] is None
    assert "secret-like" not in json.dumps(result)
    assert "fake-test-key" not in json.dumps(result)


def test_four_queries_end_in_turn_limit_without_planning_or_execution(tmp_path):
    adapter = FakeAdapter([tool("query_hardware", task_id="low_passage") for _ in range(4)])
    result, path = run_agent(tmp_path, adapter)
    assert result["status"] == "failed" and result["error_code"] == "turn_limit"
    assert len(result["tool_calls"]) == 4 and result["plan"] is None
    with Repository(path).connection() as conn:
        assert conn.execute("MATCH (r:Run) RETURN count(r) AS n").single()["n"] == 0
        assert conn.execute("MATCH (p:Plan) RETURN count(p) AS n").single()["n"] == 0


@pytest.mark.parametrize("budget,plan_status", [(900, "feasible"), (100, "infeasible")])
@pytest.mark.parametrize("prompt,ending,expected,question", [
    ("ドローンで飛行して金属を溶接してください。",
     final("unsupported", "予算を増やしても、飛行と溶接は対応範囲外です。", reason="out_of_scope"),
     "unsupported", None),
    ("棚を点検したいですが、高さはまだ測っていないので、何メートルまで上げるか分かりません。",
     final("needs_clarification", "点検する高さの確認が必要です。", "棚の高さは何メートルですか？",
           reason="missing_information"),
     "needs_clarification", "棚の高さは何メートルですか？"),
])
def test_plan_exists_but_final_does_not_authorize_activation(
    tmp_path, budget, plan_status, prompt, ending, expected, question,
):
    # Deliberately simulate premature planning of a catalog task. A Plan alone
    # proves neither support for the user's actual goal nor complete requirements.
    adapter = FakeAdapter([
        tool("query_hardware", task_id="shelf_inspection"),
        tool("plan_configuration", task_id="shelf_inspection", overrides={}, requested_budget=None),
        ending,
    ])
    result, path = run_agent(tmp_path, adapter, prompt=prompt, budget=budget)
    assert result["plan"] is not None  # Persisted for audit, not activated in UI.
    assert result["plan"]["status"] == plan_status
    assert all(call["status"] == "completed" for call in result["tool_calls"])
    assert result["error_code"] is None
    if plan_status == "infeasible":
        failed_checks = [check for check in result["plan"]["validation"]["checks"]
                         if not check["passed"]]
        assert [check["code"] for check in failed_checks] == ["budget"]
        assert failed_checks[0]["limit"] == budget
        assert failed_checks[0]["actual"] > budget
    assert result["status"] == expected
    assert result["question"] == question
    assert result["summary"] == ending.final.summary
    with Repository(path).connection() as conn:
        assert Repository.load_agent_run(conn, result["id"])["status"] == expected
        assert conn.execute("MATCH (r:Run) RETURN count(r) AS n").single()["n"] == 0
