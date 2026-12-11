"""Offline, fixed-fixture comparison through the production planning and execution gates."""
import time
from tempfile import TemporaryDirectory
from threading import BoundedSemaphore
from uuid import uuid4

from fastapi import HTTPException

from .execution_service import ExecutionService
from .faults import FaultService
from .models import (ChangeContextRequest, CreateContextRequest, EvaluationExcluded,
                     EvaluationMetric, EvaluationRequest, EvaluationResult,
                     EvaluationRow, ExecuteRequest, FaultContext, Plan, PlanRequest,
                     ReplanRequest, ReplanResult, Run)
from .service import PlanningService
from .storage import Repository

MAX_EVALUATION_SECONDS = 60.0
_EVALUATION_SLOT = BoundedSemaphore(1)


def _metric(numerator: int, denominator: int) -> EvaluationMetric:
    return EvaluationMetric(numerator=numerator, denominator=denominator,
                            value=numerator / denominator if denominator else None)


def _summarize(rows: list[EvaluationRow]) -> dict[str, EvaluationMetric]:
    groups: dict[str, list[EvaluationRow]] = {}
    for row in rows:
        for key in (f"{row.category}.{row.strategy}",
                    f"{row.category}.{row.strategy}.{row.engine}"):
            groups.setdefault(key, []).append(row)
    metrics: dict[str, EvaluationMetric] = {}
    metrics["suite_coverage"] = _metric(len(rows), 18)
    for prefix, items in groups.items():
        started = [row for row in items if row.execution_attempted]
        metrics[f"{prefix}.planning_feasible"] = _metric(sum(row.plan_feasible for row in items), len(items))
        metrics[f"{prefix}.execution_succeeded"] = _metric(
            sum(row.run is not None and row.run.status == "succeeded" for row in started), len(started))
        metrics[f"{prefix}.task_success"] = _metric(
            sum(row.run is not None and row.run.status == "succeeded" for row in items), len(items))
        metrics[f"{prefix}.gate_blocked"] = _metric(sum(row.gate_blocked for row in items), len(items))
    for strategy in ("search", "fixed_configuration"):
        observed = [row for row in rows if row.strategy == strategy and
                    row.case_id in {"camera_outage", "unrelated_outage", "budget_restore"}]
        recovered = sum(row.run is not None and row.run.status == "succeeded" for row in observed)
        metrics[f"replanning.{strategy}.recovery_coverage"] = _metric(len(observed), 3)
        metrics[f"replanning.{strategy}.recovery"] = EvaluationMetric(
            numerator=recovered, denominator=3,
            value=recovered / 3 if len(observed) == 3 else None)
    return metrics


