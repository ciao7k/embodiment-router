"""Exercise both simulators through the local API without making any LLM calls."""
import argparse
import json
from pathlib import Path
from urllib.parse import urlparse

import httpx

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def verify(base_url: str, output: Path) -> None:
    parsed = urlparse(base_url)
    if parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}:
        raise ValueError("Verification requires a local HTTP server")
    evidence: dict = {"cases": [], "llm_requests": 0}
    output.parent.mkdir(parents=True, exist_ok=True)
    try:
        with httpx.Client(base_url=base_url, timeout=30, trust_env=False) as client:
            def get(path):
                response = client.get(path)
                response.raise_for_status()
                return response.json()

            def post(path, body):
                response = client.post(path, json=body)
                response.raise_for_status()
                return response.json()

            evidence["simulation_status"] = get("/api/simulation/status")
            assert any(e["id"] == "mujoco" and e["available"]
                       for e in evidence["simulation_status"]["engines"])
            for task_id, budget, overrides in [
                ("shelf_inspection", 900, {"min_camera_height_m": 1.5}),
                ("carry_item", 1000, {"payload_kg": 3}),
                ("low_passage", 600, {"max_height_m": 0.7}),
            ]:
                plan = post("/api/plan", {"task_id": task_id, "budget": budget,
                                          "overrides": overrides})
                case = {"plan": plan, "runs": []}
                evidence["cases"].append(case)
                assert plan["status"] == "feasible"
                for engine in ("discrete", "mujoco"):
                    run = post("/api/execute", {"plan_id": plan["id"], "engine": engine})
                    case["runs"].append(run)
                    assert run["engine"] == engine and run["status"] == "succeeded", run["reason"]
                    assert get("/api/runs/" + run["id"]) == run
                    if engine == "mujoco":
                        assert run["engine_version"] and run["metrics"]["physics_steps"] > 0
                        assert run["predicates"] and all(run["predicates"].values())
                        assert run["frames"][-1]["time_s"] > 0
                        assert abs(run["frames"][-1]["x_m"] - plan["task"]["goal_distance_m"]) < 0.1
                        assert not any(f["obstacle_contact"] for f in run["frames"])
                        if task_id == "shelf_inspection":
                            assert run["frames"][-1]["camera_height_m"] >= 1.49
                            assert max(f["lift_extension_m"] or 0 for f in run["frames"]) > 0.5
                        elif task_id == "carry_item":
                            assert any(f["grasp_active"] and f["payload_kg"] == 3 for f in run["frames"])
                            assert not run["frames"][-1]["grasp_active"]
                            assert abs(run["frames"][-1]["object_x_m"] - plan["task"]["goal_distance_m"]) < 0.2
                            assert abs(run["frames"][-1]["object_z_m"] - 0.08) < 0.02
                        else:
                            assert max(f["robot_height_m"] for f in run["frames"]) < 0.71
                    print(f"{task_id}: {engine} {run['status']} ({len(run['frames'])} frames)", flush=True)

            blocked = post("/api/execute", {"plan_id": evidence["cases"][-1]["plan"]["id"],
                                             "engine": "mujoco", "scenario": "blocked_path"})
            evidence["blocked_path"] = blocked
            assert blocked["status"] == "failed"
            assert blocked["metrics"]["max_obstacle_force_n"] > 0
            assert any(f["obstacle_contact"] for f in blocked["frames"])
            assert blocked["frames"][-1]["x_m"] < 2
            assert get("/api/runs/" + blocked["id"]) == blocked
            print("blocked_path: failed with actual obstacle contact", flush=True)
            impossible = post("/api/plan", {"task_id": "carry_item", "budget": 500})
            rejection = client.post("/api/execute", json={"plan_id": impossible["id"],
                                                         "engine": "mujoco"})
            evidence["infeasible_gate"] = {"plan_id": impossible["id"],
                                            "http_status": rejection.status_code,
                                            "response": rejection.json()}
            assert rejection.status_code == 409
            evidence["result"] = "passed"
    finally:
        output.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n")
        print(f"Evidence: {output}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--output", type=Path, default=PROJECT_ROOT / "artifacts/phase3-api-verification.json")
    args = parser.parse_args()
    verify(args.base_url, args.output)
