<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { api } from './api'
import type { AgentRun, AgentStatus, Configuration, DecisionEvidence, EvaluationResult, FaultContext, HardwareGraph, Health, Overrides, Plan, ReplanResult, Run, SimulationStatus, TaskSpec, Validation } from './api'

const health = ref<Health | null>(null)
const healthError = ref('')
const graph = ref<HardwareGraph | null>(null)
const graphError = ref('')
const tasks = ref<TaskSpec[]>([])
const tasksError = ref('')
const mode = ref<'structured' | 'natural'>('structured')
const planSource = ref<'structured' | 'natural'>('structured')
const agentStatus = ref<AgentStatus | null>(null)
const agentStatusError = ref('')
const agentStatusLoading = ref(true)
const agentPrompt = ref('')
const agentBudget = ref<number | null>(null)
const agentResult = ref<AgentRun | null>(null)
const agentResultSignature = ref('')
const agentError = ref('')
const agentPlanning = ref(false)
let requestGeneration = 0
const selectedTaskId = ref('')
const selectedNodeId = ref('')
const budget = ref<number | null>(null)
const cameraHeight = ref<number | null>(null)
const payload = ref<number | null>(null)
const maxHeight = ref<number | null>(null)
const plan = ref<Plan | null>(null)
const planError = ref('')
const planning = ref(false)
const manualValidation = ref<{ validation: Validation; configuration: Configuration | null; decision_evidence?: DecisionEvidence | null } | null>(null)
const validationError = ref('')
const validating = ref(false)
const selectedModuleIds = ref<string[]>([])
const run = ref<Run | null>(null)
const runError = ref('')
const running = ref(false)
const simulationStatus = ref<SimulationStatus | null>(null)
const simulationStatusError = ref('')
const simulationStatusLoading = ref(true)
const selectedEngine = ref<'discrete' | 'mujoco'>('discrete')
const selectedScenario = ref<'nominal' | 'blocked_path'>('nominal')
const faultContext = ref<FaultContext | null>(null)
const originalContextPlan = ref<Plan | null>(null)
const comparisonSourcePlan = ref<Plan | null>(null)
const replanResult = ref<ReplanResult | null>(null)
const contextDraftBudget = ref<number | null>(null)
const contextDraftUnavailable = ref<string[]>([])
const contextDraftScenario = ref<'nominal' | 'blocked_path'>('nominal')
const contextBusy = ref(false)
const contextError = ref('')
const lastFailedRun = ref<{ id: string; planId: string; reason: string; engine: 'discrete' | 'mujoco'; scenario: 'nominal' | 'blocked_path' } | null>(null)
const evaluation = ref<EvaluationResult | null>(null)
const evaluationLoading = ref(false)
const evaluationError = ref('')
const evaluationFilter = ref<'all' | 'engine_comparison' | 'replanning'>('all')
const frameIndex = ref(0)
const playing = ref(false)
const planInputSignature = ref('')
let playbackTimer: ReturnType<typeof setInterval> | null = null

const selectedTask = computed(() => tasks.value.find(task => task.id === selectedTaskId.value) ?? null)
const selectedNode = computed(() => graph.value?.nodes.find(node => node.id === selectedNodeId.value) ?? null)
const selectedNodeEdges = computed(() => graph.value?.edges.filter(edge => edge.source === selectedNodeId.value || edge.target === selectedNodeId.value) ?? [])
const moduleNodes = computed(() => graph.value?.nodes.filter(node => node.kind === 'module') ?? [])
const overrides = computed<Overrides>(() => {
  const result: Overrides = {}
  if (cameraHeight.value !== null) result.min_camera_height_m = cameraHeight.value
  if (payload.value !== null) result.payload_kg = payload.value
  if (maxHeight.value !== null) result.max_height_m = maxHeight.value
  return result
})
const inputSignature = computed(() => JSON.stringify([selectedTaskId.value, budget.value, overrides.value]))
const agentInputSignature = computed(() => JSON.stringify([agentPrompt.value.trim(), agentBudget.value]))
const activeInputSignature = computed(() => planSource.value === 'natural' ? agentInputSignature.value : inputSignature.value)
const agentInputValid = computed(() => agentPrompt.value.trim().length >= 1 && agentPrompt.value.trim().length <= 2000 &&
  agentBudget.value !== null && Number.isFinite(agentBudget.value) && agentBudget.value >= 0)
const agentRequestAllowed = computed(() => Boolean(agentInputValid.value && agentStatus.value?.enabled && agentStatus.value.available && !agentPlanning.value))
const agentResultCurrent = computed(() => agentResultSignature.value === agentInputSignature.value)
const agentResponseIncomplete = computed(() => (agentResult.value?.status === 'planned' || agentResult.value?.status === 'infeasible') && (!agentResult.value.plan || !agentResult.value.interpretation))
const activePlanTaskId = computed(() => planSource.value === 'natural' ? agentResult.value?.interpretation?.task_id ?? plan.value?.task.id ?? '' : selectedTaskId.value)
const agentEffectiveBudget = computed(() => {
  const limit = plan.value?.validation.checks.find(check => check.code === 'budget')?.limit
  return typeof limit === 'number' && Number.isFinite(limit) && limit >= 0 && agentBudget.value !== null
    ? Math.min(limit, agentBudget.value)
    : null
})
const activePlanBudget = computed(() => planSource.value === 'natural' ? agentEffectiveBudget.value : budget.value)
const activePlanOverrides = computed(() => planSource.value === 'natural' ? agentResult.value?.interpretation?.overrides ?? {} : overrides.value)
const inputValid = computed(() => Boolean(selectedTaskId.value && budget.value !== null && Number.isFinite(budget.value) && budget.value >= 0 &&
  [cameraHeight.value, payload.value].every(value => value === null || Number.isFinite(value) && value >= 0) &&
  (maxHeight.value === null || Number.isFinite(maxHeight.value) && maxHeight.value > 0)))
const plannedSelectionSame = computed(() => {
  const original = plan.value?.configuration?.module_ids ?? []
  return JSON.stringify([...original].sort()) === JSON.stringify([...selectedModuleIds.value].sort())
})
const inputUnchanged = computed(() => planSource.value === mode.value && planInputSignature.value === activeInputSignature.value)
const budgetFailure = computed(() => plan.value?.validation.checks.some(check => !check.passed && /budget|cost/i.test(check.code)) ?? false)
const fixedBaselineFailed = computed(() => Boolean(replanResult.value?.strategy === 'fixed_configuration' && replanResult.value.status === 'infeasible' && plan.value?.id === replanResult.value.plan.id))
const activeValidation = computed(() => manualValidation.value?.validation ?? (plannedSelectionSame.value && inputUnchanged.value ? plan.value?.validation : null))
const activeConfiguration = computed(() => manualValidation.value?.configuration ?? (plannedSelectionSame.value && inputUnchanged.value ? plan.value?.configuration : null))
const activeDecisionEvidence = computed(() => manualValidation.value ? manualValidation.value.decision_evidence ?? null : plannedSelectionSame.value && inputUnchanged.value ? plan.value?.decision_evidence ?? null : null)
const contextDraftDirty = computed(() => Boolean(faultContext.value && (contextDraftBudget.value !== faultContext.value.budget ||
  contextDraftScenario.value !== faultContext.value.scenario ||
  JSON.stringify([...contextDraftUnavailable.value].sort()) !== JSON.stringify([...faultContext.value.unavailable_module_ids].sort()))))
const contextRevisionCurrent = computed(() => !plan.value?.context_id || Boolean(faultContext.value?.id === plan.value.context_id && faultContext.value.revision === plan.value.context_revision))
const canCreateContext = computed(() => Boolean(plan.value && !plan.value.context_id && !faultContext.value && inputUnchanged.value && engineAvailable.value && !running.value && !contextBusy.value))
const canValidate = computed(() => Boolean(!faultContext.value && plan.value && activePlanTaskId.value && activePlanBudget.value !== null && Number.isFinite(activePlanBudget.value) && activePlanBudget.value >= 0 &&
  (planSource.value === 'structured' ? mode.value === 'structured' && inputValid.value : mode.value === 'natural' && inputUnchanged.value)))
const engineAvailable = computed(() => simulationStatus.value?.engines.some(engine => engine.id === selectedEngine.value && engine.available) ?? false)
const canExecute = computed(() => Boolean(plan.value?.status === 'feasible' && plan.value.validation.valid && plannedSelectionSame.value && inputUnchanged.value && (!manualValidation.value || manualValidation.value.validation.valid) && engineAvailable.value && contextRevisionCurrent.value && !contextDraftDirty.value && !contextBusy.value && !running.value))
const currentFrame = computed(() => run.value?.frames[frameIndex.value] ?? null)
const activeRunEngine = computed(() => run.value?.engine ?? (run.value ? 'discrete' : selectedEngine.value))
const activeRunScenario = computed(() => run.value?.scenario ?? (run.value ? 'nominal' : selectedScenario.value))
const usePhysicsView = computed(() => activeRunEngine.value === 'mujoco')
const executionTask = computed(() => run.value?.execution_snapshot?.task ?? plan.value?.task ?? null)
const executionConfiguration = computed(() => run.value?.execution_snapshot?.configuration ?? plan.value?.configuration ?? null)
const maxFrameX = computed(() => Math.max(1, run.value?.metrics.goal_distance_m ?? plan.value?.task.goal_distance_m ?? 0,
  selectedScenario.value === 'blocked_path' && usePhysicsView.value ? 2.1 : 0,
  ...((run.value?.frames ?? []).map(frame => frame.x_m)),
  ...((run.value?.frames ?? []).map(frame => frame.object_x_m ?? 0))))
const goalX = computed(() => run.value ? 72 + Math.max(0, Math.min(1, run.value.metrics.goal_distance_m / maxFrameX.value)) * 606 : 678)
const robotX = computed(() => currentFrame.value ? 72 + Math.max(0, Math.min(1, currentFrame.value.x_m / maxFrameX.value)) * 606 : 72)
const robotY = computed(() => currentFrame.value ? 209 - Math.max(-1, Math.min(1, currentFrame.value.y_m)) * 30 : 209)
const robotBodyHeight = computed(() => currentFrame.value ? Math.max(20, Math.min(100, currentFrame.value.robot_height_m * 48)) : 40)
const maxWorldZ = computed(() => Math.max(1.8, executionTask.value?.max_height_m ?? 0,
  ...((run.value?.frames ?? []).map(frame => frame.robot_height_m)),
  ...((run.value?.frames ?? []).map(frame => frame.camera_height_m)),
  ...((run.value?.frames ?? []).map(frame => (frame.object_z_m ?? 0) + 0.08))))
