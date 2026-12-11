"""Phase 4 graph-backed fault contexts, lineage, gates, and offline evaluation."""
import pytest
import relate
from fastapi.testclient import TestClient

from backend.embodiment_router.agent_core import DisabledAdapter
from backend.embodiment_router.main import create_app
from backend.embodiment_router.storage import Repository


@pytest.fixture
def system(tmp_path):
    path = tmp_path / "phase4.rl"
    with TestClient(create_app(path, agent_adapter=DisabledAdapter())) as api:
        yield api, path


def plan(api, task_id="shelf_inspection", budget=900):
    response = api.post("/api/plan", json={"task_id": task_id, "budget": budget})
    assert response.status_code == 200, response.text
    return response.json()


def context(api, source, engine="discrete", scenario="nominal"):
    response = api.post("/api/contexts", json={"plan_id": source["id"],
                                              "engine": engine, "scenario": scenario})
    assert response.status_code == 200, response.text
    return response.json()


def change(api, ctx, budget, unavailable=(), scenario="nominal"):
    response = api.post(f"/api/contexts/{ctx['id']}/changes", json={
        "expected_revision": ctx["revision"], "budget": budget,
        "unavailable_module_ids": list(unavailable), "scenario": scenario})
    assert response.status_code == 200, response.text
    return response.json()


def replan(api, source, ctx, strategy="search", failed_run_id=None):
    response = api.post("/api/replan", json={"plan_id": source["id"],
                                            "expected_revision": ctx["revision"],
                                            "strategy": strategy, "failed_run_id": failed_run_id})
    assert response.status_code == 200, response.text
    return response.json()


def count(path, label):
    conn = relate.connect(str(path))
    try:
        return conn.execute(f"MATCH (n:{label}) RETURN count(n) AS count").single()["count"]
    finally:
        conn.close()


def count_edges(path):
    conn = relate.connect(str(path))
    try:
        return conn.execute("MATCH ()-[r]->() RETURN count(r) AS count").single()["count"]
    finally:
        conn.close()


def test_versioned_context_replanning_and_execution_gate(system):
    api, path = system
    original = plan(api)
    created = context(api, original)
    ctx, bound = created["context"], created["plan"]
    assert ctx["budget"] == 900
    assert bound["context_id"] == ctx["id"] and bound["context_revision"] == 1
    assert api.post("/api/contexts", json={"plan_id": original["id"]}).status_code == 409
    assert api.get(f"/api/contexts/{ctx['id']}").json() == ctx
    updated = change(api, ctx, 900, ["camera_usb"])
    assert updated["revision"] == 2
    assert api.post("/api/execute", json={"plan_id": original["id"]}).status_code == 409
    fixed = replan(api, bound, updated, "fixed_configuration")
    searched = replan(api, bound, updated)
    assert fixed["status"] == "infeasible" and fixed["plan"]["configuration"] is None
    assert fixed["plan"]["alternatives_evaluated"] == 0
    assert fixed["diff"]["retained_module_ids"] == sorted(bound["configuration"]["module_ids"])
    assert api.post("/api/execute", json={"plan_id": fixed["plan"]["id"]}).status_code == 409
    assert searched["status"] == "feasible"
    assert "camera_usb" in searched["diff"]["removed_module_ids"]
    assert any(mid.startswith("camera_") for mid in searched["diff"]["added_module_ids"])
    assert searched["plan"]["context_revision"] == 2
    run = api.post("/api/execute", json={"plan_id": searched["plan"]["id"]}).json()
    assert run["status"] == "succeeded"
    assert run["execution_snapshot"]["context_id"] == ctx["id"]
    assert run["execution_snapshot"]["context_revision"] == 2
    assert api.get(f"/api/replans/{searched['id']}").json() == searched
    reopened = Repository(path)
    reopened.seed()
    with reopened.connection() as conn:
        assert reopened.load_context(conn, ctx["id"])["revision"] == 2
        assert reopened.load_replan(conn, searched["id"])["status"] == "feasible"
        assert reopened.run_plan_id(conn, run["id"]) == searched["plan"]["id"]
        assert reopened.modules(conn)["camera_usb"]["available"]
    assert count(path, "ContextRevision") == 2


