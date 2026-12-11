from typing import Annotated, Any, Literal
from pydantic import BaseModel, ConfigDict, Field


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Overrides(StrictModel):
    min_camera_height_m: float | None = Field(default=None, ge=0)
    payload_kg: float | None = Field(default=None, ge=0)
    max_height_m: float | None = Field(default=None, gt=0)


class TaskSpec(StrictModel):
    id: str
    label: str
    description: str
    required_capabilities: list[str]
    min_camera_height_m: float | None = None
    payload_kg: float | None = None
    max_height_m: float | None = None
    goal_distance_m: float = Field(gt=0)
    default_budget: float = Field(ge=0)


class PlanRequest(StrictModel):
    task_id: str = Field(min_length=1, max_length=100)
    budget: float = Field(ge=0)
    overrides: Overrides | None = None
    profile_id: str | None = Field(default=None, min_length=1, max_length=100)


class ValidateRequest(PlanRequest):
    module_ids: list[str] = Field(max_length=16)


class Check(StrictModel):
    code: str
    passed: bool
    actual: Any = None
    limit: Any = None
    message: str
    module_ids: list[str] = Field(default_factory=list)


class Validation(StrictModel):
    valid: bool
    checks: list[Check]


class Configuration(StrictModel):
    id: str
    profile_id: str = "ground_mobile"
    profile_version: int = 1
    module_ids: list[str]
    modules: list[dict[str, Any]]
    total_cost: float
    height_m: float
    total_mass_kg: float
    power_w: float
    camera_height_m: float
    payload_capacity_kg: float


class Evidence(StrictModel):
    capability_id: str
    module_ids: list[str]
    relationship: Literal["PROVIDES"] = "PROVIDES"


class TimelineEvent(StrictModel):
    stage: str
    status: str
    message: str


class Plan(StrictModel):
    id: str
    status: Literal["feasible", "infeasible"]
    profile_id: str | None = None
    profile_version: int | None = None
    rejected_candidate: Configuration | None = None
    decision_evidence: dict[str, Any] | None = None
    task: TaskSpec
    configuration: Configuration | None
    validation: Validation
    evidence: list[Evidence]
    timeline: list[TimelineEvent]
    alternatives_evaluated: int
    context_id: str | None = None
    context_revision: int | None = None


class ExecuteRequest(StrictModel):
    plan_id: str = Field(min_length=1, max_length=100)
    engine: Literal["discrete", "mujoco"] = "discrete"
    scenario: Literal["nominal", "blocked_path"] = "nominal"


class Frame(StrictModel):
    step: int
    x_m: float
    y_m: float
    robot_height_m: float
    camera_height_m: float
    payload_kg: float
    phase: str
    time_s: float | None = None
    object_x_m: float | None = None
    object_z_m: float | None = None
    lift_extension_m: float | None = None
    contact_count: int = 0
    obstacle_contact: bool = False
    grasp_active: bool = False


class ExecutionSnapshot(StrictModel):
    task: TaskSpec
    configuration: Configuration
    budget: float
    validation: Validation | None = None
    decision_evidence: dict[str, Any] | None = None
    context_id: str | None = None
    context_revision: int | None = None


class Run(StrictModel):
    id: str
    status: Literal["succeeded", "failed"]
    frames: list[Frame]
    metrics: dict[str, float | int]
    reason: str
    engine: Literal["discrete", "mujoco"] = "discrete"
    engine_version: str | None = None
    scenario: Literal["nominal", "blocked_path"] = "nominal"
    model_description: str = ""
    predicates: dict[str, bool] = Field(default_factory=dict)
    execution_snapshot: ExecutionSnapshot | None = None
    model_revision: str | None = None


class FaultContext(StrictModel):
    id: str
    revision: int = Field(ge=1)
    source_plan_id: str
    budget: float = Field(ge=0)
    unavailable_module_ids: list[str] = Field(default_factory=list, max_length=16)
    engine: Literal["discrete", "mujoco"]
    scenario: Literal["nominal", "blocked_path"]


class CreateContextRequest(StrictModel):
    plan_id: str = Field(min_length=1, max_length=100)
    engine: Literal["discrete", "mujoco"] = "discrete"
    scenario: Literal["nominal", "blocked_path"] = "nominal"


class ContextCreation(StrictModel):
    context: FaultContext
    plan: Plan


class ChangeContextRequest(StrictModel):
    expected_revision: int = Field(ge=1)
    budget: float = Field(ge=0)
    unavailable_module_ids: list[Annotated[str, Field(min_length=1, max_length=100)]] = Field(max_length=16)
    scenario: Literal["nominal", "blocked_path"]


class ReplanRequest(StrictModel):
    plan_id: str = Field(min_length=1, max_length=100)
    failed_run_id: str | None = Field(default=None, min_length=1, max_length=100)
    expected_revision: int = Field(ge=1)
    strategy: Literal["search", "fixed_configuration"] = "search"


class ReplanDiff(StrictModel):
    added_module_ids: list[str]
    removed_module_ids: list[str]
    retained_module_ids: list[str]
    cost_delta: float | None


class ReplanResult(StrictModel):
    id: str
    context_id: str
    context_revision: int = Field(ge=1)
    source_plan_id: str
    source_run_id: str | None
    status: Literal["feasible", "infeasible"]
    plan: Plan
    diff: ReplanDiff
    reason: str
    strategy: Literal["search", "fixed_configuration"] = "search"


class EvaluationRequest(StrictModel):
    suite_id: Literal["phase4-v1"]


class EvaluationMetric(StrictModel):
    numerator: int = Field(ge=0)
    denominator: int = Field(ge=0)
    value: float | None


class EvaluationExcluded(StrictModel):
    case_id: str
    engine: Literal["discrete", "mujoco"]
    reason: str


class EvaluationRow(StrictModel):
    case_id: str
    pair_id: str
    category: Literal["engine_comparison", "replanning"]
    strategy: Literal["direct", "fixed_configuration", "search"]
    engine: Literal["discrete", "mujoco"]
    scenario: Literal["nominal", "blocked_path"]
    context: FaultContext | None
    source_plan: Plan
    source_run: Run | None = None
    candidate_plan: Plan
    replan: ReplanResult | None = None
    plan_feasible: bool
    execution_attempted: bool
    gate_blocked: bool
    run: Run | None
    reason: str
    planning_ms: int = Field(ge=0)
    execution_ms: int = Field(ge=0)
    hardware_cost: float | None
    module_churn: int | None = Field(default=None, ge=0)


class EvaluationResult(StrictModel):
    id: str
    suite_id: Literal["phase4-v1"]
    fixture_version: Literal["catalog-v1"] = "catalog-v1"
    status: Literal["completed", "partial", "failed"]
    rows: list[EvaluationRow]
    metrics: dict[str, EvaluationMetric]
    excluded: list[EvaluationExcluded]
    reason: str
    elapsed_ms: int = Field(ge=0)
    llm_requests: Literal[0] = 0