const worldScaleZ = computed(() => 175 / maxWorldZ.value)
const baseHeightM = computed(() => executionConfiguration.value?.modules.find(module => module.kind === 'mobile_base')?.height_m ?? 0)
const baseBodyHeight = computed(() => currentFrame.value ? Math.max(1, baseHeightM.value * worldScaleZ.value) : 0)
const robotEnvelopeY = computed(() => currentFrame.value ? 236 - currentFrame.value.robot_height_m * worldScaleZ.value : 236)
const hasCamera = computed(() => Boolean(currentFrame.value && currentFrame.value.camera_height_m > 0 && executionConfiguration.value?.modules.some(module => module.kind === 'camera')))
const sideCameraY = computed(() => currentFrame.value ? 236 - currentFrame.value.camera_height_m * worldScaleZ.value : 236)
const sideObjectX = computed(() => currentFrame.value?.object_x_m === null || currentFrame.value?.object_x_m === undefined ? null : 72 + Math.max(0, Math.min(1, currentFrame.value.object_x_m / maxFrameX.value)) * 606)
const sideObjectY = computed(() => currentFrame.value?.object_z_m === null || currentFrame.value?.object_z_m === undefined ? null : 236 - currentFrame.value.object_z_m * worldScaleZ.value)
const sideObjectSize = computed(() => Math.max(8, 0.16 * worldScaleZ.value))
const wallX = computed(() => 72 + (2 / maxFrameX.value) * 606)
const wallWidth = computed(() => Math.max(5, (0.2 / maxFrameX.value) * 606))
const passageX = computed(() => 72 + (2 / maxFrameX.value) * 606)
const passageWidth = computed(() => (1 / maxFrameX.value) * 606)
const passageBottomY = computed(() => 236 - (executionTask.value?.max_height_m ?? 0) * worldScaleZ.value)
const graphCounts = computed(() => ({
  modules: moduleNodes.value.length,
  capabilities: graph.value?.nodes.filter(node => node.kind === 'capability').length ?? 0,
  interfaces: graph.value?.nodes.filter(node => node.kind === 'interface').length ?? 0,
}))
const visibleEvaluationRows = computed(() => evaluation.value?.rows.filter(row => evaluationFilter.value === 'all' || row.category === evaluationFilter.value) ?? [])
const headlineMetricKeys = [
  'suite_coverage',
  'engine_comparison.direct.discrete.task_success',
  'engine_comparison.direct.mujoco.task_success',
  'replanning.fixed_configuration.planning_feasible',
  'replanning.search.planning_feasible',
  'replanning.fixed_configuration.recovery',
  'replanning.search.recovery',
  'replanning.search.recovery_coverage',
]
const headlineMetrics = computed(() => headlineMetricKeys.flatMap(key => evaluation.value?.metrics[key] ? [[key, evaluation.value.metrics[key]!] as const] : []))
const otherMetrics = computed(() => Object.entries(evaluation.value?.metrics ?? {}).filter(([key]) => !headlineMetricKeys.includes(key)))

const graphLayout = computed(() => {
  const nodes = graph.value?.nodes ?? []
  const columns = ['task', 'capability', 'module', 'interface']
  const positions = new Map<string, { x: number; y: number }>()
  for (const [columnIndex, kind] of columns.entries()) {
    const items = nodes.filter(node => node.kind === kind)
    const x = [72, 279, 514, 744][columnIndex] ?? 744
    const gap = Math.min(65, 380 / Math.max(1, items.length))
    const start = 225 - (items.length - 1) * gap / 2
    items.forEach((node, index) => positions.set(node.id, { x, y: start + index * gap }))
  }
  const other = nodes.filter(node => !columns.includes(node.kind))
  other.forEach((node, index) => positions.set(node.id, { x: 744, y: 27 + index * 35 }))
  return { positions, nodes, edges: graph.value?.edges ?? [] }
})

function edgePath(source: string, target: string): string {
  const a = graphLayout.value.positions.get(source)
  const b = graphLayout.value.positions.get(target)
  if (!a || !b) return ''
  const direction = b.x >= a.x ? 1 : -1
  const startX = a.x + direction * 66
  const endX = b.x - direction * 66
  const midX = (startX + endX) / 2
  return `M ${startX} ${a.y} C ${midX} ${a.y}, ${midX} ${b.y}, ${endX} ${b.y}`
}

function nodeColor(kind: string): string {
  return ({ task: '#9a82e8', capability: '#51cfc0', module: '#f8bc72', interface: '#8bb4eb' } as Record<string, string>)[kind] ?? '#8191a3'
}

function focusGraphNode(id: string) {
  if (graph.value?.nodes.some(node => node.id === id)) selectedNodeId.value = id
}

function valueText(value: unknown): string {
  if (Array.isArray(value)) return value.join(', ')
  if (value && typeof value === 'object') return JSON.stringify(value)
  if (value === null || value === undefined) return '—'
  return String(value)
}

function compactNumber(value: number | undefined, digits = 2): string {
  if (typeof value !== 'number' || !Number.isFinite(value)) return '—'
  return digits === 0 ? value.toFixed(0) : value.toFixed(digits).replace(/\.0+$/, '').replace(/(\.\d*?)0+$/, '$1')
}

function planBudget(item: Plan | null): number | undefined {
  const limit = item?.validation.checks.find(check => check.code === 'budget')?.limit
  return typeof limit === 'number' && Number.isFinite(limit) ? limit : undefined
}

function metricLabel(key: string): string {
  const labels: Record<string, string> = {
    suite_coverage: 'Suite coverage', engine_comparison: 'Engine comparison', replanning: 'Replanning', direct: 'Direct plan',
    fixed_configuration: 'Fixed configuration', search: 'Search', discrete: 'Discrete', mujoco: 'MuJoCo',
    planning_feasible: 'Planning feasibility', execution_succeeded: 'Simulation success', task_success: 'Success across all cases',
    gate_blocked: 'Blocked before execution', recovery: 'Recovery success', recovery_coverage: 'Recovery coverage',
  }
  return key.split('.').map(part => labels[part] ?? part.replaceAll('_', ' ')).join(' / ')
}

function metricValue(metric: { value: number | null }): string {
  return metric.value === null ? 'Incomplete or unavailable' : `${(metric.value * 100).toFixed(1)}%`
}

function evaluationOutcome(row: EvaluationResult['rows'][number]): string {
  if (row.gate_blocked) return 'Blocked before execution'
  if (!row.plan_feasible) return 'Plan infeasible'
  if (!row.execution_attempted) return 'Execution skipped'
  if (row.run?.status === 'succeeded') return 'Simulation succeeded'
  if (row.run?.status === 'failed') return 'Simulation failed'
  return 'No execution result'
}

function optionalNumber(event: Event): number | null {
  const text = (event.target as HTMLInputElement).value
  return text === '' ? null : Number(text)
}

function stageLabel(stage: string): string {
  return ({ interpreted: 'Task interpretation', capabilities_identified: 'Capability identification', graph_queried: 'Graph query', configuration_proposed: 'Configuration proposal', constraints_validated: 'Constraint validation', simulated: 'Simulation', evaluated: 'Result evaluation', replanning: 'Replanning' } as Record<string, string>)[stage] ?? stage.replaceAll('_', ' ')
}

function resetFaultLab() {
  faultContext.value = null
  originalContextPlan.value = null
  comparisonSourcePlan.value = null
  replanResult.value = null
  contextDraftBudget.value = null
  contextDraftUnavailable.value = []
  contextDraftScenario.value = 'nominal'
  contextError.value = ''
  lastFailedRun.value = null
}

function selectTask(task: TaskSpec) {
  if (faultContext.value) return
  requestGeneration += 1
  resetFaultLab()
  selectedTaskId.value = task.id
  budget.value = task.default_budget
  cameraHeight.value = null
  payload.value = null
  maxHeight.value = null
  plan.value = null
  planError.value = ''
  manualValidation.value = null
  selectedModuleIds.value = []
  run.value = null
  runError.value = ''
  stopPlayback()
}

async function loadInitial() {
  const [healthResult, graphResult, tasksResult, agentStatusResult, simulationStatusResult] = await Promise.allSettled([api.health(), api.graph(), api.tasks(), api.agentStatus(), api.simulationStatus()])
  if (healthResult.status === 'fulfilled') health.value = healthResult.value
  else healthError.value = errorMessage(healthResult.reason)
  if (graphResult.status === 'fulfilled') graph.value = graphResult.value
  else graphError.value = errorMessage(graphResult.reason)
  if (tasksResult.status === 'fulfilled') {
    tasks.value = tasksResult.value
    if (tasks.value.length) selectTask(tasks.value[0]!)
  } else tasksError.value = errorMessage(tasksResult.reason)
  if (agentStatusResult.status === 'fulfilled') agentStatus.value = agentStatusResult.value
  else agentStatusError.value = errorMessage(agentStatusResult.reason)
  agentStatusLoading.value = false
  if (simulationStatusResult.status === 'fulfilled') {
    simulationStatus.value = simulationStatusResult.value
    const preferred = simulationStatus.value.engines.find(engine => engine.id === simulationStatus.value?.default_engine && engine.available)
    selectedEngine.value = preferred?.id ?? simulationStatus.value.engines.find(engine => engine.available)?.id ?? 'discrete'
  } else simulationStatusError.value = errorMessage(simulationStatusResult.reason)
  simulationStatusLoading.value = false
}

function errorMessage(error: unknown): string { return error instanceof Error ? error.message : String(error) }

function switchMode(next: 'structured' | 'natural') {
  if (faultContext.value) return
  if (mode.value === next) return
  requestGeneration += 1
  resetFaultLab()
  mode.value = next
  plan.value = null
  planError.value = ''
  agentResult.value = null
  agentError.value = ''
  manualValidation.value = null
  selectedModuleIds.value = []
  run.value = null
  runError.value = ''
  stopPlayback()
}

async function refreshAgentStatus() {
  agentStatusLoading.value = true
  agentStatusError.value = ''
  try { agentStatus.value = await api.agentStatus() }
  catch (error) { agentStatus.value = null; agentStatusError.value = errorMessage(error) }
  finally { agentStatusLoading.value = false }
}

function selectEngine(engine: 'discrete' | 'mujoco') {
  if (faultContext.value || selectedEngine.value === engine || !simulationStatus.value?.engines.some(option => option.id === engine && option.available)) return
  selectedEngine.value = engine
  selectedScenario.value = 'nominal'
  run.value = null
  runError.value = ''
  stopPlayback()
}

function selectScenario(scenario: 'nominal' | 'blocked_path') {
  if (faultContext.value || selectedScenario.value === scenario || (scenario === 'blocked_path' && selectedEngine.value !== 'mujoco')) return
  selectedScenario.value = scenario
  run.value = null
  runError.value = ''
  stopPlayback()
}

function syncContextDraft(context: FaultContext) {
  contextDraftBudget.value = context.budget
  contextDraftUnavailable.value = [...context.unavailable_module_ids]
  contextDraftScenario.value = context.scenario
}

function toggleUnavailable(id: string) {
  if (!faultContext.value || contextBusy.value) return
  contextDraftUnavailable.value = contextDraftUnavailable.value.includes(id)
    ? contextDraftUnavailable.value.filter(item => item !== id)
    : [...contextDraftUnavailable.value, id]
}

