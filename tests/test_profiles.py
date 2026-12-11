"""Profile migration and graph membership behavior on disposable Relate stores."""
import json

import relate
from fastapi.testclient import TestClient

from backend.embodiment_router.agent_core import DisabledAdapter
from backend.embodiment_router.main import create_app
from backend.embodiment_router.storage import Repository
from backend.embodiment_router.models import PlanRequest
from backend.embodiment_router.service import PlanningService


def mutate(path, statement):
    conn = relate.connect(str(path))
    try:
        conn.execute(statement)
    finally:
        conn.close()


def test_v1_profile_migration_keeps_user_hardware_edits(tmp_path):
    path = tmp_path / "migrate.rl"
    repo = Repository(path)
    repo.seed()
    mutate(path, "MATCH (m:Module)-[r:IN_PROFILE]->(:AssemblyProfile) DELETE r")
    mutate(path, "MATCH (p:AssemblyProfile) DELETE p")
    mutate(path, "MATCH (s:SchemaVersion {id:'embodiment-router'}) SET s.version=1")
    mutate(path, "MATCH (m:Module {id:'camera_usb'})-[r:PROVIDES]->(:Capability {id:'vision'}) DELETE r")
    mutate(path, "MATCH (m:Module {id:'controller_basic'})-[r:EXPOSES]->(:Interface {id:'usb'}) DELETE r")
    mutate(path, "MATCH (m:Module {id:'camera_usb'}) SET m.cost=111")

    repo.seed()
    with repo.connection() as conn:
        assert conn.execute("MATCH (s:SchemaVersion {id:'embodiment-router'}) "
                            "RETURN s.version AS version").single()["version"] == 2
        profile, members = repo.profiles(conn)[0]
        assert (profile.id, profile.version, profile.validator_id) == (
            "ground_mobile", 1, "ground_mobile_v1")
        assert len(members) == 12
        assert repo.modules(conn)["camera_usb"]["cost"] == 111
        assert "vision" not in repo.module_capabilities(conn).get("camera_usb", set())
        assert "usb" not in repo.modules(conn)["controller_basic"]["interfaces"]
    mutate(path, "MATCH (m:Module {id:'camera_usb'})-[r:IN_PROFILE]->(:AssemblyProfile) DELETE r")
    repo.seed()
    with repo.connection() as conn:
        assert "camera_usb" not in repo.profiles(conn)[0][1]


def test_legacy_plan_without_profile_metadata_executes_after_migration(tmp_path):
    path = tmp_path / "legacy.rl"
    repo = Repository(path)
    repo.seed()
    plan = PlanningService(repo).plan(PlanRequest(task_id="low_passage", budget=600))
    with repo.connection() as conn:
        raw = repo.load_plan(conn, plan.id)
        raw.pop("profile_id")
        raw.pop("profile_version")
        raw["configuration"].pop("profile_id")
        raw["configuration"].pop("profile_version")
        conn.execute("MATCH (p:Plan {id:$id}) SET p.payload=$payload",
                     {"id": plan.id, "payload": json.dumps(raw)})
    mutate(path, "MATCH (m:Module)-[r:IN_PROFILE]->(:AssemblyProfile) DELETE r")
    mutate(path, "MATCH (p:AssemblyProfile) DELETE p")
    mutate(path, "MATCH (s:SchemaVersion {id:'embodiment-router'}) SET s.version=1")
    with TestClient(create_app(path, agent_adapter=DisabledAdapter())) as api:
        response = api.post("/api/execute", json={"plan_id": plan.id})
        assert response.status_code == 200, response.text
        assert response.json()["status"] == "succeeded"
        assert response.json()["execution_snapshot"]["configuration"]["profile_id"] == "ground_mobile"


def test_profile_membership_changes_search_and_blocks_old_plan(tmp_path):
    path = tmp_path / "members.rl"
    with TestClient(create_app(path, agent_adapter=DisabledAdapter())) as api:
        baseline = api.post("/api/plan", json={"task_id": "shelf_inspection", "budget": 900}).json()
        assert baseline["status"] == "feasible"
        assert baseline["profile_id"] == "ground_mobile"
        assert baseline["configuration"]["profile_version"] == 1
        assert "camera_usb" in baseline["configuration"]["module_ids"]
        mutate(path, "MATCH (m:Module {id:'camera_usb'})-[r:IN_PROFILE]->(:AssemblyProfile) DELETE r")
        replacement = api.post("/api/plan", json={"task_id": "shelf_inspection", "budget": 900}).json()
        assert replacement["status"] == "feasible"
        assert "camera_stereo" in replacement["configuration"]["module_ids"]
        assert "camera_usb" not in replacement["configuration"]["module_ids"]
        old = api.post("/api/execute", json={"plan_id": baseline["id"]})
        assert old.status_code == 409
        assert any(check["code"] == "profile_membership" and not check["passed"]
                   for check in old.json()["detail"]["validation"]["checks"])
        mutate(path, "MATCH (m:Module {id:'camera_stereo'})-[r:IN_PROFILE]->(:AssemblyProfile) DELETE r")
        impossible = api.post("/api/plan", json={"task_id": "shelf_inspection", "budget": 900}).json()
        assert impossible["status"] == "infeasible"
        assert impossible["configuration"] is None


def test_profile_manifest_is_trusted_and_versioned(tmp_path):
    path = tmp_path / "invalid.rl"
    with TestClient(create_app(path, agent_adapter=DisabledAdapter())) as api:
        assert api.post("/api/plan", json={"task_id": "low_passage", "budget": 600,
                                           "profile_id": "unknown"}).status_code == 404
        mutate(path, "MATCH (p:AssemblyProfile {id:'ground_mobile'}) SET p.validator_id='arbitrary_code'")
        response = api.post("/api/plan", json={"task_id": "low_passage", "budget": 600})
        assert response.status_code == 503
        assert "Invalid Relate AssemblyProfile manifest" in response.json()["detail"]
