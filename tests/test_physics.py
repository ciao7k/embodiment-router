"""Real MuJoCo execution and negative controls on disposable Relate stores."""
import pytest
import relate
from fastapi.testclient import TestClient

from backend.embodiment_router.agent_core import DisabledAdapter
from backend.embodiment_router.main import create_app
from backend.embodiment_router.models import Configuration, TaskSpec
from backend.embodiment_router.physics import build_model, simulate_physics


@pytest.fixture
def client(tmp_path):
    path = tmp_path / "physics.rl"
    with TestClient(create_app(path, agent_adapter=DisabledAdapter())) as api:
        yield api, path


def plan(api, task_id, budget, overrides=None):
    response = api.post("/api/plan", json={"task_id": task_id, "budget": budget,
                                           "overrides": overrides})
    assert response.status_code == 200, response.text
    value = response.json()
    assert value["status"] == "feasible"
    return value


def execute(api, plan_id, scenario="nominal"):
    response = api.post("/api/execute", json={"plan_id": plan_id, "engine": "mujoco",
                                            "scenario": scenario})
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.parametrize("task_id,budget,overrides", [
    ("shelf_inspection", 900, {"min_camera_height_m": 1.5}),
    ("carry_item", 1000, {"payload_kg": 3}),
    ("low_passage", 600, {"max_height_m": .7}),
])
def test_three_tasks_physical_success_and_persistence(client, task_id, budget, overrides):
    api, _ = client
    status = api.get("/api/simulation/status").json()
    assert status["default_engine"] == "mujoco"
    assert next(e for e in status["engines"] if e["id"] == "mujoco")["version"] == "4.0.1"
    planned = plan(api, task_id, budget, overrides)
    run = execute(api, planned["id"])
    assert run["status"] == "succeeded"
    assert run["engine"] == "mujoco" and run["engine_version"] == "4.0.1"
    assert run["model_revision"] == "warehouse-primitives-v1"
    assert all(run["predicates"].values())
    assert 0 < run["metrics"]["physics_steps"] <= 6000
    assert 0 < run["metrics"]["simulated_time_s"] <= 30
    assert len(run["frames"]) <= 400
    assert abs(run["frames"][-1]["x_m"] - planned["task"]["goal_distance_m"]) < .1
    assert api.get(f"/api/runs/{run['id']}").json() == run
    assert run["execution_snapshot"]["configuration"]["module_ids"] == planned["configuration"]["module_ids"]
    if task_id == "shelf_inspection":
        assert run["frames"][0]["camera_height_m"] < 1
        assert run["frames"][-1]["camera_height_m"] >= 1.5
        assert run["frames"][-1]["lift_extension_m"] > .8
        assert run["frames"][0]["robot_height_m"] < run["frames"][-1]["robot_height_m"]
    elif task_id == "carry_item":
        assert any(f["grasp_active"] and f["payload_kg"] == 3 and f["object_z_m"] > .15
                   for f in run["frames"])
        assert not run["frames"][-1]["grasp_active"]
        assert abs(run["frames"][-1]["object_x_m"] - planned["task"]["goal_distance_m"]) < .2
        assert abs(run["frames"][-1]["object_z_m"] - .08) < .02
    else:
        assert all(not f["obstacle_contact"] for f in run["frames"])
        assert max(f["robot_height_m"] for f in run["frames"]) <= .7


def test_blocked_path_contact_fails_from_physical_state(client):
    api, _ = client
    planned = plan(api, "low_passage", 600)
    run = execute(api, planned["id"], "blocked_path")
    assert run["status"] == "failed"
    assert run["metrics"]["max_obstacle_force_n"] > 0
    assert any(f["obstacle_contact"] for f in run["frames"])
    assert run["frames"][-1]["x_m"] < 2
    assert not run["predicates"]["reached_goal"]
    assert not run["predicates"]["obstacle_clear"]


def test_zero_drive_does_not_fake_success(client):
    api, _ = client
    planned = plan(api, "low_passage", 600)
    task = TaskSpec.model_validate(planned["task"])
    config = Configuration.model_validate(planned["configuration"])
    battery = next(m for m in config.modules if m["kind"] == "battery")
    run = simulate_physics(task, config, battery, drive_force_scale=0)
    assert run.status == "failed"
    assert not run.predicates["reached_goal"]
    assert run.metrics["final_x_m"] < .2
    assert run.metrics["physics_steps"] > 0


def test_zero_payload_is_travel_without_fabricated_grasp(client):
    api, _ = client
    planned = plan(api, "carry_item", 1000, {"payload_kg": 0})
    run = execute(api, planned["id"])
    assert run["status"] == "succeeded"
    assert all(f["object_x_m"] is None and not f["grasp_active"] for f in run["frames"])