async function createFaultContext() {
  if (!canCreateContext.value || !plan.value) return
  contextBusy.value = true
  contextError.value = ''
  const sourcePlanId = plan.value.id
  const signature = activeInputSignature.value
  try {
    const result = await api.createContext(sourcePlanId, selectedEngine.value, selectedScenario.value)
    if (plan.value?.id !== sourcePlanId || signature !== activeInputSignature.value) return
    faultContext.value = result.context
    originalContextPlan.value = result.plan
    plan.value = result.plan
    selectedModuleIds.value = [...(result.plan.configuration?.module_ids ?? [])]
    selectedEngine.value = result.context.engine
    selectedScenario.value = result.context.scenario
    syncContextDraft(result.context)
    run.value = null
    stopPlayback()
  } catch (error) {
    if (plan.value?.id === sourcePlanId) contextError.value = errorMessage(error)
  } finally { contextBusy.value = false }
}

async function persistContextDraft(): Promise<FaultContext | null> {
  const current = faultContext.value
  if (!current || contextDraftBudget.value === null || !Number.isFinite(contextDraftBudget.value) || contextDraftBudget.value < 0) return null
  const updated = await api.changeContext(current.id, current.revision, contextDraftBudget.value,
    [...contextDraftUnavailable.value], contextDraftScenario.value)
  if (faultContext.value?.id !== current.id || faultContext.value.revision !== current.revision) return null
  faultContext.value = updated
  selectedScenario.value = updated.scenario
  syncContextDraft(updated)
  replanResult.value = null
  run.value = null
  stopPlayback()
  return updated
}

async function saveContextOnly() {
  if (!faultContext.value || !contextDraftDirty.value || contextBusy.value) return
  contextBusy.value = true
  contextError.value = ''
  try { await persistContextDraft() }
  catch (error) { contextError.value = errorMessage(error) }
  finally { contextBusy.value = false }
}

async function replanInContext(strategy: 'search' | 'fixed_configuration', applyChanges: boolean) {
  if (!faultContext.value || !plan.value || contextBusy.value) return
  if (applyChanges && (contextDraftBudget.value === null || !Number.isFinite(contextDraftBudget.value) || contextDraftBudget.value < 0)) return
  if (strategy === 'fixed_configuration' && !originalContextPlan.value?.configuration) return
  contextBusy.value = true
  contextError.value = ''
  const activePlanId = plan.value.id
  const source = strategy === 'fixed_configuration' ? originalContextPlan.value! : plan.value
  try {
    let current: FaultContext | null = faultContext.value
    if (applyChanges && contextDraftDirty.value) current = await persistContextDraft()
    if (!current || faultContext.value?.id !== current.id || faultContext.value.revision !== current.revision) return
    const failedRunId = lastFailedRun.value?.planId === source.id && lastFailedRun.value.engine === current.engine && lastFailedRun.value.scenario === current.scenario
      ? lastFailedRun.value.id : null
    const result = await api.replan(source.id, current.revision, strategy, failedRunId)
    if (faultContext.value?.id !== current.id || faultContext.value.revision !== current.revision || plan.value?.id !== activePlanId) return
    comparisonSourcePlan.value = source
    replanResult.value = result
    plan.value = result.plan
    selectedModuleIds.value = [...(result.plan.configuration?.module_ids ?? [])]
    manualValidation.value = null
    run.value = null
    lastFailedRun.value = null
    stopPlayback()
  } catch (error) { contextError.value = errorMessage(error) }
  finally { contextBusy.value = false }
}

async function runEvaluationSuite() {
  if (evaluationLoading.value) return
  evaluationLoading.value = true
  evaluationError.value = ''
  evaluation.value = null
  try { evaluation.value = await api.evaluate() }
  catch (error) { evaluationError.value = errorMessage(error) }
  finally { evaluationLoading.value = false }
}

async function reloadEvaluation() {
  if (!evaluation.value || evaluationLoading.value) return
  const id = evaluation.value.id
  evaluationLoading.value = true
  evaluationError.value = ''
  try { evaluation.value = await api.evaluation(id) }
  catch (error) { evaluationError.value = errorMessage(error) }
  finally { evaluationLoading.value = false }
}

function leaveFaultLab() {
  if (!faultContext.value || contextBusy.value) return
  resetFaultLab()
  plan.value = null
  manualValidation.value = null
  selectedModuleIds.value = []
  run.value = null
  runError.value = ''
  stopPlayback()
}

async function createPlan() {
  if (faultContext.value || mode.value !== 'structured' || !inputValid.value || budget.value === null) return
  resetFaultLab()
  const generation = ++requestGeneration
  planSource.value = 'structured'
  planning.value = true
  planError.value = ''
  plan.value = null
  manualValidation.value = null
  selectedModuleIds.value = []
  run.value = null
  runError.value = ''
  stopPlayback()
  const signature = inputSignature.value
  try {
    const result = await api.plan(selectedTaskId.value, budget.value, overrides.value)
    if (generation !== requestGeneration || mode.value !== 'structured' || signature !== inputSignature.value) return
    plan.value = result
    planInputSignature.value = signature
    selectedModuleIds.value = [...(result.configuration?.module_ids ?? [])]
  } catch (error) { if (generation === requestGeneration && mode.value === 'structured' && signature === inputSignature.value) planError.value = errorMessage(error) }
  finally { planning.value = false }
}

async function createAgentPlan() {
  if (faultContext.value || mode.value !== 'natural' || !agentRequestAllowed.value || agentBudget.value === null) return
  resetFaultLab()
  const generation = ++requestGeneration
  const signature = agentInputSignature.value
  const prompt = agentPrompt.value.trim()
  const budgetLimit = agentBudget.value
  agentPlanning.value = true
  agentError.value = ''
  agentResult.value = null
  plan.value = null
  manualValidation.value = null
  selectedModuleIds.value = []
  run.value = null
  runError.value = ''
  stopPlayback()
  try {
    const result = await api.agentPlan(prompt, budgetLimit)
    if (generation !== requestGeneration || mode.value !== 'natural' || signature !== agentInputSignature.value) return
    agentResult.value = result
    agentResultSignature.value = signature
    // An infeasible plan is displayed for its evidence, not authorized for execution.
    if ((result.status === 'planned' || result.status === 'infeasible') && result.plan && result.interpretation) {
      planSource.value = 'natural'
      plan.value = result.plan
      planInputSignature.value = signature
      selectedModuleIds.value = [...(result.plan.configuration?.module_ids ?? [])]
    } else if (result.status === 'planned' || result.status === 'infeasible') {
      agentError.value = `The server returned ${result.status} but omitted the plan or task interpretation. Validation and execution are unavailable.`
    }
  } catch (error) { if (generation === requestGeneration && mode.value === 'natural' && signature === agentInputSignature.value) agentError.value = errorMessage(error) }
  finally { agentPlanning.value = false }
}

async function retryWithBudget() {
  if (budget.value === null) return
  budget.value = Math.max(selectedTask.value?.default_budget ?? 0, Math.ceil(budget.value * 1.5), budget.value + 100)
  await createPlan()
}

function toggleModule(id: string) {
  if (faultContext.value) return
  selectedModuleIds.value = selectedModuleIds.value.includes(id)
    ? selectedModuleIds.value.filter(item => item !== id)
    : [...selectedModuleIds.value, id]
  manualValidation.value = null
  validationError.value = ''
  run.value = null
  stopPlayback()
}

async function validateSelection() {
  if (!canValidate.value || activePlanBudget.value === null) return
  validating.value = true
  validationError.value = ''
  manualValidation.value = null
  run.value = null
  stopPlayback()
  const signature = activeInputSignature.value
  const moduleSignature = JSON.stringify([...selectedModuleIds.value].sort())
  try {
    const result = await api.validate(activePlanTaskId.value, activePlanBudget.value, selectedModuleIds.value, activePlanOverrides.value)
    if (signature === activeInputSignature.value && mode.value === planSource.value && moduleSignature === JSON.stringify([...selectedModuleIds.value].sort())) manualValidation.value = result
  }
  catch (error) { if (signature === activeInputSignature.value && mode.value === planSource.value && moduleSignature === JSON.stringify([...selectedModuleIds.value].sort())) validationError.value = errorMessage(error) }
  finally { validating.value = false }
}

async function tryIncompatible() {
  if (faultContext.value) return
  const example = ['base_compact', 'controller_basic', 'battery_12v', 'camera_usb']
  selectedModuleIds.value = example.filter(id => moduleNodes.value.some(node => node.id === id))
  await validateSelection()
}

async function executePlan() {
  if (!canExecute.value || !plan.value) return
  running.value = true
  runError.value = ''
  run.value = null
  stopPlayback()
  const planId = plan.value.id
  const signature = activeInputSignature.value
  const moduleSignature = JSON.stringify([...selectedModuleIds.value].sort())
  const requestedEngine = selectedEngine.value
  const requestedScenario = selectedScenario.value
  const requestedContextId = faultContext.value?.id ?? null
  const requestedContextRevision = faultContext.value?.revision ?? null
  try {
    const result = await api.execute(planId, requestedEngine, requestedScenario)
    if (signature !== activeInputSignature.value || mode.value !== planSource.value || moduleSignature !== JSON.stringify([...selectedModuleIds.value].sort()) || planId !== plan.value?.id || requestedEngine !== selectedEngine.value || requestedScenario !== selectedScenario.value || requestedContextId !== (faultContext.value?.id ?? null) || requestedContextRevision !== (faultContext.value?.revision ?? null)) return
    if (requestedEngine === 'mujoco' && (result.engine !== 'mujoco' || result.scenario !== requestedScenario)) {
      runError.value = 'The server response did not match the requested MuJoCo engine and scenario. Results are unavailable.'
      return
    }
    run.value = result
    if (result.status === 'failed') lastFailedRun.value = { id: result.id, planId, reason: result.reason ?? 'Simulation failed', engine: result.engine ?? requestedEngine, scenario: result.scenario ?? requestedScenario }
    frameIndex.value = 0
    if (run.value.frames.length > 1) startPlayback()
  } catch (error) { if (signature === activeInputSignature.value && mode.value === planSource.value && planId === plan.value?.id && requestedContextId === (faultContext.value?.id ?? null) && requestedContextRevision === (faultContext.value?.revision ?? null)) runError.value = errorMessage(error) }
  finally { running.value = false }
}

function stopPlayback() {
  playing.value = false
  if (playbackTimer) clearInterval(playbackTimer)
  playbackTimer = null
}

function startPlayback() {
  if (!run.value?.frames.length) return
  stopPlayback()
  if (frameIndex.value >= run.value.frames.length - 1) frameIndex.value = 0
  playing.value = true
  playbackTimer = setInterval(() => {
    if (!run.value || frameIndex.value >= run.value.frames.length - 1) { stopPlayback(); return }
    frameIndex.value += 1
  }, 360)
}

function scrubFrame(event: Event) {
  stopPlayback()
  frameIndex.value = Number((event.target as HTMLInputElement).value)
}

watch([budget, cameraHeight, payload, maxHeight], () => {
  requestGeneration += 1
  manualValidation.value = null
  run.value = null
  stopPlayback()
})

