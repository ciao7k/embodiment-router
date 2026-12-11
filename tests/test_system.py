"""End-to-end checks against disposable real Relate stores."""
import pytest
import relate
from fastapi.testclient import TestClient

from backend.embodiment_router.agent_core import DisabledAdapter
from backend.embodiment_router.main import create_app
from backend.embodiment_router.storage import Repository


@pytest.fixture
def system(tmp_path):
    path = tmp_path / "embodiment.rl"
    with TestClient(create_app(path, agent_adapter=DisabledAdapter())) as client:
        yield client, path


def plan(client, task_id, budget, overrides=None):
    payload = {"task_id": task_id, "budget": budget}
    if overrides is not None:
        payload["overrides"] = overrides
    response = client.post("/api/plan", json=payload)
    assert response.status_code == 200, response.text
    return response.json()


def validate(client, task_id, module_ids, budget=2000, overrides=None):
    response = client.post("/api/validate", json={"task_id": task_id, "module_ids": module_ids,
                                                    "budget": budget, "overrides": overrides})
    assert response.status_code == 200, response.text
    return response.json()


def failures(result):
    return {check["code"] for check in result["validation"]["checks"] if not check["passed"]}


def mutate(path, statement, params=None):
    conn = relate.connect(str(path))
    try:
        conn.execute(statement, params or {})
    finally:
        conn.close()


@pytest.mark.parametrize("task_id,budget", [("shelf_inspection", 900), ("carry_item", 1000), ("low_passage", 600)])
def test_three_tasks_plan_execute_and_persist(system, task_id, budget):
    client, path = system
    planned = plan(client, task_id, budget)
    assert planned["status"] == "feasible"
    assert planned["validation"]["valid"]
    assert planned["alternatives_evaluated"] > 0
    assert all(e["relationship"] == "PROVIDES" and e["module_ids"] for e in planned["evidence"])
    run = client.post("/api/execute", json={"plan_id": planned["id"]})
    assert run.status_code == 200, run.text
    data = run.json()
    assert data["status"] == "succeeded"
    assert data["frames"][0]["x_m"] == 0
    assert data["frames"][-1]["x_m"] == data["metrics"]["goal_distance_m"]
    assert data["metrics"]["energy_remaining_wh"] > 0
    reopened = Repository(path)
    reopened.seed()
    with reopened.connection() as conn:
        assert reopened.load_plan(conn, planned["id"])["status"] == "feasible"
        assert reopened.load_run(conn, data["id"])["status"] == "succeeded"
    assert client.get(f"/api/runs/{data['id']}").json() == data


def test_geometry_and_physical_state(system):
    client, _ = system
    shelf = plan(client, "shelf_inspection", 900)
    c = shelf["configuration"]
    assert c["camera_height_m"] == pytest.approx(1.56)  # 0.55 base + 0.08 lift + 0.85 travel + 0.08 camera
    assert c["height_m"] == pytest.approx(1.56)
    carry = plan(client, "carry_item", 1000)
    frames = client.post("/api/execute", json={"plan_id": carry["id"]}).json()["frames"]
    assert any(frame["phase"] == "picked_up" and frame["payload_kg"] == 3 for frame in frames)
    assert frames[-1]["phase"] == "released" and frames[-1]["payload_kg"] == 0
    low = plan(client, "low_passage", 600)
    assert low["configuration"]["height_m"] == pytest.approx(0.59)


def test_invalid_combinations_report_specific_checks(system):
    client, _ = system
    compact = ["base_compact", "battery_12v", "controller_basic", "sensor_ir"]
    assert "budget" in failures(validate(client, "low_passage", compact, budget=100))
    assert "clearance" in failures(validate(client, "low_passage", compact + ["camera_usb", "lift_12v"]))
    assert "base_payload" in failures(validate(client, "carry_item", compact + ["gripper_light"]))
    assert "grip_payload" in failures(validate(client, "carry_item", compact + ["gripper_light"]))
    assert "voltage" in failures(validate(client, "low_passage", ["base_compact", "battery_24v", "controller_basic", "sensor_ir"]))
    assert "conflicts" in failures(validate(client, "carry_item", compact + ["gripper_heavy"]))
    assert "capabilities" in failures(validate(client, "shelf_inspection", compact + ["camera_usb"]))
    assert "unique_modules" in failures(validate(client, "low_passage", compact + ["sensor_ir"]))
    assert "known_modules" in failures(validate(client, "low_passage", compact + ["imaginary"]))


