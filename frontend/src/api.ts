export interface TaskSpec {
  id: string
  label: string
  description: string
  required_capabilities: string[]
  min_camera_height_m?: number | null
  payload_kg?: number | null
  max_height_m?: number | null
  goal_distance_m: number
  default_budget: number
}

export interface ModuleSpec {
  id: string
  label: string
  kind: string
  cost: number
  mass_kg: number
  height_m: number
  power_w: number
  voltage_v: number
  interfaces: string[]
  payload_capacity_kg?: number
  camera_height_m?: number
  lift_extension_m?: number
  provides: string[]
}

export interface GraphNode {
  id: string
  label: string
  kind: string
  properties: Record<string, unknown>
}

export interface GraphEdge {
  source: string
  target: string
  type: string
}

export interface HardwareGraph {
  nodes: GraphNode[]
  edges: GraphEdge[]
}

export interface Configuration {
  id: string
  profile_id?: string
  profile_version?: number
  module_ids: string[]
  modules: ModuleSpec[]
  total_cost: number
  height_m: number
  total_mass_kg: number
  power_w: number
  camera_height_m: number
  payload_capacity_kg: number
}

export interface ValidationCheck {
  code: string
  passed: boolean
  actual: unknown
  limit: unknown
  message: string
  module_ids: string[]
}

export interface Validation {
  valid: boolean
  checks: ValidationCheck[]
}

export interface DecisionEvidence {
  observed_at: string
  task_goal_source: 'effective_task_snapshot' | 'saved_plan_snapshot'
  hardware_source: 'current_relate_graph'
  context_overlay?: { context_id: string; revision: number; unavailable_module_ids: string[] } | null
  profile: { id: string; version: number; slots: { kind: string; min_count: number; max_count: number }[]; validator_id: string }
  current_task_requirement_edges: { source: string; relation: string; target: string }[]
  edges: { source: string; relation: string; target: string }[]
}

export interface TimelineEvent {
  stage: string
  status: string
  message: string
}

export interface Plan {
  id: string
  status: 'feasible' | 'infeasible'
  profile_id?: string | null
  profile_version?: number | null
  rejected_candidate?: Configuration | null
  decision_evidence?: DecisionEvidence | null
  context_id?: string | null
  context_revision?: number | null
  task: TaskSpec
  configuration: Configuration | null
  validation: Validation
  evidence: { capability_id: string; module_ids: string[]; relationship: 'PROVIDES' }[]
  timeline: TimelineEvent[]
  alternatives_evaluated: number
}

export interface FaultContext {
  id: string
  revision: number
  source_plan_id: string
  budget: number
  unavailable_module_ids: string[]
  engine: 'discrete' | 'mujoco'
  scenario: 'nominal' | 'blocked_path'
}

export interface ReplanResult {
  id: string
  context_id: string
  context_revision: number
  source_plan_id: string
  source_run_id: string | null
  strategy: 'search' | 'fixed_configuration'
  status: 'feasible' | 'infeasible'
  plan: Plan
  diff: {
    added_module_ids: string[]
    removed_module_ids: string[]
    retained_module_ids: string[]
    cost_delta: number | null
  }
  reason: string
}

export interface EvaluationRow {
  case_id: string
  pair_id: string
  category: 'engine_comparison' | 'replanning'
  strategy: 'direct' | 'fixed_configuration' | 'search'
  engine: 'discrete' | 'mujoco'
  scenario: 'nominal' | 'blocked_path'
  context: FaultContext | null
  source_plan: Plan
  candidate_plan: Plan
  plan_feasible: boolean
  execution_attempted: boolean
  gate_blocked: boolean
  run: Run | null
  reason: string
  planning_ms: number
  execution_ms: number
  hardware_cost: number | null
  module_churn: number | null
}

export interface EvaluationResult {
  id: string
  suite_id: 'phase4-v1'
  fixture_version: 'catalog-v1'
  status: 'completed' | 'partial' | 'failed'
  rows: EvaluationRow[]
  metrics: Record<string, { numerator: number; denominator: number; value: number | null }>
  excluded: { case_id: string; engine: string; reason: string }[]
  reason: string
  elapsed_ms: number
  llm_requests: 0
}

export interface SimulationFrame {
  step: number
  x_m: number
  y_m: number
  robot_height_m: number
  camera_height_m: number
  payload_kg: number
  phase: string
  time_s?: number | null
  object_x_m?: number | null
  object_z_m?: number | null
  lift_extension_m?: number | null
  contact_count?: number
  obstacle_contact?: boolean
  grasp_active?: boolean
}

export interface Run {
  id: string
  status: 'succeeded' | 'failed'
  frames: SimulationFrame[]
  metrics: {
    distance_m: number
    goal_distance_m: number
    steps: number
    final_x_m: number
    energy_used_wh?: number
    energy_remaining_wh?: number
    physics_steps?: number
    simulated_time_s?: number
    max_obstacle_force_n?: number
  }
  reason: string | null
  engine?: 'discrete' | 'mujoco'
  engine_version?: string | null
  scenario?: 'nominal' | 'blocked_path'
  model_description?: string
  model_revision?: string | null
  predicates?: Record<string, boolean>
  execution_snapshot?: { task: TaskSpec; configuration: Configuration; budget: number; validation?: Validation | null; decision_evidence?: DecisionEvidence | null } | null
}