watch([agentPrompt, agentBudget], () => {
  requestGeneration += 1
  manualValidation.value = null
  run.value = null
  stopPlayback()
})

onMounted(loadInitial)
onUnmounted(stopPlayback)
</script>

<template>
  <div class="app-shell">
    <header class="topbar">
      <div class="brand">
        <span class="brand-mark"><span></span><span></span><span></span><span></span></span>
        <span class="brand-name">EMBODIMENT<span> / </span>ROUTER</span>
        <span class="brand-sub">CONTROL CONSOLE</span>
      </div>
      <div class="topbar-right">
        <span class="version">PHASE / 04</span>
        <span class="connection" :class="health ? 'online' : 'offline'"><i></i>{{ health ? 'RELATE CONNECTED' : healthError ? 'API OFFLINE' : 'CONNECTING' }}</span>
      </div>
    </header>

    <main class="main-content">
      <section class="intro-row">
        <div>
          <div class="eyebrow"><span class="eyebrow-line"></span> ROBOT EMBODIMENT ENGINE</div>
          <h1>From task to robot configuration<span class="title-period">.</span></h1>
          <p>Discover capabilities in a hardware graph, check physical constraints, and replay warehouse simulations.</p>
        </div>
        <div class="system-readout">
          <div><span>DATA SOURCE</span><strong>RELATE GRAPH</strong></div>
          <div><span>PLANNER</span><strong>{{ mode === 'structured' ? 'DETERMINISTIC MVP' : 'AGENT + VALIDATION' }}</strong></div>
          <div><span>SIMULATION</span><strong>2D / SERVER FRAMES</strong></div>
        </div>
      </section>

      <div v-if="healthError" class="global-alert"><span>Connection error</span>{{ healthError }}</div>

      <div class="dashboard-grid">
        <section class="panel task-panel">
          <div class="panel-heading"><div><span class="section-index">01 / MISSION</span><h2>Task setup</h2></div><span class="heading-icon">⌘</span></div>
          <div class="mode-tabs" role="tablist" aria-label="Planning mode">
            <button role="tab" :aria-selected="mode === 'structured'" :class="{ active: mode === 'structured' }" :disabled="!!faultContext" @click="switchMode('structured')">Structured task</button>
            <button role="tab" :aria-selected="mode === 'natural'" :class="{ active: mode === 'natural' }" :disabled="!!faultContext" @click="switchMode('natural')">Natural-language agent</button>
          </div>
          <div v-if="faultContext" class="scope-note">Task inputs are fixed during an experiment. Change the budget, module availability, and scenario in Fault Lab below.</div>
          <template v-if="mode === 'structured'">
            <p class="panel-lead">Select a warehouse task, then set its budget and physical constraints.</p>
            <div class="scope-note">Deterministic capability mapping · No model calls</div>
            <div v-if="tasksError" class="inline-error">{{ tasksError }}</div>
            <div v-else-if="!tasks.length" class="empty-state">Loading tasks…</div>
            <div v-else class="task-list">
              <button v-for="(task, index) in tasks" :key="task.id" class="task-card" :class="{ active: selectedTaskId === task.id }" :disabled="!!faultContext" @click="selectTask(task)">
                <span class="task-index">0{{ index + 1 }}</span>
                <span class="task-copy"><strong>{{ task.label }}</strong><small>{{ task.description }}</small></span>
                <span class="task-arrow">↗</span>
              </button>
            </div>
            <div class="fields">
              <label class="field"><span>Budget limit <em>synthetic USD</em></span><input :value="budget ?? ''" type="number" min="0" step="1" :disabled="!selectedTask || !!faultContext" @input="budget = optionalNumber($event)" /></label>
              <div class="field-pair">
                <label class="field"><span>Minimum camera height <em>m</em></span><input :value="cameraHeight ?? ''" type="number" min="0" step="0.1" placeholder="Task default" :disabled="!selectedTask || !!faultContext" @input="cameraHeight = optionalNumber($event)" /></label>
                <label class="field"><span>Payload <em>kg</em></span><input :value="payload ?? ''" type="number" min="0" step="0.1" placeholder="Task default" :disabled="!selectedTask || !!faultContext" @input="payload = optionalNumber($event)" /></label>
              </div>
              <label class="field"><span>Maximum robot height <em>m</em></span><input :value="maxHeight ?? ''" type="number" min="0.01" step="0.1" placeholder="Task default" :disabled="!selectedTask || !!faultContext" @input="maxHeight = optionalNumber($event)" /></label>
            </div>
            <button class="primary-button" :disabled="!inputValid || planning || !!faultContext" @click="createPlan"><span>{{ planning ? 'Searching and validating…' : 'Generate configuration' }}</span><span>→</span></button>
            <div v-if="!inputValid && selectedTask" class="field-hint">Budget, camera height, and payload must be nonnegative. Maximum robot height must be greater than zero.</div>
            <div v-if="planError" class="inline-error">{{ planError }}</div>
          </template>
          <template v-else>
            <p class="panel-lead">Describe a warehouse goal in plain language. The model interprets the goal and proposes a plan. The backend independently validates and executes it.</p>
            <div class="agent-status" :class="agentStatus?.enabled && agentStatus.available ? 'ready' : 'unavailable'">
              <div class="agent-status-heading"><span class="agent-status-indicator"></span><strong>{{ agentStatusLoading ? 'Checking model status…' : agentStatus?.enabled && agentStatus.available ? 'API configured' : 'Model unavailable' }}</strong><button :disabled="agentStatusLoading" @click="refreshAgentStatus">Refresh status</button></div>
              <template v-if="agentStatus"><div class="agent-provider"><span>PROVIDER</span><strong>{{ agentStatus.provider }}</strong><span>MODEL</span><strong>{{ agentStatus.model || 'Unconfigured' }}</strong><span>BILLING</span><strong>{{ agentStatus.billing_mode }}</strong></div><p v-if="agentStatus.reason">{{ agentStatus.reason }}</p><p v-if="!agentStatus.enabled || !agentStatus.available">If you just saved .env, restart the server and refresh this status.</p></template>
              <p v-else-if="agentStatusError">{{ agentStatusError }}</p>
            </div>
            <label class="field agent-prompt-field"><span>Task goal <em>Plain language · 1–2,000 characters</em></span><textarea v-model="agentPrompt" maxlength="2000" rows="5" placeholder="Example: Inspect high shelves with the camera at least 1.3 meters above the floor." spellcheck="false" :disabled="!!faultContext"></textarea><small>{{ agentPrompt.trim().length }} / 2000</small></label>
            <label class="field"><span>Hard budget cap <em>synthetic USD</em></span><input :value="agentBudget ?? ''" type="number" min="0" step="1" placeholder="Enter a budget" :disabled="!!faultContext" @input="agentBudget = optionalNumber($event)" /></label>
            <div class="scope-note agent-scope">The server enforces this cap. The model cannot raise it or start execution.</div>
            <button class="primary-button" :disabled="!agentRequestAllowed || !!faultContext" @click="createAgentPlan"><span>{{ agentPlanning ? 'Agent is planning…' : 'Request agent plan' }}</span><span>→</span></button>
            <div v-if="!agentInputValid && (agentPrompt || agentBudget !== null)" class="field-hint">Enter a goal of 1–2,000 characters and a nonnegative budget.</div>
            <div v-if="agentError" class="inline-error">{{ agentError }}</div>
            <div v-if="agentResult" class="agent-outcome" :class="agentResult.status"><div class="agent-outcome-heading"><strong>{{ agentResponseIncomplete ? 'Incomplete planning response' : ({ planned: 'Planning complete', infeasible: 'No feasible configuration under these constraints', needs_clarification: 'Clarification needed', unsupported: 'Unsupported task', failed: 'Planning failed' } as Record<string, string>)[agentResult.status] }}</strong><small>{{ agentResult.provider }}{{ agentResult.model ? ` / ${agentResult.model}` : '' }}</small></div><p>{{ agentResult.summary }}</p><p v-if="agentResult.question" class="agent-question">{{ agentResult.question }}</p><small v-if="agentResult.error_code">Error code: {{ agentResult.error_code }}</small><small v-if="agentResult.interpretation">Interpreted task: {{ agentResult.interpretation.task_id }} · Constraints {{ valueText(agentResult.interpretation.overrides) }}</small><small v-if="agentResult.plan && agentEffectiveBudget !== null">Effective budget: {{ compactNumber(agentEffectiveBudget, 0) }} synthetic USD (including limits stated in the goal)</small><small v-if="agentResult.usage">Token usage: input {{ agentResult.usage.input_tokens }} / output {{ agentResult.usage.output_tokens }} / total {{ agentResult.usage.total_tokens }}</small><small v-if="!agentResultCurrent">Inputs changed. Generate a new plan before executing.</small></div>
          </template>
          <div v-if="plan" class="plan-summary" :class="plan.status"><span class="status-dot"></span><div><strong>{{ plan.status === 'feasible' ? 'Feasible configuration found' : fixedBaselineFailed ? 'Original configuration failed the current constraints' : 'No feasible configuration under these constraints' }}</strong><small>{{ fixedBaselineFailed ? 'The original configuration was checked. Search for a new plan to try alternative modules.' : `Evaluated ${plan.alternatives_evaluated} candidate assemblies · ${plan.validation.checks.length} constraint checks` }}</small></div></div>
          <button v-if="mode === 'structured' && plan?.status === 'infeasible' && budgetFailure && !faultContext" class="text-button budget-retry" @click="retryWithBudget">Raise budget and retry ↗</button>
        </section>

        <section class="panel graph-panel">
          <div class="panel-heading"><div><span class="section-index">02 / DISCOVERY</span><h2>Hardware Graph</h2></div><span class="graph-count">{{ graphCounts.modules }} modules · {{ graphCounts.capabilities }} capabilities</span></div>
          <p class="panel-lead">Select a node to inspect properties and relationships stored in Relate.</p>
          <div v-if="graphError" class="inline-error">{{ graphError }}</div>
          <div v-else-if="!graph" class="graph-empty">Loading the Relate graph…</div>
          <div v-else-if="!graph.nodes.length" class="graph-empty">The graph is empty. Initialize the catalog first.</div>
          <template v-else>
            <div class="graph-canvas">
              <svg viewBox="0 0 820 452" role="img" aria-label="Hardware capability relationship graph">
                <g class="graph-grid"><path v-for="x in [0, 40, 80, 120, 160, 200, 240, 280, 320, 360, 400, 440, 480, 520, 560, 600, 640, 680, 720, 760, 800]" :key="`x${x}`" :d="`M ${x} 0 V 452`" /><path v-for="y in [0, 40, 80, 120, 160, 200, 240, 280, 320, 360, 400, 440]" :key="`y${y}`" :d="`M 0 ${y} H 820`" /></g>
                <g v-for="edge in graphLayout.edges" :key="`${edge.source}-${edge.type}-${edge.target}`" class="graph-edge" :class="{ highlighted: selectedNodeId && (edge.source === selectedNodeId || edge.target === selectedNodeId), muted: selectedNodeId && edge.source !== selectedNodeId && edge.target !== selectedNodeId }"><path :d="edgePath(edge.source, edge.target)" /><title>{{ edge.source }} — {{ edge.type }} → {{ edge.target }}</title></g>
                <g v-for="node in graphLayout.nodes" :key="node.id" class="graph-node" :class="{ selected: selectedNodeId === node.id, dimmed: selectedNodeId && selectedNodeId !== node.id && !graphLayout.edges.some(edge => (edge.source === selectedNodeId && edge.target === node.id) || (edge.target === selectedNodeId && edge.source === node.id)) }" :transform="`translate(${graphLayout.positions.get(node.id)?.x ?? 0}, ${graphLayout.positions.get(node.id)?.y ?? 0})`" tabindex="0" role="button" :aria-label="`Inspect ${node.label}`" @click="selectedNodeId = node.id" @keydown.enter="selectedNodeId = node.id">
                  <rect x="-69" y="-16" width="138" height="32" rx="8" :fill="selectedNodeId === node.id ? '#202e3a' : '#16232d'" :stroke="selectedNodeId === node.id ? nodeColor(node.kind) : '#34414c'" />
                  <circle cx="-54" cy="0" r="4" :fill="nodeColor(node.kind)" />
                  <text x="-44" y="4">{{ node.label.length > 16 ? `${node.label.slice(0, 15)}…` : node.label }}</text>
                </g>
              </svg>
              <div class="graph-column-labels"><span>TASK</span><span>CAPABILITY</span><span>MODULE</span><span>INTERFACE</span></div>
            </div>
            <div class="graph-footer">
              <div class="graph-legend"><span><i class="legend-capability"></i>Capability</span><span><i class="legend-module"></i>Module</span><span><i class="legend-interface"></i>Interface</span><span><i class="legend-task"></i>Task</span></div>
              <span>{{ graph.nodes.length }} NODES / {{ graph.edges.length }} EDGES</span>
            </div>
            <div v-if="selectedNode" class="node-inspector"><div class="inspector-title"><span :style="{ background: nodeColor(selectedNode.kind) }"></span><strong>{{ selectedNode.label }}</strong><small>{{ selectedNode.kind.toUpperCase() }}</small><button aria-label="Close node details" @click="selectedNodeId = ''">×</button></div><div class="property-grid"><div v-for="(value, key) in selectedNode.properties" :key="String(key)"><span>{{ key }}</span><strong>{{ valueText(value) }}</strong></div></div><div class="subheading"><span>GRAPH RELATIONSHIPS</span><small>{{ selectedNodeEdges.length }} edges</small></div><div class="graph-edge-list"><div v-for="edge in selectedNodeEdges" :key="`${edge.source}-${edge.type}-${edge.target}`"><button @click="focusGraphNode(edge.source)">{{ edge.source }}</button><span>{{ edge.type }} →</span><button @click="focusGraphNode(edge.target)">{{ edge.target }}</button></div></div></div>
          </template>
        </section>

        <section class="panel config-panel">
          <div class="panel-heading"><div><span class="section-index">03 / ASSEMBLY</span><h2>Configuration</h2></div><span v-if="faultContext && (!contextRevisionCurrent || contextDraftDirty)" class="pill failure">{{ contextDraftDirty ? 'UNSAVED CHANGE' : 'STALE REVISION' }}</span><span v-else-if="activeValidation" class="pill" :class="activeValidation.valid ? 'success' : 'failure'">{{ activeValidation.valid ? 'VALIDATED' : 'INVALID' }}</span></div>
          <div v-if="!plan && !manualValidation" class="config-placeholder"><div class="placeholder-robot"><span></span><span></span><span></span></div><strong>Waiting for a configuration</strong><p>Select a task and generate a configuration to see module costs and validation results.</p></div>
          <template v-else>
            <div v-if="activeConfiguration" class="config-stats"><div><span>Total cost</span><strong>{{ compactNumber(activeConfiguration.total_cost, 0) }}</strong><small>synthetic USD</small></div><div><span>Robot height</span><strong>{{ compactNumber(activeConfiguration.height_m) }}</strong><small>m</small></div><div><span>Payload capacity</span><strong>{{ compactNumber(activeConfiguration.payload_capacity_kg) }}</strong><small>kg</small></div><div><span>System power</span><strong>{{ compactNumber(activeConfiguration.power_w, 0) }}</strong><small>W</small></div></div>
            <div v-else-if="plan?.status === 'infeasible'" class="no-config">{{ fixedBaselineFailed ? 'The original configuration failed the current constraints. This fixed-configuration check did not search for replacements.' : plan.rejected_candidate ? 'No feasible configuration was found. These checks explain why the reference candidate failed. Other candidates may fail for different reasons.' : 'No feasible configuration was found. No candidate passed capability screening.' }}</div>
            <div v-if="!manualValidation && plan?.rejected_candidate && plan.status === 'infeasible'" class="rejected-candidate"><strong>Reference candidate · Failed validation</strong><span>{{ plan.rejected_candidate.module_ids.join(' + ') }}</span><small>Cost {{ compactNumber(plan.rejected_candidate.total_cost, 0) }} synthetic USD<template v-if="plan.rejected_candidate.id"> · {{ plan.rejected_candidate.id }}</template></small></div>
            <div v-if="plan?.profile_id || activeConfiguration?.profile_id || activeDecisionEvidence?.profile" class="profile-readout">ASSEMBLY PROFILE <strong>{{ activeDecisionEvidence?.profile.id ?? plan?.profile_id ?? activeConfiguration?.profile_id }} v{{ activeDecisionEvidence?.profile.version ?? plan?.profile_version ?? activeConfiguration?.profile_version ?? 1 }}</strong><button v-if="graph?.nodes.some(node => node.id === (activeDecisionEvidence?.profile.id ?? plan?.profile_id ?? activeConfiguration?.profile_id))" @click="focusGraphNode((activeDecisionEvidence?.profile.id ?? plan?.profile_id ?? activeConfiguration?.profile_id)!)">Inspect graph node ↗</button></div>
            <div class="subheading"><span>MODULE CATALOG</span><small>Toggle modules, then validate the new selection.</small></div>
            <div class="module-list"><button v-for="node in moduleNodes" :key="node.id" class="module-row" :class="{ included: selectedModuleIds.includes(node.id) }" :disabled="!!faultContext" @click="toggleModule(node.id)"><span class="module-check">{{ selectedModuleIds.includes(node.id) ? '✓' : '+' }}</span><span><strong>{{ node.label }}</strong><small>{{ node.id }}</small></span><em>${{ valueText(node.properties.cost) }}</em></button></div>
            <div class="config-actions"><button class="secondary-button" :disabled="!canValidate || validating" @click="validateSelection">{{ validating ? 'Validating…' : 'Validate selected modules' }}</button><button class="text-button" :disabled="!canValidate || validating || !moduleNodes.length" @click="tryIncompatible">Try an incompatible selection ↗</button></div>
            <div v-if="faultContext" class="field-hint">Use Fault Lab to change module availability during an experiment. This panel shows the server plan and its checks.</div>
            <div v-if="validationError" class="inline-error">{{ validationError }}</div>
            <div v-if="activeValidation" class="validation-block"><div class="subheading"><span>{{ faultContext && (!contextRevisionCurrent || contextDraftDirty) ? 'PRIOR REVISION CHECKS' : 'CONSTRAINT CHECKS' }}</span><small>{{ activeValidation.checks.filter(check => check.passed).length }}/{{ activeValidation.checks.length }} passed</small></div><div class="check-list"><div v-for="check in activeValidation.checks" :key="`${check.code}-${check.module_ids.join(',')}`" class="check-row" :class="check.passed ? 'pass' : 'fail'"><span class="check-icon">{{ check.passed ? '✓' : '!' }}</span><div><strong>{{ check.message }}</strong><small>{{ check.code }}<template v-if="check.actual !== null && check.actual !== undefined"> · Actual {{ valueText(check.actual) }}</template><template v-if="check.limit !== null && check.limit !== undefined"> / Limit {{ valueText(check.limit) }}</template></small></div></div></div></div>
            <div v-if="!manualValidation && plan?.evidence.length && plannedSelectionSame && inputUnchanged" class="evidence-block"><div class="subheading"><span>CAPABILITY EVIDENCE</span></div><div v-for="item in plan.evidence" :key="item.capability_id" class="evidence-row"><span>{{ item.capability_id }}</span><strong>{{ item.module_ids.join(' + ') }}</strong></div></div>
            <details v-if="activeDecisionEvidence" class="decision-evidence"><summary>Inspect decision evidence and assembly profile</summary><p>Task goal: {{ activeDecisionEvidence.task_goal_source === 'saved_plan_snapshot' ? 'Saved plan snapshot' : 'Current task snapshot' }} · Hardware: current Relate graph · Read at {{ activeDecisionEvidence.observed_at }}</p><p v-if="activeDecisionEvidence.context_overlay">Fault context {{ activeDecisionEvidence.context_overlay.context_id }} · revision {{ activeDecisionEvidence.context_overlay.revision }} · Unavailable in this experiment {{ activeDecisionEvidence.context_overlay.unavailable_module_ids.join(', ') || 'None' }}. Availability changes apply only to this experiment.</p><p>Profile {{ activeDecisionEvidence.profile.id }} v{{ activeDecisionEvidence.profile.version }} · {{ activeDecisionEvidence.profile.validator_id }} · Slots {{ activeDecisionEvidence.profile.slots.map(slot => `${slot.kind} ${slot.min_count}–${slot.max_count}`).join(', ') }}</p><div class="subheading"><span>Current task requirement edges</span><small>{{ activeDecisionEvidence.current_task_requirement_edges.length }}</small></div><div v-for="(edge, index) in activeDecisionEvidence.current_task_requirement_edges" :key="`task-${index}`" class="evidence-triple"><button @click="focusGraphNode(edge.source)">{{ edge.source }}</button><span>{{ edge.relation }} →</span><button @click="focusGraphNode(edge.target)">{{ edge.target }}</button></div><div class="subheading"><span>Candidate decision edges</span><small>{{ activeDecisionEvidence.edges.length }}</small></div><div v-for="(edge, index) in activeDecisionEvidence.edges" :key="`edge-${index}`" class="evidence-triple"><button @click="focusGraphNode(edge.source)">{{ edge.source }}</button><span>{{ edge.relation }} →</span><button @click="focusGraphNode(edge.target)">{{ edge.target }}</button></div></details>
            <div v-if="plan && (!plannedSelectionSame || !inputUnchanged)" class="field-hint">The selected modules or constraints changed. Generate a new plan before executing.</div>
            <div v-if="faultContext && (!contextRevisionCurrent || contextDraftDirty)" class="inline-error">The experiment constraints changed. Apply the changes and replan to obtain a configuration for the current revision.</div>
          </template>
        </section>

        <section class="panel simulation-panel">
          <div class="panel-heading"><div><span class="section-index">04 / EXECUTION</span><h2>Warehouse Simulation</h2></div><span class="sim-tag">{{ run ? activeRunEngine === 'mujoco' ? 'MUJOCO / SERVER FRAMES' : 'DISCRETE / SERVER FRAMES' : 'AWAITING EXECUTION' }}</span></div>
          <p class="panel-lead">Choose an engine and scenario, then start execution. Replay and success checks use the states returned by the server.</p>
          <div v-if="simulationStatusError" class="inline-error">Simulation status request failed: {{ simulationStatusError }}</div>
          <div v-if="simulationStatusLoading" class="empty-state">Loading simulation engines…</div>
          <div v-else-if="simulationStatus" class="sim-controls">
            <div class="sim-control-label">EXECUTION ENGINE</div>
            <div class="engine-options"><button v-for="engine in simulationStatus.engines" :key="engine.id" class="engine-option" :class="{ active: selectedEngine === engine.id }" :disabled="!engine.available || running || !!faultContext" @click="selectEngine(engine.id)"><span><strong>{{ engine.id === 'mujoco' ? 'MuJoCo Physics' : 'Discrete Baseline' }}</strong><small>{{ engine.description }}</small></span><em>{{ engine.available ? engine.version || 'available' : 'unavailable' }}</em></button></div>
            <div class="sim-control-label scenario-label">SCENARIO</div>
            <div class="scenario-options"><button :class="{ active: selectedScenario === 'nominal' }" :disabled="running || !!faultContext" @click="selectScenario('nominal')">Nominal warehouse</button><button :class="{ active: selectedScenario === 'blocked_path' }" :disabled="selectedEngine !== 'mujoco' || running || !!faultContext" @click="selectScenario('blocked_path')">Blocked path</button></div>
            <div v-if="faultContext" class="field-hint">The engine is fixed for this experiment. Save scenario changes in Fault Lab and replan.</div>
            <p v-if="selectedEngine === 'mujoco'" class="physics-limitation">Simplified MuJoCo model with a rail-mounted base and weld-assisted grasp. The side view replays simulated states.</p>
          </div>
          <div class="sim-stage">
            <div class="sim-stage-top"><span>{{ usePhysicsView ? 'WAREHOUSE / SIDE ELEVATION' : 'WAREHOUSE / FLOOR 01' }}</span><span>{{ currentFrame ? `FRAME ${frameIndex + 1} / ${run?.frames.length}` : 'AWAITING RUN' }}</span></div>
            <svg v-if="usePhysicsView" viewBox="0 0 760 280" role="img" aria-label="MuJoCo warehouse side view from server frames">
              <defs><pattern id="physicsGrid" width="35" height="35" patternUnits="userSpaceOnUse"><path d="M 35 0 L 0 0 0 35" fill="none" stroke="#2b414a" stroke-width="1" /></pattern></defs>
              <rect width="760" height="280" fill="#14232d" /><rect x="0" y="0" width="760" height="236" fill="url(#physicsGrid)" />
              <path d="M 45 236 H 716" stroke="#8caab0" stroke-width="3" /><path d="M 72 241 V 253 M 678 241 V 253" stroke="#76949d" stroke-width="1" />
              <text x="72" y="268" text-anchor="middle" class="sim-map-label">0 m</text><text :x="goalX" y="268" text-anchor="middle" class="sim-map-label">GOAL {{ compactNumber(run?.metrics.goal_distance_m ?? plan?.task.goal_distance_m) }} m</text>
              <g v-if="executionTask?.max_height_m != null"><rect :x="passageX" y="22" :width="passageWidth" :height="Math.max(1, passageBottomY - 22)" fill="#805c50" fill-opacity=".65" stroke="#c99175" stroke-width="1" /><text :x="passageX + passageWidth / 2" y="17" text-anchor="middle" class="side-label">LOW PASSAGE · {{ compactNumber(executionTask.max_height_m) }} m CLEARANCE</text></g>
              <g v-if="activeRunScenario === 'blocked_path'"><rect :x="wallX - wallWidth / 2" :y="236 - 1.5 * worldScaleZ" :width="wallWidth" :height="1.5 * worldScaleZ" fill="#bd755d" stroke="#efae90" stroke-width="2" /><text :x="wallX" :y="236 - 1.5 * worldScaleZ - 7" text-anchor="middle" class="side-label obstacle-label">WALL / 2.0 m</text></g>
              <path v-if="run?.frames.length" :d="`M ${run.frames.map(frame => `${72 + Math.max(0, Math.min(1, frame.x_m / maxFrameX)) * 606} 237`).join(' L ')}`" stroke="#56d9c3" stroke-width="2" stroke-dasharray="4 5" fill="none" />
              <g v-if="currentFrame">
                <rect :x="robotX - 22" :y="236 - baseBodyHeight" width="44" :height="baseBodyHeight" rx="5" fill="#59ccb9" stroke="#a6f3dc" stroke-width="1.5" />
                <rect :x="robotX - 17" y="223" width="34" height="12" rx="3" fill="#1c4b4b" />
                <circle :cx="robotX - 14" cy="237" r="5" fill="#111e26" stroke="#9debd8" stroke-width="2" /><circle :cx="robotX + 14" cy="237" r="5" fill="#111e26" stroke="#9debd8" stroke-width="2" />
                <path :d="`M ${robotX + 27} 236 V ${robotEnvelopeY} M ${robotX + 23} ${robotEnvelopeY} H ${robotX + 31}`" stroke="#a6dbc8" stroke-width="1" stroke-dasharray="3 3" />
                <text :x="robotX + 37" :y="robotEnvelopeY + 3" class="side-label">H {{ compactNumber(currentFrame.robot_height_m) }} m</text>
                <g v-if="hasCamera"><path :d="`M ${robotX} ${236 - baseBodyHeight} V ${sideCameraY}`" stroke="#b8f7e7" stroke-width="2" /><circle :cx="robotX" :cy="sideCameraY" r="5" fill="#dcfff2" stroke="#399f95" stroke-width="2" /><text :x="robotX" :y="sideCameraY - 10" text-anchor="middle" class="side-label">CAM {{ compactNumber(currentFrame.camera_height_m) }} m</text></g>
                <rect v-if="sideObjectX !== null && sideObjectY !== null" :x="sideObjectX - sideObjectSize / 2" :y="sideObjectY - sideObjectSize / 2" :width="sideObjectSize" :height="sideObjectSize" fill="#e2a65e" stroke="#ffd19a" stroke-width="1.5" />
                <circle v-if="currentFrame.obstacle_contact" :cx="robotX" cy="234" r="27" fill="none" stroke="#f08c78" stroke-width="2" stroke-dasharray="5 4" />
                <text :x="robotX" y="218" text-anchor="middle" class="side-label">{{ currentFrame.phase }}</text>
              </g>
              <g v-else><rect x="337" y="150" width="86" height="64" rx="7" fill="none" stroke="#55717d" stroke-dasharray="5 5" /><text x="380" y="188" text-anchor="middle" class="sim-empty-label">NO RUN</text></g>
            </svg>
            <svg v-else viewBox="0 0 760 280" role="img" aria-label="Discrete warehouse simulation viewer">
              <defs><pattern id="floorGrid" width="28" height="28" patternUnits="userSpaceOnUse"><path d="M 28 0 L 0 0 0 28" fill="none" stroke="#2a3944" stroke-width="1" /></pattern></defs>
              <rect width="760" height="280" fill="#14222c" /><rect y="32" width="760" height="222" fill="url(#floorGrid)" />
              <path d="M 48 229 H 712" stroke="#6c8797" stroke-width="2" stroke-dasharray="8 8" />
              <g class="warehouse-shelf" transform="translate(443 51)"><rect width="164" height="115" rx="4" /><path d="M 0 38 H 164 M 0 76 H 164 M 53 0 V 115 M 108 0 V 115" /><rect x="15" y="9" width="26" height="21" rx="2" /><rect x="68" y="47" width="26" height="22" rx="2" /><rect x="121" y="84" width="26" height="22" rx="2" /></g>
              <g class="warehouse-shelf" transform="translate(124 58)"><rect width="124" height="90" rx="4" /><path d="M 0 45 H 124 M 62 0 V 90" /><rect x="17" y="12" width="27" height="23" rx="2" /><rect x="80" y="57" width="27" height="23" rx="2" /></g>
              <path :d="`M 72 236 L 72 210 M ${goalX} 236 L ${goalX} 210`" stroke="#85a9b3" stroke-width="2" />
              <text x="72" y="255" text-anchor="middle" class="sim-map-label">START</text><text :x="goalX" y="255" text-anchor="middle" class="sim-map-label">GOAL</text>
              <path v-if="run?.frames.length" :d="`M ${run.frames.map(frame => `${72 + Math.max(0, Math.min(1, frame.x_m / maxFrameX)) * 606} ${209 - Math.max(-1, Math.min(1, frame.y_m)) * 30}`).join(' L ')}`" stroke="#54d5c1" stroke-width="2" stroke-dasharray="3 5" fill="none" opacity=".65" />
              <g v-if="currentFrame" :transform="`translate(${robotX} ${robotY})`"><ellipse cx="0" cy="15" rx="27" ry="5" fill="#08131a" opacity=".6" /><rect x="-20" :y="-robotBodyHeight" width="40" :height="robotBodyHeight" rx="5" fill="#51cfc0" /><rect x="-15" :y="-robotBodyHeight + 5" width="30" height="12" rx="2" fill="#14313a" /><circle cx="0" :cy="-robotBodyHeight + 11" r="3" fill="#c7fff0" /><rect x="-23" y="0" width="46" height="12" rx="4" fill="#9ce8d7" /><circle cx="-14" cy="13" r="6" fill="#101a20" stroke="#9ce8d7" stroke-width="2" /><circle cx="14" cy="13" r="6" fill="#101a20" stroke="#9ce8d7" stroke-width="2" /><path v-if="currentFrame.payload_kg > 0" d="M 23 -17 H 40 V 1 H 23 Z" fill="#f1ba74" /><text x="-22" :y="-robotBodyHeight - 10" class="robot-label">{{ currentFrame.phase }}</text></g>
              <g v-else><rect x="337" y="155" width="86" height="64" rx="7" fill="none" stroke="#55717d" stroke-dasharray="5 5" /><text x="380" y="192" text-anchor="middle" class="sim-empty-label">NO RUN</text></g>
            </svg>
          </div>
          <div v-if="run?.frames.length" class="playback"><button class="play-button" @click="playing ? stopPlayback() : startPlayback()">{{ playing ? 'Ⅱ' : '▶' }}</button><input type="range" min="0" :max="run.frames.length - 1" :value="frameIndex" @input="scrubFrame" /><span>{{ frameIndex + 1 }} / {{ run.frames.length }}</span></div>
          <div v-if="currentFrame" class="frame-metrics"><div><span>X POSITION</span><strong>{{ compactNumber(currentFrame.x_m) }} <small>m</small></strong></div><div><span>CAMERA HEIGHT</span><strong>{{ hasCamera ? compactNumber(currentFrame.camera_height_m) : 'Not installed' }} <small v-if="hasCamera">m</small></strong></div><div><span>{{ usePhysicsView ? 'OBJECT HEIGHT' : 'PAYLOAD' }}</span><strong>{{ usePhysicsView ? compactNumber(currentFrame.object_z_m ?? undefined) : compactNumber(currentFrame.payload_kg) }} <small>{{ usePhysicsView ? 'm' : 'kg' }}</small></strong></div><div><span>PHASE</span><strong>{{ currentFrame.phase }}</strong></div></div>
          <div v-if="currentFrame && usePhysicsView" class="physics-frame-readout"><span>t={{ compactNumber(currentFrame.time_s ?? undefined) }} s</span><span>contacts {{ currentFrame.contact_count ?? 0 }}</span><span :class="{ alert: currentFrame.obstacle_contact }">obstacle {{ currentFrame.obstacle_contact ? 'CONTACT' : 'clear' }}</span><span :class="{ active: currentFrame.grasp_active }">weld grasp {{ currentFrame.grasp_active ? 'active' : 'inactive' }}</span><span>lift {{ compactNumber(currentFrame.lift_extension_m ?? undefined) }} m</span></div>
          <div v-if="run" class="run-result" :class="run.status"><span>{{ run.status === 'succeeded' ? '✓' : '!' }}</span><div><strong>{{ run.status === 'succeeded' ? 'Simulation succeeded' : 'Simulation failed' }}</strong><small>{{ run.reason || `Distance ${compactNumber(run.metrics.distance_m)} / Goal ${compactNumber(run.metrics.goal_distance_m)} m · ${run.metrics.steps} steps` }}</small></div></div>
          <div v-if="run" class="run-details"><div><span>ENGINE</span><strong>{{ activeRunEngine }}{{ run.engine_version ? ` ${run.engine_version}` : '' }}</strong></div><div v-if="run.model_revision"><span>MODEL REVISION</span><strong>{{ run.model_revision }}</strong></div><div><span>SCENARIO</span><strong>{{ run.scenario ?? 'nominal' }}</strong></div><div v-if="run.metrics.simulated_time_s != null"><span>SIMULATED TIME</span><strong>{{ compactNumber(run.metrics.simulated_time_s) }} s</strong></div><div v-if="run.metrics.physics_steps != null"><span>PHYSICS STEPS</span><strong>{{ run.metrics.physics_steps }}</strong></div><div v-if="run.metrics.max_obstacle_force_n != null"><span>MAX OBSTACLE FORCE</span><strong>{{ compactNumber(run.metrics.max_obstacle_force_n) }} N</strong></div></div>
          <div v-if="run?.model_description" class="model-description">{{ run.model_description }}</div>
          <details v-if="run?.execution_snapshot" class="decision-evidence"><summary>Inspect execution evidence and revalidation</summary><p>The goal comes from the saved plan. Before executing, the server revalidates the configuration against the current Relate graph and fault context. This is the evidence recorded at execution.</p><p>Task {{ run.execution_snapshot.task.label }} · Budget {{ compactNumber(run.execution_snapshot.budget, 0) }} synthetic USD · Profile {{ run.execution_snapshot.configuration.profile_id ?? 'ground_mobile' }} v{{ run.execution_snapshot.configuration.profile_version ?? 1 }}</p><div v-if="run.execution_snapshot.validation" class="subheading"><span>Pre-execution checks</span><small>{{ run.execution_snapshot.validation.checks.filter(check => check.passed).length }} / {{ run.execution_snapshot.validation.checks.length }} passed</small></div><div v-for="check in run.execution_snapshot.validation?.checks ?? []" :key="check.code" class="snapshot-check"><strong>{{ check.passed ? '✓' : '!' }} {{ check.code }}</strong><span>{{ check.message }} · Actual {{ valueText(check.actual) }} / Limit {{ valueText(check.limit) }}</span></div><template v-if="run.execution_snapshot.decision_evidence"><p>Graph read at {{ run.execution_snapshot.decision_evidence.observed_at }} · {{ run.execution_snapshot.decision_evidence.hardware_source }}</p><p v-if="run.execution_snapshot.decision_evidence.context_overlay">Fault context {{ run.execution_snapshot.decision_evidence.context_overlay.context_id }} · revision {{ run.execution_snapshot.decision_evidence.context_overlay.revision }} · Unavailable in this experiment {{ run.execution_snapshot.decision_evidence.context_overlay.unavailable_module_ids.join(', ') || 'None' }}. Availability changes apply only to this experiment.</p><div class="subheading"><span>Task requirement edges at execution</span><small>{{ run.execution_snapshot.decision_evidence.current_task_requirement_edges.length }}</small></div><div v-for="(edge, index) in run.execution_snapshot.decision_evidence.current_task_requirement_edges" :key="`task-${index}`" class="evidence-triple"><button @click="focusGraphNode(edge.source)">{{ edge.source }}</button><span>{{ edge.relation }} →</span><button @click="focusGraphNode(edge.target)">{{ edge.target }}</button></div><div class="subheading"><span>Candidate edges at execution</span><small>{{ run.execution_snapshot.decision_evidence.edges.length }}</small></div><div v-for="(edge, index) in run.execution_snapshot.decision_evidence.edges" :key="index" class="evidence-triple"><button @click="focusGraphNode(edge.source)">{{ edge.source }}</button><span>{{ edge.relation }} →</span><button @click="focusGraphNode(edge.target)">{{ edge.target }}</button></div></template></details>
          <div v-if="run?.predicates && Object.keys(run.predicates).length" class="predicate-block"><div class="subheading"><span>SERVER TASK PREDICATES</span></div><div class="predicate-list"><div v-for="(passed, name) in run.predicates" :key="String(name)" :class="passed ? 'pass' : 'fail'"><span>{{ passed ? '✓' : '!' }}</span><strong>{{ String(name).replaceAll('_', ' ') }}</strong><em>{{ passed ? 'passed' : 'failed' }}</em></div></div></div>
          <div v-if="runError" class="inline-error">{{ runError }}</div>
          <button class="execute-button" :disabled="!canExecute" @click="executePlan"><span>{{ running ? 'Running simulation…' : `Run the validated plan with ${selectedEngine === 'mujoco' ? 'MuJoCo' : 'Discrete'}` }}</span><span>→</span></button>
          <div v-if="!canExecute && plan" class="field-hint">Only the current configuration can execute after it passes validation.</div>
        </section>

        <section class="panel timeline-panel">
          <div class="panel-heading"><div><span class="section-index">05 / TRACE</span><h2>Agent Timeline</h2></div><span class="sim-tag">AUDIT TRAIL</span></div>
          <div v-if="!plan && !(mode === 'natural' && agentResult)" class="timeline-empty">Generate a plan to see the server decision trace.</div>
          <template v-else>
            <div v-if="mode === 'natural' && agentResult" class="tool-trace"><div class="trace-heading"><span>MODEL TOOL TRACE</span><small>{{ agentResult.tool_calls.length }} calls · audit {{ agentResult.id }}</small></div><div v-if="!agentResult.tool_calls.length" class="trace-empty">The model returned no tool calls.</div><div v-else class="tool-list"><details v-for="(call, index) in agentResult.tool_calls" :key="`${index}-${call.name}`" class="tool-call" :class="call.status"><summary><span class="tool-status">{{ call.status === 'completed' ? '✓' : '!' }}</span><strong>{{ call.name }}</strong><small>{{ call.duration_ms }} ms · {{ call.status }}</small><span class="tool-caret">⌄</span></summary><div class="tool-body"><span>ARGUMENTS</span><pre>{{ JSON.stringify(call.arguments, null, 2) }}</pre><span>RESULT SUMMARY</span><p>{{ call.result_summary }}</p></div></details></div></div>
            <div v-if="plan" class="timeline"><div v-for="(event, index) in plan.timeline" :key="`${index}-${event.stage}`" class="timeline-item" :class="event.status"><span class="timeline-marker">{{ event.status === 'completed' ? '✓' : event.status === 'failed' ? '!' : '·' }}</span><div><span class="timeline-stage">{{ stageLabel(event.stage) }}</span><strong>{{ event.message }}</strong></div><small>{{ String(index + 1).padStart(2, '0') }}</small></div><div v-if="run" class="timeline-item" :class="run.status === 'succeeded' ? 'completed' : 'failed'"><span class="timeline-marker">{{ run.status === 'succeeded' ? '✓' : '!' }}</span><div><span class="timeline-stage">Simulation result</span><strong>{{ run.reason || `Executed ${run.metrics.steps} steps and traveled ${compactNumber(run.metrics.distance_m)} m` }}</strong></div><small>RUN</small></div></div>
          </template>
        </section>
      </div>
      <section id="fault-lab" class="panel fault-panel">
        <div class="panel-heading"><div><span class="section-index">06 / RECOVERY</span><h2>Fault Lab · Isolated faults and replanning</h2></div><span class="sim-tag">LOCAL CONTEXT / NO LLM</span></div>
        <p class="panel-lead">Change the budget, available modules, or scenario within this experiment. Replanning proposes a replacement. Use the execution button to test it.</p>
        <div v-if="!faultContext" class="fault-start"><div><strong>Start an experiment from the current plan</strong><p>Generate a plan and select an engine and scenario. Then mark modules unavailable, change the budget, or add an obstacle to test replanning.</p></div><button class="secondary-button" :disabled="!canCreateContext" @click="createFaultContext">{{ contextBusy ? 'Creating experiment…' : 'Start isolated experiment →' }}</button></div>
        <template v-else>
          <div class="fault-meta"><span>CONTEXT <strong>{{ faultContext.id }}</strong></span><span>REVISION <strong>{{ faultContext.revision }}</strong></span><span>ENGINE <strong>{{ faultContext.engine }}</strong></span><span>ORIGINAL BUDGET <strong>{{ compactNumber(planBudget(originalContextPlan), 0) }}</strong></span><span>SAVED BUDGET <strong>{{ compactNumber(faultContext.budget, 0) }}</strong></span><button class="text-button" :disabled="contextBusy" @click="leaveFaultLab">Leave experiment (keep history)</button></div>
          <div class="fault-columns">
            <div class="fault-editor">
              <div class="subheading"><span>FAULT INPUTS</span><small>{{ contextDraftDirty ? 'Unsaved changes' : 'All changes saved' }}</small></div>
              <label class="field"><span>New budget limit <em>synthetic USD</em></span><input :value="contextDraftBudget ?? ''" type="number" min="0" step="1" :disabled="contextBusy" @input="contextDraftBudget = optionalNumber($event)" /></label>
              <div class="subheading"><span>UNAVAILABLE MODULES</span><small>This experiment only</small></div>
              <div class="fault-module-list"><button v-for="node in moduleNodes" :key="node.id" class="fault-module" :class="{ selected: contextDraftUnavailable.includes(node.id) }" :disabled="contextBusy" @click="toggleUnavailable(node.id)"><span>{{ contextDraftUnavailable.includes(node.id) ? '×' : '+' }}</span><strong>{{ node.label }}</strong><small>{{ node.id }}</small></button></div>
              <div class="subheading"><span>SCENARIO</span><small>Save to apply changes</small></div>
              <div class="scenario-options"><button :class="{ active: contextDraftScenario === 'nominal' }" :disabled="contextBusy" @click="contextDraftScenario = 'nominal'">Nominal / clear obstacles</button><button :class="{ active: contextDraftScenario === 'blocked_path' }" :disabled="contextBusy || faultContext.engine !== 'mujoco'" @click="contextDraftScenario = 'blocked_path'">Blocked path</button></div>
              <div class="fault-actions"><button class="primary-button" :disabled="contextBusy || contextDraftBudget === null || !Number.isFinite(contextDraftBudget) || contextDraftBudget < 0" @click="replanInContext('search', true)"><span>{{ contextBusy ? 'Applying changes…' : 'Apply changes and search for a new plan' }}</span><span>→</span></button><button class="secondary-button" :disabled="contextBusy || !contextDraftDirty || contextDraftBudget === null || contextDraftBudget < 0" @click="saveContextOnly">Apply changes only</button><button class="secondary-button" :disabled="contextBusy || !originalContextPlan?.configuration || contextDraftBudget === null || contextDraftBudget < 0" @click="replanInContext('fixed_configuration', true)">Check original configuration</button></div>
              <p class="field-hint">Checking the original configuration only revalidates its modules. Search for a new plan to try replacements. A saved change prevents execution of earlier plan revisions.</p>
            </div>
            <div class="fault-comparison">
              <div class="subheading"><span>REPLAN EVIDENCE</span><small>{{ replanResult ? replanResult.strategy : 'Waiting for replanning' }}</small></div>
              <div v-if="lastFailedRun" class="fault-failure"><strong>{{ faultContext && (lastFailedRun.engine !== faultContext.engine || lastFailedRun.scenario !== faultContext.scenario) ? 'Failure from an earlier scenario · Excluded from current replan' : 'Linked failed run' }}</strong><span>{{ lastFailedRun.reason }}</span><small>{{ lastFailedRun.id }}</small></div>
              <div v-if="replanResult" class="replan-evidence"><div class="replan-status" :class="replanResult.status"><strong>{{ replanResult.status === 'feasible' ? 'New candidate passed validation · Awaiting execution' : replanResult.strategy === 'fixed_configuration' ? 'Original configuration failed · No replacement search' : 'No feasible candidate under the current changes' }}</strong><small>{{ replanResult.reason }}</small></div><div class="compare-grid"><div><span>Source plan</span><strong>{{ comparisonSourcePlan?.id }}</strong><small>Cost {{ compactNumber(comparisonSourcePlan?.configuration?.total_cost, 0) }} · Budget {{ compactNumber(planBudget(comparisonSourcePlan), 0) }}</small></div><div><span>New plan</span><strong>{{ replanResult.plan.id }}</strong><small>Cost {{ compactNumber(replanResult.plan.configuration?.total_cost, 0) }} · Budget {{ compactNumber(faultContext.budget, 0) }}</small></div></div><div v-if="replanResult.status === 'infeasible'" class="fault-caution">No feasible replacement was found. Module and cost differences are unavailable.</div><div v-else class="diff-rows"><div><span>Added modules</span><strong>{{ replanResult.diff.added_module_ids.join(', ') || 'None' }}</strong></div><div><span>Removed modules</span><strong>{{ replanResult.diff.removed_module_ids.join(', ') || 'None' }}</strong></div><div><span>Retained modules</span><strong>{{ replanResult.diff.retained_module_ids.join(', ') || 'None' }}</strong></div><div><span>Cost change</span><strong>{{ replanResult.diff.cost_delta === null ? '—' : `${replanResult.diff.cost_delta > 0 ? '+' : ''}${compactNumber(replanResult.diff.cost_delta, 0)} synthetic USD` }}</strong></div></div><div v-if="faultContext.scenario === 'blocked_path'" class="fault-caution">The current context still contains a wall. Run the simulation to see whether the candidate completes the task.</div><div v-if="run && run.status === 'succeeded'" class="fault-recovered">Server simulation succeeded · {{ run.reason }}</div><div v-else-if="run && run.status === 'failed'" class="fault-caution">Replacement simulation failed · {{ run.reason }}</div></div>
              <div v-else class="fault-await"><strong>{{ contextRevisionCurrent ? 'Waiting for fault inputs and replanning' : 'The current plan is stale' }}</strong><p>Saved context: budget {{ compactNumber(faultContext.budget, 0) }}, unavailable: {{ faultContext.unavailable_module_ids.join(', ') || 'None' }}, scenario: {{ faultContext.scenario }}.</p><p v-if="!contextRevisionCurrent">Execution is blocked. Replan to get a candidate for revision {{ faultContext.revision }}.</p></div>
            </div>
          </div>
        </template>
        <div v-if="contextError" class="inline-error">{{ contextError }}</div>
      </section>
      <section class="panel evaluation-panel">
        <div class="panel-heading"><div><span class="section-index">07 / EVALUATION</span><h2>Scenario Evaluation</h2></div><span class="sim-tag">CATALOG-V1 / ZERO LLM</span></div>
        <p class="panel-lead">These fixed local cases compare the two simulation engines and fault-recovery strategies. The suite runs separately from the current plan, execution, and context.</p>
        <div class="evaluation-actions"><button class="secondary-button" :disabled="evaluationLoading" @click="runEvaluationSuite">{{ evaluationLoading ? 'Running local evaluation…' : 'Run the Phase 4 evaluation suite' }}</button><button v-if="evaluation" class="text-button" :disabled="evaluationLoading" @click="reloadEvaluation">Load saved evaluation</button><span>This can take about 60 seconds. The suite uses local Relate, Discrete, and MuJoCo without model calls.</span></div>
        <div v-if="evaluationError" class="inline-error">{{ evaluationError }}</div>
        <template v-if="evaluation">
          <div class="evaluation-status" :class="evaluation.status"><strong>{{ evaluation.status === 'completed' ? 'Evaluation complete' : evaluation.status === 'partial' ? 'Evaluation partially complete · Some metrics may be unavailable' : 'Evaluation failed' }}</strong><span>{{ evaluation.reason }}</span><small>{{ evaluation.rows.length }} rows · {{ compactNumber(evaluation.elapsed_ms, 0) }} ms · LLM requests {{ evaluation.llm_requests }} · {{ evaluation.fixture_version }} · {{ evaluation.id }}</small></div>
          <div class="metric-grid"><div v-for="[key, metric] in headlineMetrics" :key="key" class="metric-card"><span>{{ metricLabel(key) }}</span><strong>{{ metricValue(metric) }}</strong><small>{{ metric.numerator }} / {{ metric.denominator }} cases</small></div></div>
          <details v-if="otherMetrics.length" class="more-metrics"><summary>Show all metrics and denominators ({{ otherMetrics.length }} more)</summary><div class="metric-grid"><div v-for="[key, metric] in otherMetrics" :key="key" class="metric-card"><span>{{ metricLabel(key) }}</span><strong>{{ metricValue(metric) }}</strong><small>{{ metric.numerator }} / {{ metric.denominator }} cases</small></div></div></details>
          <p class="evaluation-denominator">Each metric has its own denominator. An unavailable rate indicates incomplete coverage.</p>
          <div class="evaluation-table-heading"><div class="subheading"><span>CASE RESULTS</span><small>{{ visibleEvaluationRows.length }} / {{ evaluation.rows.length }} rows</small></div><div class="evaluation-filters"><button :class="{ active: evaluationFilter === 'all' }" @click="evaluationFilter = 'all'">All</button><button :class="{ active: evaluationFilter === 'engine_comparison' }" @click="evaluationFilter = 'engine_comparison'">Engine comparison</button><button :class="{ active: evaluationFilter === 'replanning' }" @click="evaluationFilter = 'replanning'">Replanning</button></div></div>
          <div class="evaluation-table-wrap"><table class="evaluation-table"><thead><tr><th>CASE / PAIR</th><th>Strategy / engine</th><th>Faults and budget</th><th>Planning</th><th>Execution status</th><th>Cost / module changes</th><th>Timing</th><th>Evidence</th></tr></thead><tbody><tr v-for="row in visibleEvaluationRows" :key="row.case_id"><td><strong>{{ row.case_id }}</strong><small>{{ row.pair_id }}</small></td><td><strong>{{ row.strategy }}</strong><small>{{ row.engine }} · {{ row.scenario }}</small></td><td><strong>{{ row.context ? `${compactNumber(row.context.budget, 0)} USD` : 'Default constraints' }}</strong><small>{{ row.context?.unavailable_module_ids.join(', ') || 'No module faults' }}</small></td><td><span class="table-state" :class="row.plan_feasible ? 'pass' : 'fail'">{{ row.plan_feasible ? 'Feasible' : 'Infeasible' }}</span></td><td><span class="table-state" :class="row.run?.status === 'succeeded' ? 'pass' : row.gate_blocked || !row.execution_attempted ? 'neutral' : 'fail'">{{ evaluationOutcome(row) }}</span><small v-if="row.gate_blocked">Blocked before simulation</small></td><td><strong>{{ row.hardware_cost === null ? '—' : `${compactNumber(row.hardware_cost, 0)} USD` }}</strong><small>Changes {{ row.module_churn === null ? '—' : row.module_churn }}</small></td><td><strong>{{ compactNumber(row.planning_ms, 0) }} ms</strong><small>Executed {{ compactNumber(row.execution_ms, 0) }} ms</small></td><td><details><summary>Inspect</summary><div class="evaluation-evidence"><p>{{ row.reason }}</p><p>Original modules: {{ row.source_plan.configuration?.module_ids.join(', ') || 'None' }}</p><p>Candidate modules: {{ row.candidate_plan.configuration?.module_ids.join(', ') || 'No feasible configuration' }}</p><p v-if="row.run">Simulation: {{ row.run.status }} · {{ row.run.reason }}</p><p v-for="check in row.candidate_plan.validation.checks.filter(check => !check.passed)" :key="check.code">{{ check.code }}: {{ check.message }}</p></div></details></td></tr></tbody></table></div>
          <div v-if="evaluation.excluded.length" class="evaluation-excluded"><div class="subheading"><span>EXCLUDED CASES</span><small>{{ evaluation.excluded.length }}</small></div><div v-for="item in evaluation.excluded" :key="`${item.case_id}-${item.engine}`"><strong>{{ item.case_id }} · {{ item.engine }}</strong><span>{{ item.reason }}</span></div></div>
        </template>
      </section>
      <footer class="footer"><span>EMBODIMENT ROUTER / OPEN SOURCE PROTOTYPE</span><span>GRAPH → CONFIGURATION → VALIDATION → EXECUTION</span><span>{{ health ? `RELATE ${health.relate_version}` : 'LOCAL SYSTEM' }}</span></footer>
    </main>
  </div>
</template>