def test_context_budget_change_restore_and_revision_conflict(system):
    api, _ = system
    created = context(api, plan(api))
    ctx, source = created["context"], created["plan"]
    down = change(api, ctx, 750)
    assert api.post("/api/execute", json={"plan_id": source["id"]}).status_code == 409
    assert replan(api, source, down)["status"] == "infeasible"
    assert replan(api, source, down, "fixed_configuration")["status"] == "infeasible"
    restored = change(api, down, 900)
    assert restored["revision"] == 3
    assert replan(api, source, restored)["status"] == "feasible"
    assert replan(api, source, restored, "fixed_configuration")["status"] == "feasible"
    assert api.post(f"/api/contexts/{ctx['id']}/changes", json={
        "expected_revision": 1, "budget": 900, "unavailable_module_ids": [],
        "scenario": "nominal"}).status_code == 409
    assert api.post("/api/replan", json={"plan_id": source["id"],
                                            "expected_revision": 2}).status_code == 409


def test_context_input_bounds_and_mismatched_execution(system):
    api, _ = system
    source = plan(api)
    assert api.post("/api/contexts", json={"plan_id": source["id"],
                                            "engine": "discrete", "scenario": "blocked_path"}).status_code == 422
    created = context(api, source, "mujoco", "nominal")
    ctx, bound = created["context"], created["plan"]
    for ids in (["camera_usb", "camera_usb"], ["missing"], [""], ["x" * 101]):
        assert api.post(f"/api/contexts/{ctx['id']}/changes", json={
            "expected_revision": 1, "budget": 900, "unavailable_module_ids": ids,
            "scenario": "nominal"}).status_code == 422
    for budget in (-1, "NaN", "Infinity"):
        assert api.post(f"/api/contexts/{ctx['id']}/changes", json={
            "expected_revision": 1, "budget": budget, "unavailable_module_ids": [],
            "scenario": "nominal"}).status_code == 422
    assert api.post("/api/execute", json={"plan_id": bound["id"],
                                             "engine": "discrete"}).status_code == 409
    assert api.post("/api/execute", json={"plan_id": bound["id"],
                                             "engine": "mujoco", "scenario": "blocked_path"}).status_code == 409


def test_failed_run_lineage_and_blocked_path_remains_failure(system):
    api, _ = system
    source = plan(api, "low_passage", 600)
    created = context(api, source, "mujoco", "blocked_path")
    ctx, bound = created["context"], created["plan"]
    failed = api.post("/api/execute", json={"plan_id": bound["id"],
                                               "engine": "mujoco", "scenario": "blocked_path"}).json()
    assert failed["status"] == "failed" and failed["metrics"]["max_obstacle_force_n"] > 0
    result = replan(api, bound, ctx, failed_run_id=failed["id"])
    assert result["source_run_id"] == failed["id"]
    retry = api.post("/api/execute", json={"plan_id": result["plan"]["id"],
                                              "engine": "mujoco", "scenario": "blocked_path"}).json()
    assert retry["status"] == "failed" and retry["predicates"]["obstacle_clear"] is False
    other = plan(api, "carry_item", 1000)
    other_run = api.post("/api/execute", json={"plan_id": other["id"]}).json()
    assert other_run["status"] == "succeeded"
    assert api.post("/api/replan", json={"plan_id": bound["id"],
                                            "expected_revision": 1,
                                            "failed_run_id": other_run["id"]}).status_code == 409
    second = context(api, plan(api, "low_passage", 600), "mujoco", "blocked_path")
    second_run = api.post("/api/execute", json={"plan_id": second["plan"]["id"],
                                                    "engine": "mujoco", "scenario": "blocked_path"}).json()
    assert second_run["status"] == "failed"
    assert api.post("/api/replan", json={"plan_id": bound["id"],
                                            "expected_revision": 1,
                                            "failed_run_id": second_run["id"]}).status_code == 409


