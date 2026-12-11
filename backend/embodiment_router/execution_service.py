"""Shared execution gate for HTTP and offline evaluation."""
from fastapi import HTTPException

from .evidence import decision_evidence
from .logic import assess
from .models import ExecuteRequest, ExecutionSnapshot, FaultContext, Plan, Run, TaskSpec
from .physics import (PhysicsBusyError, PhysicsModelError, PhysicsUnavailableError,
                      available as physics_available, simulate_physics)
from .simulation import simulate
from .storage import Repository


class ExecutionService:
    def __init__(self, repo: Repository):
        self.repo = repo

    def execute(self, request: ExecuteRequest) -> Run:
        with self.repo.connection() as conn:
            plan_data = self.repo.load_plan(conn, request.plan_id)
            if plan_data is None:
                raise HTTPException(404, f"Unknown plan ID: {request.plan_id}")
            plan = Plan.model_validate(plan_data)
            if plan.status != "feasible" or not plan.configuration:
                raise HTTPException(409, "Infeasible plan cannot execute")
            context = None
            if plan.context_id:
                raw = self.repo.load_context(conn, plan.context_id)
                if raw is None:
                    raise HTTPException(409, "Plan fault context no longer exists")
                context = FaultContext.model_validate(raw)
                if plan.context_revision != context.revision:
                    raise HTTPException(409, "Plan belongs to an old fault context revision")
                if request.engine != context.engine or request.scenario != context.scenario:
                    raise HTTPException(409, "Execution engine or scenario differs from fault context")
            if request.engine == "discrete" and request.scenario != "nominal":
                raise HTTPException(422, "blocked_path is only supported by the MuJoCo engine")
            if request.engine == "mujoco" and not physics_available():
                raise HTTPException(503, "mujoco-core is not installed")
            task = TaskSpec.model_validate(plan.task.model_dump())
            current = self.repo.task(conn, task.id)
            if current is None:
                raise HTTPException(409, "Task no longer exists")
            task.required_capabilities = sorted(set(task.required_capabilities) |
                                                set(self.repo.required_capabilities(conn, task.id)))
            modules = self.repo.modules(conn)
            profile_id = plan.profile_id or plan.configuration.profile_id
            profile = next(((item, members) for item, members in self.repo.profiles(conn)
                            if item.id == profile_id), None)
            if (profile is None or profile[0].version != plan.configuration.profile_version or
                    (plan.profile_id is not None and plan.profile_id != plan.configuration.profile_id) or
                    (plan.profile_version is not None and
                     plan.profile_version != plan.configuration.profile_version)):
                raise HTTPException(409, "Plan assembly profile no longer matches the graph")
            if context:
                for module_id in context.unavailable_module_ids:
                    if module_id in modules:
                        modules[module_id] = {**modules[module_id], "available": False}
            effective_budget = (context.budget if context else
                                float(next(c.limit for c in plan.validation.checks if c.code == "budget")))
            validation, config, _ = assess(plan.configuration.module_ids, task,
                                            effective_budget, modules,
                                            self.repo.module_capabilities(conn),
                                            self.repo.module_requirements(conn), self.repo.conflicts(conn),
                                            *profile)
            if not validation.valid:
                raise HTTPException(409, {"message": "Plan no longer satisfies current constraints",
                                          "validation": validation.model_dump()})
            execution_evidence = decision_evidence(
                conn, task.id, plan.configuration.module_ids, profile[0],
                "saved_plan_snapshot",
                {"context_id": context.id, "revision": context.revision,
                 "unavailable_module_ids": context.unavailable_module_ids}
                if context else None)
            config.id = plan.configuration.id
            battery = next(m for m in config.modules if m["kind"] == "battery")
        try:
            if request.engine == "mujoco":
                run = simulate_physics(task, config, battery, request.scenario)
            else:
                run = simulate(task, config, battery)
        except (PhysicsBusyError, PhysicsUnavailableError, PhysicsModelError) as exc:
            raise HTTPException(503, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        run.execution_snapshot = ExecutionSnapshot(task=task, configuration=config,
                                                   budget=effective_budget,
                                                   validation=validation,
                                                   decision_evidence=execution_evidence,
                                                   context_id=context.id if context else None,
                                                   context_revision=context.revision if context else None)
        if request.engine == "mujoco":
            run.model_revision = "warehouse-primitives-v1"
        with self.repo.connection() as conn:
            self.repo.save_run(conn, run.model_dump(), plan.id)
        return run