export interface SimulationStatus {
  engines: { id: 'discrete' | 'mujoco'; available: boolean; version: string | null; description: string }[]
  default_engine: 'discrete' | 'mujoco'
}

export interface Health {
  status: string
  relate_version: string
  store_path: string
}

export interface Overrides {
  min_camera_height_m?: number | null
  payload_kg?: number | null
  max_height_m?: number | null
}

export interface AgentStatus {
  provider: 'disabled' | 'codex_cli' | 'openai_responses' | 'ollama'
  enabled: boolean
  available: boolean
  model: string | null
  billing_mode: 'disabled' | 'subscription' | 'api' | 'local'
  reason: string
}

export interface AgentToolCall {
  name: string
  arguments: Record<string, unknown>
  status: 'completed' | 'failed'
  result_summary: string
  duration_ms: number
}

export interface AgentRun {
  id: string
  status: 'planned' | 'infeasible' | 'needs_clarification' | 'unsupported' | 'failed'
  provider: string
  model: string | null
  summary: string
  question: string | null
  interpretation: { task_id: string; overrides: Overrides } | null
  plan: Plan | null
  tool_calls: AgentToolCall[]
  error_code: string | null
  usage?: { input_tokens: number; output_tokens: number; total_tokens: number } | null
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response
  try {
    response = await fetch(`/api${path}`, {
      headers: init?.body ? { 'Content-Type': 'application/json' } : undefined,
      ...init,
    })
  } catch {
    throw new Error('Cannot reach the local API. Check that the server started with ./run.sh.')
  }
  if (!response.ok) {
    const body: unknown = await response.json().catch(() => null)
    const rawDetail: unknown = body && typeof body === 'object' && 'detail' in body ? body.detail : null
    let detail = response.statusText
    if (typeof rawDetail === 'string') detail = rawDetail
    else if (Array.isArray(rawDetail)) detail = rawDetail.map(item => typeof item === 'object' && item && 'msg' in item ? String(item.msg) : JSON.stringify(item)).join('; ')
    else if (rawDetail && typeof rawDetail === 'object') {
      const message = 'message' in rawDetail ? String(rawDetail.message) : ''
      const checks = 'validation' in rawDetail && rawDetail.validation && typeof rawDetail.validation === 'object' && 'checks' in rawDetail.validation && Array.isArray(rawDetail.validation.checks)
        ? rawDetail.validation.checks.filter((check: unknown) => typeof check === 'object' && check && 'passed' in check && !check.passed && 'message' in check).map((check: { message: string }) => check.message).join('; ')
        : ''
      detail = [message, checks].filter(Boolean).join(' · ') || JSON.stringify(rawDetail)
    }
    throw new Error(`${response.status} · ${detail}`)
  }
  return response.json() as Promise<T>
}

export const api = {
  health: () => request<Health>('/health'),
  graph: () => request<HardwareGraph>('/graph'),
  tasks: () => request<TaskSpec[]>('/tasks'),
  plan: (task_id: string, budget: number, overrides: Overrides) =>
    request<Plan>('/plan', { method: 'POST', body: JSON.stringify({ task_id, budget, overrides }) }),
  validate: (task_id: string, budget: number, module_ids: string[], overrides: Overrides) =>
    request<{ validation: Validation; configuration: Configuration | null; decision_evidence?: DecisionEvidence | null }>('/validate', {
      method: 'POST', body: JSON.stringify({ task_id, budget, module_ids, overrides }),
    }),
  execute: (plan_id: string, engine: 'discrete' | 'mujoco', scenario: 'nominal' | 'blocked_path') =>
    request<Run>('/execute', { method: 'POST', body: JSON.stringify({ plan_id, engine, scenario }) }),
  simulationStatus: () => request<SimulationStatus>('/simulation/status'),
  run: (id: string) => request<Run>(`/runs/${encodeURIComponent(id)}`),
  createContext: (plan_id: string, engine: 'discrete' | 'mujoco', scenario: 'nominal' | 'blocked_path') =>
    request<{ context: FaultContext; plan: Plan }>('/contexts', { method: 'POST', body: JSON.stringify({ plan_id, engine, scenario }) }),
  context: (id: string) => request<FaultContext>(`/contexts/${encodeURIComponent(id)}`),
  changeContext: (id: string, expected_revision: number, budget: number, unavailable_module_ids: string[], scenario: 'nominal' | 'blocked_path') =>
    request<FaultContext>(`/contexts/${encodeURIComponent(id)}/changes`, { method: 'POST', body: JSON.stringify({ expected_revision, budget, unavailable_module_ids, scenario }) }),
  replan: (plan_id: string, expected_revision: number, strategy: 'search' | 'fixed_configuration', failed_run_id?: string | null) =>
    request<ReplanResult>('/replan', { method: 'POST', body: JSON.stringify({ plan_id, expected_revision, strategy, failed_run_id: failed_run_id ?? null }) }),
  evaluate: () => request<EvaluationResult>('/evaluations', { method: 'POST', body: JSON.stringify({ suite_id: 'phase4-v1' }) }),
  evaluation: (id: string) => request<EvaluationResult>(`/evaluations/${encodeURIComponent(id)}`),
  agentStatus: () => request<AgentStatus>('/agent/status'),
  agentPlan: (prompt: string, budget: number) =>
    request<AgentRun>('/agent/plan', { method: 'POST', body: JSON.stringify({ prompt, budget }) }),
  agentRun: (id: string) => request<AgentRun>(`/agent/runs/${encodeURIComponent(id)}`),
}