def test_graph_relations_drive_planning_and_survive_seed(system):
    client, path = system
    graph = client.get("/api/graph").json()
    assert any(e["type"] == "PROVIDES" and e["target"] == "vision" for e in graph["edges"])
    mutate(path, "MATCH (m:Module {id:'sensor_ir'})-[r:PROVIDES]->(:Capability {id:'obstacle_detection'}) DELETE r")
    result = plan(client, "low_passage", 600)
    assert result["status"] == "infeasible"
    assert "capabilities" in failures(result)
    Repository(path).seed()
    assert plan(client, "low_passage", 600)["status"] == "infeasible"
    mutate(path, "MATCH (m:Module {id:'sensor_ir'}), (c:Capability {id:'obstacle_detection'}) CREATE (m)-[:PROVIDES]->(c)")
    mutate(path, "MATCH (m:Module {id:'controller_basic'})-[r:EXPOSES]->(:Interface {id:'usb'}) DELETE r")
    assert "interfaces" in failures(validate(client, "shelf_inspection", ["base_compact", "battery_12v", "controller_basic", "camera_usb", "lift_12v", "sensor_ir"]))


def test_power_lift_availability_and_execution_gate(system):
    client, path = system
    planned = plan(client, "shelf_inspection", 900)
    mutate(path, "MATCH (m:Module {id:'battery_12v'}) SET m.power_capacity_w=20")
    result = validate(client, "shelf_inspection", planned["configuration"]["module_ids"], budget=900)
    assert "power" in failures(result)
    response = client.post("/api/execute", json={"plan_id": planned["id"]})
    assert response.status_code == 409
    mutate(path, "MATCH (m:Module {id:'battery_12v'}) SET m.power_capacity_w=100")
    mutate(path, "MATCH (m:Module {id:'lift_12v'}) SET m.max_supported_mass_kg=0.1")
    assert "lift_payload" in failures(validate(client, "shelf_inspection", planned["configuration"]["module_ids"], budget=900))
    mutate(path, "MATCH (m:Module {id:'lift_12v'}) SET m.max_supported_mass_kg=1.0")
    mutate(path, "MATCH (m:Module {id:'sensor_ir'}) SET m.available=false")
    assert "availability" in failures(validate(client, "low_passage", ["base_compact", "battery_12v", "controller_basic", "sensor_ir"]))
    assert client.post("/api/execute", json={"plan_id": planned["id"]}).status_code == 409


def test_infeasible_plan_and_input_validation(system):
    client, _ = system
    impossible = plan(client, "low_passage", 1)
    assert impossible["status"] == "infeasible"
    assert impossible["configuration"] is None
    assert client.post("/api/execute", json={"plan_id": impossible["id"]}).status_code == 409
    assert client.post("/api/execute", json={"plan_id": "missing"}).status_code == 404
    assert client.get("/api/runs/missing").status_code == 404
    for payload in [
        {"task_id": "low_passage", "budget": -1},
        {"task_id": "low_passage", "budget": 600, "unexpected": True},
    ]:
        assert client.post("/api/plan", json=payload).status_code == 422
    for raw in [
        '{"task_id":"low_passage","budget":Infinity}',
        '{"task_id":"low_passage","budget":NaN}',
        '{"task_id":"low_passage","budget":600,"overrides":{"max_height_m":NaN}}',
    ]:
        assert client.post("/api/plan", content=raw, headers={"content-type": "application/json"}).status_code == 422
    assert client.post("/api/plan", json={"task_id": "absent", "budget": 600}).status_code == 404


def test_override_values_preserved_at_execute_and_energy_failure(system):
    client, path = system
    relaxed = plan(client, "carry_item", 1000, {"payload_kg": 1})
    assert relaxed["status"] == "feasible"
    frames = client.post("/api/execute", json={"plan_id": relaxed["id"]}).json()["frames"]
    assert max(f["payload_kg"] for f in frames) == 1
    passage = plan(client, "low_passage", 600, {"max_height_m": 0.8})
    assert passage["status"] == "feasible"
    mutate(path, "MATCH (m:Module {id:'battery_12v'}) SET m.energy_wh=0.001")
    run = client.post("/api/execute", json={"plan_id": passage["id"]}).json()
    assert run["status"] == "failed"
    assert "Battery energy exhausted" in run["reason"]
    assert run["metrics"]["energy_remaining_wh"] >= 0


@pytest.mark.parametrize("statement", [
    "MATCH (m:Module {id:'base_compact'}) SET m.mass_kg=-1",
    "MATCH (m:Module {id:'base_compact'}) SET m.cost=0.0/0.0",
    "MATCH (m:Module {id:'base_compact'}) SET m.kind='spaceship'",
])
def test_bad_manifest_is_service_error(system, statement):
    client, path = system
    mutate(path, statement)
    response = client.post("/api/plan", json={"task_id": "low_passage", "budget": 600})
    assert response.status_code == 503
    assert "Invalid Relate Module manifest" in response.json()["detail"]
