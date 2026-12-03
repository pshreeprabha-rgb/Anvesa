export type PolicyId = 'arrro' | 'greedy';

export type FaultType = 'stale' | 'lie' | 'overload';

export type WorkflowStageId =
  | 'REPORT'
  | 'TRUST'
  | 'RISK'
  | 'PLACE'
  | 'RUN'
  | 'LEARN';

export type ViewRole = 'scheduler' | 'inspector';

export type DataSourceMode = 'sample' | 'live' | 'replay';

export interface RunMetaEvent {
  ts_ms: number;
  event: 'run_meta';
  policy: string;
  seed: number | null;
  config: Record<string, unknown>;
  git_sha: string;
}

export interface PartReleasedEvent {
  ts_ms: number;
  event: 'part_released';
  photo_id: string;
  thumbnail_ref?: string | null;
  deadline_ms: number;
  arrival_ms: number;
  duration_ms?: number;
  image_path?: string | null;
  true_label?: string | null;
}

export interface ReportReceivedEvent {
  ts_ms: number;
  event: 'report_received';
  node_id: string;
  sequence: number;
  cpu_pct: number;
  ram_pct: number;
  bandwidth_mbps: number;
  latency_ms: number;
  queue_length: number;
  report_age_s: number;
}

export interface ReliabilityUpdatedEvent {
  ts_ms: number;
  event: 'reliability_updated';
  node_id: string;
  resource: string;
  reliability: number;
  uncertainty: number;
}

export interface PlacementCandidate {
  node_id: string;
  objective: number;
  expected_time?: number;
  cost?: number;
  risk?: number;
}

export interface PlacementDecidedEvent {
  ts_ms: number;
  event: 'placement_decided';
  timestamp?: string;
  photo_id: string;
  task_id?: string;
  chosen_node: string;
  candidates: PlacementCandidate[];
  performance_cost: number;
  decision_risk: number;
  objective: number;
  lambda: number;
  reason_codes: string[];
}

export interface ExecutionFinishedEvent {
  ts_ms: number;
  event: 'execution_finished';
  photo_id: string;
  node_id: string;
  start_ms: number;
  finish_ms: number;
  success: boolean; // true = deadline met
  verdict: string;
  blur_score?: number | null;
  scratch_score?: number | null;
  anomaly_score?: number | null;
  defective_pred?: boolean | null;
  true_label?: string | null;
  prediction_correct?: boolean | null;
  image_path?: string | null;
}

export interface FeedbackAppliedEvent {
  ts_ms: number;
  event: 'feedback_applied';
  photo_id: string;
  node_id: string;
  predicted_time_ms: number;
  actual_time_ms: number;
  error_ms: number;
  updated_trust: Record<string, number> | number;
}

export interface FaultEvent {
  ts_ms: number;
  event: 'fault_injected' | 'fault_cleared';
  node_id: string;
  fault_type: FaultType;
}

/**
 * INSPECTOR-ONLY GROUND TRUTH EVENT.
 * Ground Rule 4: Never expose to Scheduler view or pass in /schedule or /dispatch payloads.
 */
export interface GroundTruthObservedEvent {
  ts_ms: number;
  event: 'ground_truth_observed';
  inspector_only: true;
  node_id: string;
  real_cpu_pct: number;
  real_ram_pct: number;
  real_bandwidth_mbps: number;
  real_latency_ms: number;
  claimed_cpu_pct?: number | null;
  claimed_ram_pct?: number | null;
  claimed_latency_ms?: number | null;
  active_faults: FaultType[];
}

export type ArrroEvent =
  | RunMetaEvent
  | PartReleasedEvent
  | ReportReceivedEvent
  | ReliabilityUpdatedEvent
  | PlacementDecidedEvent
  | ExecutionFinishedEvent
  | FeedbackAppliedEvent
  | FaultEvent
  | GroundTruthObservedEvent;

export interface TaskState {
  photoId: string;
  imagePath: string | null;
  thumbnailRef: string | null;
  trueLabel: string | null;
  arrivalMs: number;
  deadlineMs: number;
  durationMs: number | null;
  status: 'received' | 'assigned' | 'executing' | 'completed';
  chosenNode: string | null;
  placementTsMs: number | null;
  candidates: PlacementCandidate[];
  lambda: number | null;
  reasonCodes: string[];
  startMs: number | null;
  finishMs: number | null;
  deadlineMet: boolean | null;
  defectivePred: boolean | null;
  predictionCorrect: boolean | null;
  anomalyScore: number | null;
  blurScore: number | null;
  predictedTimeMs: number | null;
  actualTimeMs: number | null;
  errorMs: number | null;
}

export interface NodeClaimedMetrics {
  cpu_pct: number;
  ram_pct: number;
  bandwidth_mbps: number;
  latency_ms: number;
  queue_length: number;
  report_age_s: number;
  sequence: number;
  ts_ms: number;
}