def test_engine_selection_and_model_limits_are_explicit(client):
    api, path = client
    planned = plan(api, "low_passage", 600)
    for body, code in [
        ({"engine": "phantom"}, 422),
        ({"engine": "discrete", "scenario": "blocked_path"}, 422),
        ({"engine": "mujoco", "scenario": "missing"}, 422),
    ]:
        assert api.post("/api/execute", json={"plan_id": planned["id"], **body}).status_code == code
    conn = relate.connect(str(path))
    try:
        conn.execute("MATCH (t:Task {id:'low_passage'}) SET t.goal_distance_m=20")
    finally:
        conn.close()
    long_plan = plan(api, "low_passage", 600)
    response = api.post("/api/execute", json={"plan_id": long_plan["id"], "engine": "mujoco"})
    assert response.status_code == 422
    assert "goal distance" in response.json()["detail"]


def test_no_mujoco_dependency_is_503_not_fallback(client, monkeypatch):
    from backend.embodiment_router import physics
    api, _ = client
    planned = plan(api, "low_passage", 600)
    monkeypatch.setattr(physics, "mujoco", None)
    assert api.get("/api/simulation/status").json()["default_engine"] == "discrete"
    response = api.post("/api/execute", json={"plan_id": planned["id"], "engine": "mujoco"})
    assert response.status_code == 503


def test_execution_snapshot_reflects_changed_relate_mass(client):
    api, path = client
    planned = plan(api, "low_passage", 600)
    old_mass = planned["configuration"]["total_mass_kg"]
    conn = relate.connect(str(path))
    try:
        conn.execute("MATCH (m:Module {id:'base_compact'}) SET m.mass_kg=m.mass_kg+1")
    finally:
        conn.close()
    run = api.post("/api/execute", json={"plan_id": planned["id"], "engine": "discrete"}).json()
    assert run["status"] == "succeeded"
    assert run["execution_snapshot"]["configuration"]["total_mass_kg"] == old_mass + 1
    assert run["execution_snapshot"]["budget"] == 600
    assert planned["configuration"]["total_mass_kg"] == old_mass
    assert api.get(f"/api/runs/{run['id']}").json() == run


def test_scene_builder_exposes_real_renderer_model(client):
    api, _ = client
    planned = plan(api, "shelf_inspection", 900)
    model = build_model(TaskSpec.model_validate(planned["task"]),
                        Configuration.model_validate(planned["configuration"]))
    assert model.nq > 0
    assert model.geom("base_geom").id >= 0
    assert model.site("camera_optic").id >= 0


def test_legacy_run_payload_is_readable_with_discrete_defaults(client):
    from uuid import uuid4
    from backend.embodiment_router.storage import Repository

    api, path = client
    planned = plan(api, "low_passage", 600)
    old = {"id": str(uuid4()), "status": "succeeded", "frames": [
        {"step": 0, "x_m": 0, "y_m": 0, "robot_height_m": .59,
         "camera_height_m": 0, "payload_kg": 0, "phase": "start"}],
           "metrics": {"distance_m": 0, "goal_distance_m": 5, "steps": 0, "final_x_m": 0},
           "reason": "legacy fixture"}
    repo = Repository(path)
    with repo.connection() as conn:
        repo.save_run(conn, old, planned["id"])
    response = api.get(f"/api/runs/{old['id']}")
    assert response.status_code == 200
    loaded = response.json()
    assert loaded["engine"] == "discrete" and loaded["engine_version"] is None
    assert loaded["scenario"] == "nominal"
    assert loaded["frames"][0]["time_s"] is None
    assert loaded["frames"][0]["contact_count"] == 0


def test_wall_time_limit_and_busy_slot_never_fall_back(client, monkeypatch):
    from threading import BoundedSemaphore
    from backend.embodiment_router import physics
    from backend.embodiment_router.storage import Repository

    api, path = client
    planned = plan(api, "low_passage", 600)
    monkeypatch.setattr(physics, "MAX_WALL_SECONDS", 0)
    limited = execute(api, planned["id"])
    assert limited["status"] == "failed" and not limited["predicates"]["limits_safe"]
    assert limited["engine"] == "mujoco"
    monkeypatch.setattr(physics, "MAX_WALL_SECONDS", 10)
    slots = BoundedSemaphore(1)
    monkeypatch.setattr(physics, "_RUN_SLOTS", slots)
    slots.acquire()
    try:
        with Repository(path).connection() as conn:
            before = conn.execute("MATCH (r:Run) RETURN count(r) AS n").single()["n"]
        response = api.post("/api/execute", json={"plan_id": planned["id"], "engine": "mujoco"})
        assert response.status_code == 503
        with Repository(path).connection() as conn:
            assert conn.execute("MATCH (r:Run) RETURN count(r) AS n").single()["n"] == before
    finally:
        slots.release()
    recovered = execute(api, planned["id"])
    assert recovered["status"] == "succeeded" and recovered["engine"] == "mujoco"


@pytest.mark.parametrize("task_id,budget,overrides,expected", [
    ("low_passage", 600, {"max_height_m": 1e308}, "passage clearance"),
    ("carry_item", 1000, {"payload_kg": .000001}, "positive payload"),
])
def test_out_of_range_physical_inputs_return_422(client, task_id, budget, overrides, expected):
    api, _ = client
    planned = plan(api, task_id, budget, overrides)
    response = api.post("/api/execute", json={"plan_id": planned["id"], "engine": "mujoco"})
    assert response.status_code == 422
    assert expected in response.json()["detail"]
