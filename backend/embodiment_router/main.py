"""Local API for graph-backed robot configuration and simulation."""
import os
from contextlib import asynccontextmanager
from pathlib import Path

import relate
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse

from .agent_core import AgentCore, DisabledAdapter, ModelAdapter
from .agent_models import AgentRequest, AgentRun, AgentStatus
from .manifest import DataIntegrityError
from .openai_adapter import OpenAIResponsesAdapter, load_settings
from .models import (ChangeContextRequest, ContextCreation, CreateContextRequest,
                     ExecuteRequest, FaultContext, Plan, PlanRequest, ReplanRequest,
                     ReplanResult, Run, TaskSpec, ValidateRequest,
                     EvaluationRequest, EvaluationResult)
from .service import PlanningService
from .physics import available as physics_available, version as physics_version
from .execution_service import ExecutionService
from .faults import FaultService
from .evaluation import EvaluationService
from .storage import Repository

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def create_app(store_path: str | Path | None = None,
               agent_adapter: ModelAdapter | None = None) -> FastAPI:
    repo = Repository(store_path or os.environ.get("EMBODIMENT_STORE_PATH", PROJECT_ROOT / "data" / "embodiment.rl"))
    planning = PlanningService(repo)
    faults = FaultService(repo, planning)
    execution = ExecutionService(repo)
    evaluation = EvaluationService(repo)
    if agent_adapter is None:
        settings = load_settings(PROJECT_ROOT)
        if settings.provider == "openai_responses":
            agent_adapter = OpenAIResponsesAdapter(settings)
        else:
            reason = ("No authorized model provider configured" if settings.provider == "disabled"
                      else "Unsupported model provider setting")
            agent_adapter = DisabledAdapter(reason)
    agent = AgentCore(repo, planning, agent_adapter)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        repo.seed()
        yield

    api = FastAPI(title="Embodiment Router", version="0.1.0", lifespan=lifespan)
    api.state.repository = repo

    @api.exception_handler(RequestValidationError)
    async def invalid_request(_request: Request, exc: RequestValidationError):
        # Pydantic error input may contain NaN/Infinity; never echo it into JSON.
        errors = [{"loc": list(error["loc"]), "type": error["type"], "msg": error["msg"]}
                  for error in exc.errors()]
        return JSONResponse(status_code=422, content={"detail": errors})

    @api.exception_handler(DataIntegrityError)
    async def invalid_store(_request: Request, exc: DataIntegrityError):
        return JSONResponse(status_code=503, content={"detail": str(exc)})

    @api.get("/api/health")
    def health():
        with repo.connection() as conn:
            conn.execute("RETURN 1 AS ok").single()
        return {"status": "ok", "relate_version": relate.__version__, "store_path": str(repo.path)}

    @api.get("/api/graph")
    def graph():
        with repo.connection() as conn:
            return repo.graph(conn)

    @api.get("/api/tasks", response_model=list[TaskSpec])
    def tasks():
        with repo.connection() as conn:
            rows = repo.tasks(conn)
            for row in rows:
                row["required_capabilities"] = repo.required_capabilities(conn, row["id"])
            return [TaskSpec.model_validate(row) for row in rows]

    @api.get("/api/profiles")
    def profiles():
        with repo.connection() as conn:
            return [{**profile.model_dump(), "module_ids": sorted(members)}
                    for profile, members in repo.profiles(conn)]

    @api.post("/api/validate")
    def validate(request: ValidateRequest):
        return planning.validate(request)

    @api.post("/api/plan", response_model=Plan)
    def plan(request: PlanRequest):
        return planning.plan(request)

    @api.post("/api/contexts", response_model=ContextCreation)
    def create_context(request: CreateContextRequest):
        return faults.create(request)

    @api.get("/api/contexts/{context_id}", response_model=FaultContext)
    def get_context(context_id: str):
        return faults.get(context_id)

    @api.post("/api/contexts/{context_id}/changes", response_model=FaultContext)
    def change_context(context_id: str, request: ChangeContextRequest):
        return faults.change(context_id, request)

    @api.post("/api/replan", response_model=ReplanResult)
    def replan(request: ReplanRequest):
        return faults.replan(request)

    @api.get("/api/replans/{replan_id}", response_model=ReplanResult)
    def get_replan(replan_id: str):
        return faults.get_replan(replan_id)

    @api.post("/api/evaluations", response_model=EvaluationResult)
    def evaluate(request: EvaluationRequest):
        return evaluation.run(request)

    @api.get("/api/evaluations/{evaluation_id}", response_model=EvaluationResult)
    def get_evaluation(evaluation_id: str):
        return evaluation.get(evaluation_id)

    @api.get("/api/agent/status", response_model=AgentStatus)
    async def agent_status():
        return await agent.status()

    @api.post("/api/agent/plan", response_model=AgentRun)
    async def agent_plan(request: AgentRequest):
        return await agent.run(request)

    @api.get("/api/agent/runs/{run_id}", response_model=AgentRun)
    def agent_run(run_id: str):
        with repo.connection() as conn:
            data = repo.load_agent_run(conn, run_id)
            if data is None:
                raise HTTPException(404, f"Unknown agent run ID: {run_id}")
            return data

    @api.get("/api/simulation/status")
    def simulation_status():
        has_mujoco = physics_available()
        return {"engines": [
            {"id": "discrete", "available": True, "version": None,
             "description": "Deterministic 2D warehouse state machine"},
            {"id": "mujoco", "available": has_mujoco, "version": physics_version(),
             "description": "MuJoCo contact-based rail robot and object simulation"}],
            "default_engine": "mujoco" if has_mujoco else "discrete"}

    @api.post("/api/execute", response_model=Run)
    def execute(request: ExecuteRequest):
        return execution.execute(request)

    @api.get("/api/runs/{run_id}", response_model=Run)
    def get_run(run_id: str):
        with repo.connection() as conn:
            data = repo.load_run(conn, run_id)
            if data is None:
                raise HTTPException(404, f"Unknown run ID: {run_id}")
            return data

    @api.get("/{path:path}", include_in_schema=False)
    def frontend(path: str):
        dist = PROJECT_ROOT / "frontend" / "dist"
        candidate = (dist / path).resolve()
        if dist.exists() and candidate.is_relative_to(dist.resolve()) and candidate.is_file():
            return FileResponse(candidate)
        index = dist / "index.html"
        if index.is_file() and not path.startswith("api/"):
            return FileResponse(index)
        raise HTTPException(404, "Frontend build not found")

    return api


app = create_app()