export interface TrustHistoryPoint {
  ts_ms: number;
  meanTrust: number;
  meanUncertainty: number;
  source: 'report' | 'feedback';
  errorMs?: number;
}

/**
 * Scheduler-visible node state (NO ground truth, NO injected faults).
 */
export interface SchedulerNodeState {
  nodeId: string;
  claimed: NodeClaimedMetrics | null;
  trustByResource: Record<string, number>;
  uncertaintyByResource: Record<string, number>;
  meanTrust: number | null;
  meanUncertainty: number | null;
  currentTaskId: string | null;
  tasksAssigned: number;
  tasksCompleted: number;
  tasksDeadlineMet: number;
  lastErrorMs: number | null;
  lastActualTimeMs: number | null;
  trustHistory: TrustHistoryPoint[];
}

/**
 * Inspector-only ground truth state per node.
 */
export interface InspectorNodeGroundTruth {
  nodeId: string;
  realCpuPct: number;
  realRamPct: number;
  realBandwidthMbps: number;
  realLatencyMs: number;
  claimedCpuPct: number | null;
  claimedRamPct: number | null;
  claimedLatencyMs: number | null;
  activeFaults: FaultType[];
  ts_ms: number;
}

export interface StageSlotState {
  id: WorkflowStageId;
  code: string;
  label: string;
  status: 'idle' | 'active' | 'done';
  ts_ms: number | null;
  summary: string | null;
}

export interface StoryCaption {
  id: string;
  ts_ms: number;
  text: string;
  tone: 'neutral' | 'accent' | 'healthy' | 'warning' | 'fault' | 'info';
  relatedNodeId: string | null;
  relatedTaskId: string | null;
  inspectorOnly?: boolean;
}

export interface DerivedSimulationState {
  meta: {
    policy: string | null;
    seed: number | null;
    lambdaParam: number | null;
    gitSha: string | null;
    startedAtMs: number | null;
    latestTsMs: number | null;
  };
  nodes: Record<string, SchedulerNodeState>;
  /** Strictly separated Inspector-only ground truth map */
  inspectorTruth: Record<string, InspectorNodeGroundTruth>;
  /** Strictly separated Inspector-only confirmed fault flags */
  inspectorFaults: Record<string, FaultType[]>;
  tasks: Record<string, TaskState>;
  taskOrder: string[];
  latestDecisionTaskId: string | null;
  activeTaskId: string | null;
  stages: Record<WorkflowStageId, StageSlotState>;
  currentStage: WorkflowStageId | null;
  captions: StoryCaption[];
  eventCount: number;
  faultEventCount: number;
  timelineEvents: ArrroEvent[];
}

/* Backend HTTP payloads */
export interface ExperimentStatusResponse {
  status: 'idle' | 'running' | 'paused' | 'completed' | 'error';
  policy: string;
  lambda_param: number;
  total_tasks: number;
  completed_tasks: number;
  passed_tasks: number;
  failed_tasks: number;
  last_error: string | null;
}

export interface FaultScheduleItem {
  at_seq: number;
  node_id: string;
  stale: boolean;
  stale_age_s: number;
  lie: boolean;
  overload: boolean;
  overload_delay_ms: number;
}

export interface ExperimentStartPayload {
  policy?: string;
  lambda_param: number;
  count: number;
  interval_s: number;
  seed: number;
  node_urls: Record<string, string>;
  fault_schedule: FaultScheduleItem[];
  reset_before_start: boolean;
}

export interface NodeFaultSwitchPayload {
  node_url?: string;
  stale: boolean;
  stale_age_s: number;
  lie: boolean;
  overload: boolean;
  overload_delay_ms: number;
}

export interface NodeStatusRow {
  node_id: string;
  node_url: string | null;
  mean_trust: number;
  mean_uncertainty: number;
  trust: Record<string, number>;
  uncertainty: Record<string, number>;
  active_faults?: FaultType[];
  claimed: {
    cpu_pct: number;
    ram_pct: number;
    bandwidth_mbps: number;
    latency_ms: number;
    queue_length: number;
    reported_at: string;
  } | null;
  sequence: number | null;
}

export interface ComparisonPolicySummary {
  policy: string;
  total_tasks: number;
  passed_tasks: number;
  failed_tasks: number;
  completion_rate_pct: number;
  avg_latency_ms: number;
  node_selections: Record<string, number>;
  events_path?: string;
}

export interface SavedComparison {
  comparison_id: string;
  execution_mode?: string;
  seed: number;
  count: number;
  interval_s: number;
  lambda_param: number;
  fault_schedule: FaultScheduleItem[];
  policies: Record<string, ComparisonPolicySummary>;
}

export interface StatsVerdictResponse {
  available: boolean;
  within_noise: boolean | null;
  metric: string;
  n_seeds: number;
  arrro_mean: number | null;
  greedy_mean: number | null;
  mean_diff: number | null;
  std_diff: number | null;
  ci_95_low: number | null;
  ci_95_high: number | null;
  verdict_text: string;
  summary_path?: string;
}