def test_replan_transaction_rolls_back_inserted_plan(system, monkeypatch):
    api, path = system
    created = context(api, plan(api))
    ctx, source = created["context"], created["plan"]
    before = {label: count(path, label) for label in ("Plan", "Configuration", "Replan")}
    edges_before = count_edges(path)
    original_insert = Repository._insert_plan

    def fail_after_plan(conn, value, task_id):
        original_insert(conn, value, task_id)
        raise RuntimeError("injected failure after plan insert")

    monkeypatch.setattr(Repository, "_insert_plan", staticmethod(fail_after_plan))
    with pytest.raises(RuntimeError, match="injected failure"):
        api.post("/api/replan", json={"plan_id": source["id"],
                                        "expected_revision": ctx["revision"]})
    assert {label: count(path, label) for label in before} == before
    assert count_edges(path) == edges_before


def test_evaluation_18_rows_isolated_persisted_and_no_llm(system):
    api, path = system
    response = api.post("/api/evaluations", json={"suite_id": "phase4-v1"})
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["status"] == "completed" and len(result["rows"]) == 18
    assert result["llm_requests"] == 0 and len(result["excluded"]) == 1
    assert result["excluded"][0]["case_id"] == "blocked_path"
    assert all(row["plan_feasible"] == (row["candidate_plan"]["status"] == "feasible")
               for row in result["rows"])
    assert all(row["gate_blocked"] and not row["execution_attempted"] and row["run"] is None
               for row in result["rows"] if not row["plan_feasible"])
    assert all(row["module_churn"] is None for row in result["rows"] if not row["plan_feasible"])
    assert all(row["run"]["status"] == "failed" for row in result["rows"]
               if row["case_id"] == "blocked_path")
    assert result["metrics"]["replanning.search.recovery"]["denominator"] == 3
    assert result["metrics"]["replanning.search.recovery"]["numerator"] == 3
    assert result["metrics"]["replanning.fixed_configuration.recovery"]["numerator"] == 2
    assert result["metrics"]["suite_coverage"]["value"] == 1
    replanning_rows = [row for row in result["rows"] if row["category"] == "replanning"]
    assert all(row["engine"] == "mujoco" and row["replan"] is not None
               for row in replanning_rows)
    assert all(row["source_plan"]["task"]["min_camera_height_m"] == 1.5
               and row["candidate_plan"]["task"]["min_camera_height_m"] == 1.5
               for row in replanning_rows if row["case_id"] != "blocked_path")
    assert all(row["run"]["engine"] == "mujoco" for row in replanning_rows if row["run"])
    assert all(row["source_run"] and row["source_run"]["status"] == "failed"
               and row["replan"]["source_run_id"] == row["source_run"]["id"]
               for row in replanning_rows if row["case_id"] == "blocked_path")
    assert api.get(f"/api/evaluations/{result['id']}").json() == result
    assert count(path, "Plan") == 0 and count(path, "Run") == 0
    assert count(path, "Evaluation") == 1


def test_evaluation_busy_and_time_limit_are_explicit(system, monkeypatch):
    from backend.embodiment_router import evaluation

    api, path = system
    assert evaluation._EVALUATION_SLOT.acquire(blocking=False)
    try:
        assert api.post("/api/evaluations", json={"suite_id": "phase4-v1"}).status_code == 503
    finally:
        evaluation._EVALUATION_SLOT.release()
    assert count(path, "Evaluation") == 0
    monkeypatch.setattr(evaluation, "MAX_EVALUATION_SECONDS", 0)
    result = api.post("/api/evaluations", json={"suite_id": "phase4-v1"}).json()
    assert result["status"] == "partial" and result["rows"] == []
    assert result["metrics"]["replanning.search.recovery"]["denominator"] == 3
    assert result["metrics"]["replanning.search.recovery"]["value"] is None
    assert result["metrics"]["replanning.search.recovery_coverage"]["value"] == 0
    assert result["metrics"]["suite_coverage"]["value"] == 0
    assert api.get(f"/api/evaluations/{result['id']}").json() == result
