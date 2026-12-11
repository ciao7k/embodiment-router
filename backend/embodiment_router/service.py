"""Single deterministic planning service shared by structured and agent routes."""
from uuid import uuid4

from fastapi import HTTPException

from .evidence import decision_evidence
from .logic import assess, search, task_with_overrides
from .models import Plan, PlanRequest, TaskSpec, TimelineEvent, ValidateRequest
from .storage import Repository


class PlanningService:
    def __init__(self, repository: Repository):
        self.repo = repository

    def task(self, conn, task_id: str, overrides=None) -> TaskSpec:
        raw = self.repo.task(conn, task_id)
        if raw is None:
            raise HTTPException(404, f"Unknown task ID: {task_id}")
        raw["required_capabilities"] = self.repo.required_capabilities(conn, task_id)
        return task_with_overrides(raw, overrides)

    def validate(self, request: ValidateRequest) -> dict:
        with self.repo.connection() as conn:
            task = self.task(conn, request.task_id, request.overrides)
            modules = self.repo.modules(conn)
            profiles = self.repo.profiles(conn)
            profile_id = request.profile_id or "ground_mobile"
            selected = next(((profile, members) for profile, members in profiles
                             if profile.id == profile_id), None)
            if selected is None:
                raise HTTPException(404, f"Unknown assembly profile: {profile_id}")
            validation, config, _ = assess(request.module_ids, task, request.budget, modules,
                                            self.repo.module_capabilities(conn),
                                            self.repo.module_requirements(conn), self.repo.conflicts(conn),
                                            *selected)
            return {"validation": validation.model_dump(), "configuration": config.model_dump(),
                    "decision_evidence": decision_evidence(
                        conn, task.id, request.module_ids, selected[0],
                        "effective_task_snapshot")}

    def plan(self, request: PlanRequest) -> Plan:
        with self.repo.connection() as conn:
            task = self.task(conn, request.task_id, request.overrides)
            response = self.plan_for_task(conn, task, request.budget,
                                          profile_id=request.profile_id)
            self.repo.save_plan(conn, response.model_dump(), task.id)
            return response

    def plan_for_task(self, conn, task: TaskSpec, budget: float,
                      unavailable_module_ids: set[str] | None = None,
                      fixed_module_ids: list[str] | None = None,
                      context_id: str | None = None, context_revision: int | None = None,
                      profile_id: str | None = None) -> Plan:
        """Plan against one graph snapshot; caller owns persistence and transaction."""
        modules = self.repo.modules(conn)
        profiles = self.repo.profiles(conn)
        if profile_id is not None:
            profiles = [(profile, members) for profile, members in profiles
                        if profile.id == profile_id]
            if not profiles:
                raise HTTPException(404, f"Unknown assembly profile: {profile_id}")
        for module_id in unavailable_module_ids or set():
            if module_id in modules:
                modules[module_id] = {**modules[module_id], "available": False}
        capabilities = self.repo.module_capabilities(conn)
        requirements = self.repo.module_requirements(conn)
        conflicts = self.repo.conflicts(conn)
        if fixed_module_ids is None:
            try:
                validation, config, evidence, evaluated, selected_profile, rejected = search(
                    task, budget, modules, capabilities, requirements, conflicts, profiles)
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc
        else:
            if not profile_id or len(profiles) != 1:
                raise HTTPException(422, "Fixed assembly requires an explicit profile")
            selected_profile, member_ids = profiles[0]
            validation, tested, evidence = assess(fixed_module_ids, task, budget, modules,
                                                   capabilities, requirements, conflicts,
                                                   selected_profile, member_ids)
            config = tested if validation.valid else None
            rejected = None if validation.valid else tested
            if config:
                config.id = str(uuid4())
            evaluated = 0
        status = "feasible" if validation.valid else "infeasible"
        timeline = [
            TimelineEvent(stage="interpreted", status="completed", message=f"Loaded structured task {task.label}"),
            TimelineEvent(stage="capabilities_identified", status="completed",
                          message=f"Required: {', '.join(task.required_capabilities)}"),
            TimelineEvent(stage="graph_queried", status="completed",
                          message=f"Queried Relate providers and dependencies for {len(modules)} modules"),
            TimelineEvent(stage="configuration_proposed", status="completed" if config else "failed",
                          message=("Validated fixed assembly" if fixed_module_ids is not None else
                                   f"Evaluated {evaluated} candidate assemblies")),
            TimelineEvent(stage="constraints_validated", status="completed" if validation.valid else "failed",
                          message="All deterministic checks passed" if validation.valid else "No valid candidate passed all checks"),
        ]
        return Plan(id=str(uuid4()), status=status, profile_id=selected_profile.id,
                    profile_version=selected_profile.version, task=task, configuration=config,
                    rejected_candidate=rejected,
                    decision_evidence=decision_evidence(
                        conn, task.id,
                        (config.module_ids if config else rejected.module_ids if rejected else []),
                        selected_profile, "effective_task_snapshot",
                        {"context_id": context_id, "revision": context_revision,
                         "unavailable_module_ids": sorted(unavailable_module_ids or set())}
                        if context_id else None),
                    validation=validation, evidence=evidence, timeline=timeline,
                    alternatives_evaluated=evaluated, context_id=context_id,
                    context_revision=context_revision)

    def query_hardware(self, task_id: str) -> dict:
        with self.repo.connection() as conn:
            task = self.task(conn, task_id)
            modules = self.repo.modules(conn)
            profiles = self.repo.profiles(conn)
            required = self.repo.required_capabilities(conn, task_id)
            providers = self.repo.providers(conn, required)
            return {
                "task": task.model_dump(),
                "requirements": required,
                "providers": providers,
                "profiles": [{**profile.model_dump(), "module_ids": sorted(members)}
                             for profile, members in profiles],
                "modules": [{"id": m["id"], "label": m["label"], "kind": m["kind"],
                             "cost": m["cost"], "available": m["available"],
                             "interfaces": m["interfaces"],
                             "requires_interfaces": m["requires_interfaces"],
                             "provides": m["provides"],
                             "requires_capabilities": m["requires_capabilities"]}
                            for m in modules.values()],
            }
