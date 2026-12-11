"""Actual Relate decision-edge snapshots and candidate-level failure evidence."""
import relate
from fastapi.testclient import TestClient

from backend.embodiment_router.agent_core import DisabledAdapter
from backend.embodiment_router.main import create_app


def edges(evidence, relation):
    return {(edge["source"], edge["target"]) for edge in evidence["edges"]
            if edge["relation"] == relation}


def test_plan_run_and_manual_validation_record_actual_graph_facts(tmp_path):
    path = tmp_path / "evidence.rl"
    with TestClient(create_app(path, agent_adapter=DisabledAdapter())) as api:
        plan = api.post("/api/plan", json={"task_id": "shelf_inspection", "budget": 900}).json()
        assert plan["status"] == "feasible"
        assert plan["rejected_candidate"] is None
        facts = plan["decision_evidence"]
        assert facts["task_goal_source"] == "effective_task_snapshot"
        assert facts["hardware_source"] == "current_relate_graph"
        assert facts["profile"]["id"] == plan["configuration"]["profile_id"]
        assert facts["profile"]["version"] == plan["configuration"]["profile_version"]
        assert {edge["target"] for edge in facts["current_task_requirement_edges"]} == {
            "mobility", "vision", "elevated_vision"}
        assert ("camera_usb", "vision") in edges(facts, "PROVIDES")
        assert ("camera_usb", "ground_mobile") in edges(facts, "IN_PROFILE")
        assert ("camera_usb", "usb") in edges(facts, "REQUIRES_INTERFACE")

        # A saved task goal remains approved, but removed graph edges are not invented in
        # the execution-time evidence as current Task requirements.
        conn = relate.connect(str(path))
        try:
            conn.execute("MATCH (t:Task {id:'shelf_inspection'})-[r:REQUIRES]->"
                         "(:Capability {id:'elevated_vision'}) DELETE r")
        finally:
            conn.close()
        run_response = api.post("/api/execute", json={"plan_id": plan["id"]})
        assert run_response.status_code == 200, run_response.text
        run = run_response.json()
        snapshot = run["execution_snapshot"]
        assert snapshot["validation"]["valid"]
        assert snapshot["decision_evidence"]["task_goal_source"] == "saved_plan_snapshot"
        assert "elevated_vision" in snapshot["task"]["required_capabilities"]
        assert "elevated_vision" not in {edge["target"] for edge in
                                           snapshot["decision_evidence"]["current_task_requirement_edges"]}
        assert api.get(f"/api/runs/{run['id']}").json() == run

        conn = relate.connect(str(path))
        try:
            conn.execute("MATCH (m:Module {id:'controller_basic'})-[r:EXPOSES]->"
                         "(:Interface {id:'usb'}) DELETE r")
        finally:
            conn.close()
        manual = api.post("/api/validate", json={"task_id": "shelf_inspection", "budget": 900,
                                                 "module_ids": plan["configuration"]["module_ids"],
                                                 "profile_id": "ground_mobile"}).json()
        assert not manual["validation"]["valid"]
        assert any(c["code"] == "interfaces" and not c["passed"]
                   for c in manual["validation"]["checks"])
        assert ("controller_basic", "usb") not in edges(manual["decision_evidence"], "EXPOSES")
        assert api.get(f"/api/runs/{run['id']}").json() == run


def test_infeasible_plan_records_one_rejected_candidate_not_a_global_cause(tmp_path):
    with TestClient(create_app(tmp_path / "budget.rl", agent_adapter=DisabledAdapter())) as api:
        plan = api.post("/api/plan", json={"task_id": "low_passage", "budget": 100}).json()
        assert plan["status"] == "infeasible" and plan["configuration"] is None
        rejected = plan["rejected_candidate"]
        assert rejected and rejected["module_ids"]
        assert rejected["total_cost"] > 100
        assert ("sensor_ir", "obstacle_detection") in edges(plan["decision_evidence"], "PROVIDES")
        assert api.post("/api/execute", json={"plan_id": plan["id"]}).status_code == 409


def test_fault_overlay_source_is_separate_from_current_graph(tmp_path):
    with TestClient(create_app(tmp_path / "overlay.rl", agent_adapter=DisabledAdapter())) as api:
        source = api.post("/api/plan", json={"task_id": "shelf_inspection", "budget": 900}).json()
        created = api.post("/api/contexts", json={"plan_id": source["id"],
                                                   "engine": "discrete", "scenario": "nominal"}).json()
        context = created["context"]
        changed = api.post(f"/api/contexts/{context['id']}/changes", json={
            "expected_revision": context["revision"], "budget": 900,
            "unavailable_module_ids": ["camera_usb"], "scenario": "nominal"}).json()
        replanned = api.post("/api/replan", json={
            "plan_id": source["id"], "expected_revision": changed["revision"],
            "strategy": "search"}).json()["plan"]
        overlay = replanned["decision_evidence"]["context_overlay"]
        assert overlay == {"context_id": context["id"], "revision": changed["revision"],
                           "unavailable_module_ids": ["camera_usb"]}
        run = api.post("/api/execute", json={"plan_id": replanned["id"]}).json()
        assert run["status"] == "succeeded"
        assert run["execution_snapshot"]["decision_evidence"]["context_overlay"] == overlay
