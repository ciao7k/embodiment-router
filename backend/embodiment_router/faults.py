"""Versioned fault contexts and deterministic replanning over current Relate data."""
from uuid import uuid4

from fastapi import HTTPException

from .models import (ChangeContextRequest, ContextCreation, CreateContextRequest,
                     FaultContext, Plan, ReplanDiff, ReplanRequest, ReplanResult,
                     Run, TaskSpec)
from .service import PlanningService
from .storage import Repository


def _budget(plan: Plan) -> float:
    return float(next(check.limit for check in plan.validation.checks if check.code == "budget"))


def _check_scenario(engine: str, scenario: str) -> None:
    if engine == "discrete" and scenario != "nominal":
        raise HTTPException(422, "blocked_path is only supported by the MuJoCo engine")


class FaultService:
    def __init__(self, repo: Repository, planning: PlanningService):
        self.repo = repo
        self.planning = planning

    def create(self, request: CreateContextRequest) -> ContextCreation:
        _check_scenario(request.engine, request.scenario)
        with self.repo.connection() as conn:
            raw = self.repo.load_plan(conn, request.plan_id)
            if raw is None:
                raise HTTPException(404, f"Unknown plan ID: {request.plan_id}")
            plan = Plan.model_validate(raw)
            if plan.context_id is not None:
                raise HTTPException(409, "Plan already belongs to a fault context")
            context = FaultContext(id=str(uuid4()), revision=1, source_plan_id=plan.id,
                                   budget=_budget(plan), unavailable_module_ids=[],
                                   engine=request.engine, scenario=request.scenario)
            plan.context_id = context.id
            plan.context_revision = 1
            self.repo.create_context(conn, context.model_dump(), plan.model_dump())
            return ContextCreation(context=context, plan=plan)

    def get(self, context_id: str) -> FaultContext:
        with self.repo.connection() as conn:
            raw = self.repo.load_context(conn, context_id)
            if raw is None:
                raise HTTPException(404, f"Unknown context ID: {context_id}")
            return FaultContext.model_validate(raw)

    def change(self, context_id: str, request: ChangeContextRequest) -> FaultContext:
        with self.repo.connection() as conn:
            raw = self.repo.load_context(conn, context_id)
            if raw is None:
                raise HTTPException(404, f"Unknown context ID: {context_id}")
            context = FaultContext.model_validate(raw)
            if request.expected_revision != context.revision:
                raise HTTPException(409, "Fault context revision conflict")
            _check_scenario(context.engine, request.scenario)
            if len(set(request.unavailable_module_ids)) != len(request.unavailable_module_ids):
                raise HTTPException(422, "Unavailable module IDs must be unique")
            modules = self.repo.modules(conn)
            unknown = sorted(set(request.unavailable_module_ids) - set(modules))
            if unknown:
                raise HTTPException(422, {"message": "Unknown unavailable module IDs", "module_ids": unknown})
            context.revision += 1
            context.budget = request.budget
            context.unavailable_module_ids = sorted(request.unavailable_module_ids)
            context.scenario = request.scenario
            self.repo.change_context(conn, context.model_dump())
            return context

    def replan(self, request: ReplanRequest) -> ReplanResult:
        with self.repo.connection() as conn:
            raw = self.repo.load_plan(conn, request.plan_id)
            if raw is None:
                raise HTTPException(404, f"Unknown plan ID: {request.plan_id}")
            source = Plan.model_validate(raw)
            if source.context_id is None:
                raise HTTPException(409, "Plan has no fault context")
            context_raw = self.repo.load_context(conn, source.context_id)
            if context_raw is None:
                raise HTTPException(409, "Plan fault context no longer exists")
            context = FaultContext.model_validate(context_raw)
            if request.expected_revision != context.revision:
                raise HTTPException(409, "Fault context revision conflict")
            if request.failed_run_id:
                run_raw = self.repo.load_run(conn, request.failed_run_id)
                if run_raw is None:
                    raise HTTPException(404, f"Unknown run ID: {request.failed_run_id}")
                run = Run.model_validate(run_raw)
                if (run.status != "failed" or
                        self.repo.run_plan_id(conn, run.id) != source.id or
                        run.engine != context.engine or run.scenario != context.scenario):
                    raise HTTPException(409, "Failed run does not match source plan and context")
            current_task = self.repo.task(conn, source.task.id)
            if current_task is None:
                raise HTTPException(409, "Task no longer exists")
            task = TaskSpec.model_validate(source.task.model_dump())
            task.required_capabilities = sorted(set(task.required_capabilities) |
                                                set(self.repo.required_capabilities(conn, task.id)))
            if request.strategy == "fixed_configuration" and source.configuration is None:
                raise HTTPException(422, "Fixed configuration requires a source configuration")
            source_ids = source.configuration.module_ids if source.configuration else []
            plan = self.planning.plan_for_task(
                conn, task, context.budget, set(context.unavailable_module_ids),
                source_ids if request.strategy == "fixed_configuration" else None,
                context.id, context.revision,
                source.profile_id or (source.configuration.profile_id if source.configuration
                                      else "ground_mobile"))
            result_ids = plan.configuration.module_ids if plan.configuration else []
            if not plan.configuration:
                # No replacement was proposed; the source assembly is only a reference.
                result_ids = source_ids
            before = set(source_ids)
            after = set(result_ids)
            delta = (round(plan.configuration.total_cost - source.configuration.total_cost, 3)
                     if plan.configuration and source.configuration else None)
            diff = ReplanDiff(added_module_ids=sorted(after - before),
                              removed_module_ids=sorted(before - after),
                              retained_module_ids=sorted(before & after), cost_delta=delta)
            if plan.status == "feasible":
                reason = "Current graph and context constraints admit the configuration"
            elif request.strategy == "fixed_configuration":
                reason = "Original fixed configuration fails current constraints; alternatives were not searched"
            else:
                reason = "No configuration satisfies current graph and context constraints"
            result = ReplanResult(id=str(uuid4()), context_id=context.id,
                                  context_revision=context.revision, source_plan_id=source.id,
                                  source_run_id=request.failed_run_id, status=plan.status,
                                  plan=plan, diff=diff, reason=reason,
                                  strategy=request.strategy)
            self.repo.save_replan(conn, result.model_dump())
            return result

    def get_replan(self, replan_id: str) -> ReplanResult:
        with self.repo.connection() as conn:
            raw = self.repo.load_replan(conn, replan_id)
            if raw is None:
                raise HTTPException(404, f"Unknown replan ID: {replan_id}")
            return ReplanResult.model_validate(raw)
