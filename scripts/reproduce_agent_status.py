"""Offline diagnostic for ambiguous agent outcomes; never opens the user's store.

Run with .venv/bin/python scripts/reproduce_agent_status.py.
Uses the existing test adapter to isolate server behavior from language accuracy.
The printed observations are a baseline, not assertions of desired behavior.
"""
import json
import runpy
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    helpers = runpy.run_path(str(ROOT / "tests" / "test_agent.py"))
    for ending in ("planned", "unsupported"):
        with TemporaryDirectory(prefix="agent-status-diagnostic-") as directory:
            adapter = helpers["FakeAdapter"]([
                helpers["tool"]("query_hardware", task_id="low_passage"),
                helpers["tool"]("plan_configuration", task_id="low_passage",
                                overrides={"max_height_m": 0.7}, requested_budget=None),
                helpers["final"](ending, "予算内の構成が見つかりません。"),
            ])
            result, path = helpers["run_agent"](
                Path(directory), adapter,
                prompt="高さ70センチの通路を通りたいです。予算の上限は100です。",
                budget=100,
            )
            with helpers["Repository"](path).connection() as connection:
                run_count = connection.execute(
                    "MATCH (r:Run) RETURN count(r) AS n").single()["n"]
            print(json.dumps({
                "model_final": ending,
                "agent_status": result["status"],
                "plan_status": result["plan"]["status"],
                "failed_checks": [c["code"] for c in result["plan"]["validation"]["checks"]
                                  if not c["passed"]],
                "simulation_runs_created": run_count,
                "live_model_requests": 0,
            }, ensure_ascii=False))


if __name__ == "__main__":
    main()