class EvaluationService:
    def __init__(self, main_repo: Repository):
        self.main_repo = main_repo

    def get(self, evaluation_id: str) -> EvaluationResult:
        with self.main_repo.connection() as conn:
            raw = self.main_repo.load_evaluation(conn, evaluation_id)
            if raw is None:
                raise HTTPException(404, f"Unknown evaluation ID: {evaluation_id}")
            return EvaluationResult.model_validate(raw)

    def run(self, request: EvaluationRequest) -> EvaluationResult:
        if request.suite_id != "phase4-v1":
            raise HTTPException(422, "Unknown evaluation suite")
        if not _EVALUATION_SLOT.acquire(blocking=False):
            raise HTTPException(503, "Evaluation is already running")
        try:
            return self._run_suite()
        finally:
            _EVALUATION_SLOT.release()

    def _run_suite(self) -> EvaluationResult:
        started = time.monotonic()
        rows: list[EvaluationRow] = []
        excluded = [EvaluationExcluded(case_id="blocked_path", engine="discrete",
                                       reason="The discrete engine does not model obstacle contacts")]
        status = "completed"
        reason = "Completed fixed phase4-v1 fixtures in an isolated Relate store"
        with TemporaryDirectory(prefix="embodiment-evaluation-") as directory:
            repo = Repository(f"{directory}/evaluation.rl")
            repo.seed()
            planning = PlanningService(repo)
            faults = FaultService(repo, planning)
            execution = ExecutionService(repo)
            try:
                for task_id in ("shelf_inspection", "carry_item", "low_passage"):
                    for engine in ("discrete", "mujoco"):
                        if time.monotonic() - started >= MAX_EVALUATION_SECONDS:
                            raise TimeoutError("Evaluation reached its 60-second suite limit")
                        tick = time.monotonic()
                        with repo.connection() as conn:
                            raw = repo.task(conn, task_id)
                        source = planning.plan(PlanRequest(task_id=task_id,
                                                           budget=float(raw["default_budget"])))
                        planning_ms = round((time.monotonic() - tick) * 1000)
                        rows.append(self._row(case_id=task_id, pair_id=f"direct:{task_id}",
                                              category="engine_comparison", strategy="direct",
                                              engine=engine, scenario="nominal", context=None,
                                              source=source, candidate=source, execution=execution,
                                              planning_ms=planning_ms))

                cases = (
                    ("camera_outage", "shelf_inspection", "mujoco", "nominal", ["camera_usb"], None, False),
                    ("unrelated_outage", "shelf_inspection", "mujoco", "nominal", ["gripper_heavy"], None, False),
                    ("sensor_outage", "shelf_inspection", "mujoco", "nominal", ["sensor_ir"], None, False),
                    ("budget_drop", "shelf_inspection", "mujoco", "nominal", [], 750, False),
                    ("budget_restore", "shelf_inspection", "mujoco", "nominal", [], 750, True),
                    ("blocked_path", "low_passage", "mujoco", "blocked_path", [], None, False),
                )
                for case_id, task_id, engine, scenario, unavailable, changed_budget, restore in cases:
                    if time.monotonic() - started >= MAX_EVALUATION_SECONDS:
                        raise TimeoutError("Evaluation reached its 60-second suite limit")
                    source_budget = 900 if task_id == "shelf_inspection" else 600
                    source = planning.plan(PlanRequest(
                        task_id=task_id, budget=source_budget,
                        overrides={"min_camera_height_m": 1.5} if task_id == "shelf_inspection" else None))
                    created = faults.create(CreateContextRequest(plan_id=source.id,
                                                                 engine=engine, scenario=scenario))
                    source = created.plan
                    context = created.context
                    failed_run_id = None
                    source_run = None
                    if case_id == "blocked_path":
                        failed = execution.execute(ExecuteRequest(plan_id=source.id,
                                                                   engine=engine, scenario=scenario))
                        if failed.status != "failed":
                            raise RuntimeError("Blocked-path source unexpectedly succeeded")
                        failed_run_id = failed.id
                        source_run = failed
                    if changed_budget is not None or unavailable:
                        context = faults.change(context.id, ChangeContextRequest(
                            expected_revision=context.revision,
                            budget=changed_budget if changed_budget is not None else source_budget,
                            unavailable_module_ids=unavailable, scenario=scenario))
                    if restore:
                        context = faults.change(context.id, ChangeContextRequest(
                            expected_revision=context.revision, budget=source_budget,
                            unavailable_module_ids=[], scenario=scenario))
                    for strategy in ("fixed_configuration", "search"):
                        if time.monotonic() - started >= MAX_EVALUATION_SECONDS:
                            raise TimeoutError("Evaluation reached its 60-second suite limit")
                        tick = time.monotonic()
                        replanned = faults.replan(ReplanRequest(
                            plan_id=source.id, failed_run_id=failed_run_id,
                            expected_revision=context.revision, strategy=strategy))
                        planning_ms = round((time.monotonic() - tick) * 1000)
                        rows.append(self._row(case_id=case_id, pair_id=f"replan:{case_id}",
                                              category="replanning", strategy=strategy,
                                              engine=engine, scenario=scenario, context=context,
                                              source=source, candidate=replanned.plan,
                                              source_run=source_run, replan=replanned,
                                              execution=execution, planning_ms=planning_ms))
            except TimeoutError as exc:
                status = "partial"
                reason = str(exc)
            except Exception as exc:
                status = "partial" if rows else "failed"
                reason = f"Evaluation stopped on {type(exc).__name__}"
        result = EvaluationResult(id=str(uuid4()), suite_id="phase4-v1", status=status,
                                  rows=rows, metrics=_summarize(rows), excluded=excluded,
                                  reason=reason, elapsed_ms=round((time.monotonic() - started) * 1000),
                                  llm_requests=0)
        with self.main_repo.connection() as conn:
            self.main_repo.save_evaluation(conn, result.model_dump())
        return result

    @staticmethod
    def _row(*, case_id: str, pair_id: str, category: str, strategy: str,
             engine: str, scenario: str, context: FaultContext | None,
             source: Plan, candidate: Plan, execution: ExecutionService,
             planning_ms: int, source_run: Run | None = None,
             replan: ReplanResult | None = None) -> EvaluationRow:
        tick = time.monotonic()
        run: Run | None = None
        gate_blocked = False
        attempted = False
        reason = ""
        try:
            run = execution.execute(ExecuteRequest(plan_id=candidate.id, engine=engine,
                                                   scenario=scenario))
            attempted = True
            reason = run.reason
        except HTTPException as exc:
            if exc.status_code != 409:
                raise
            gate_blocked = True
            reason = str(exc.detail)
        execution_ms = round((time.monotonic() - tick) * 1000)
        source_ids = set(source.configuration.module_ids) if source.configuration else set()
        candidate_ids = set(candidate.configuration.module_ids) if candidate.configuration else set()
        return EvaluationRow(case_id=case_id, pair_id=pair_id, category=category,
                             strategy=strategy, engine=engine, scenario=scenario,
                             context=context, source_plan=source, source_run=source_run,
                             candidate_plan=candidate, replan=replan,
                             plan_feasible=candidate.status == "feasible",
                             execution_attempted=attempted, gate_blocked=gate_blocked, run=run,
                             reason=reason, planning_ms=planning_ms, execution_ms=execution_ms,
                             hardware_cost=candidate.configuration.total_cost if candidate.configuration else None,
                             module_churn=len(source_ids ^ candidate_ids)
                             if candidate.configuration else None)
