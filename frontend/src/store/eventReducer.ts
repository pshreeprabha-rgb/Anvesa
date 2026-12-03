import type {
  ArrroEvent,
  DerivedSimulationState,
  FaultType,
  InspectorNodeGroundTruth,
  SchedulerNodeState,
  StageSlotState,
  StoryCaption,
  TaskState,
  ViewRole,
  WorkflowStageId,
} from '../types/arrro';

export const NODE_IDS = ['node-a', 'node-b', 'node-c', 'node-d'] as const;

const STAGE_DEFS: Array<{ id: WorkflowStageId; code: string; label: string }> = [
  { id: 'REPORT', code: '01', label: 'REPORT' },
  { id: 'TRUST', code: '02', label: 'TRUST' },
  { id: 'RISK', code: '03', label: 'RISK' },
  { id: 'PLACE', code: '04', label: 'PLACE' },
  { id: 'RUN', code: '05', label: 'RUN' },
  { id: 'LEARN', code: '06', label: 'LEARN' },
];

const STAGE_ORDER: WorkflowStageId[] = ['REPORT', 'TRUST', 'RISK', 'PLACE', 'RUN', 'LEARN'];

function createEmptyNode(nodeId: string): SchedulerNodeState {
  return {
    nodeId,
    claimed: null,
    trustByResource: {},
    uncertaintyByResource: {},
    meanTrust: null,
    meanUncertainty: null,
    currentTaskId: null,
    tasksAssigned: 0,
    tasksCompleted: 0,
    tasksDeadlineMet: 0,
    lastErrorMs: null,
    lastActualTimeMs: null,
    trustHistory: [],
  };
}

function createInitialStages(): Record<WorkflowStageId, StageSlotState> {
  const out = {} as Record<WorkflowStageId, StageSlotState>;
  for (const def of STAGE_DEFS) {
    out[def.id] = {
      id: def.id,
      code: def.code,
      label: def.label,
      status: 'idle',
      ts_ms: null,
      summary: null,
    };
  }
  return out;
}

export function createInitialSimulationState(): DerivedSimulationState {
  const nodes: Record<string, SchedulerNodeState> = {};
  for (const id of NODE_IDS) {
    nodes[id] = createEmptyNode(id);
  }
  return {
    meta: {
      policy: null,
      seed: null,
      lambdaParam: null,
      gitSha: null,
      startedAtMs: null,
      latestTsMs: null,
    },
    nodes,
    inspectorTruth: {},
    inspectorFaults: {},
    tasks: {},
    taskOrder: [],
    latestDecisionTaskId: null,
    activeTaskId: null,
    stages: createInitialStages(),
    currentStage: null,
    captions: [],
    eventCount: 0,
    faultEventCount: 0,
    timelineEvents: [],
  };
}

function meanOfRecord(rec: Record<string, number>): number | null {
  const vals = Object.values(rec);
  if (vals.length === 0) return null;
  return vals.reduce((acc, v) => acc + v, 0) / vals.length;
}

function advanceStage(
  stages: Record<WorkflowStageId, StageSlotState>,
  activeStage: WorkflowStageId,
  ts_ms: number,
  summary: string,
  extraDone?: Partial<Record<WorkflowStageId, { summary: string; ts_ms: number }>>,
): Record<WorkflowStageId, StageSlotState> {
  const next = { ...stages };
  const activeIdx = STAGE_ORDER.indexOf(activeStage);
  for (let i = 0; i < STAGE_ORDER.length; i++) {
    const id = STAGE_ORDER[i];
    const prev = next[id];
    if (i < activeIdx) {
      const override = extraDone?.[id];
      next[id] = {
        ...prev,
        status: 'done',
        ts_ms: override?.ts_ms ?? prev.ts_ms ?? ts_ms,
        summary: override?.summary ?? prev.summary,
      };
    } else if (i === activeIdx) {
      next[id] = {
        ...prev,
        status: 'active',
        ts_ms,
        summary,
      };
    } else {
      // Subsequent stages reset to idle for the new cycle
      next[id] = {
        ...prev,
        status: 'idle',
      };
    }
  }
  return next;
}

function pushCaption(
  captions: StoryCaption[],
  caption: Omit<StoryCaption, 'id'>,
  idx: number,
): StoryCaption[] {
  const next = [...captions, { ...caption, id: `cap-${caption.ts_ms}-${idx}` }];
  return next.length > 60 ? next.slice(next.length - 60) : next;
}

export function applyArrroEvent(
  state: DerivedSimulationState,
  ev: ArrroEvent,
): DerivedSimulationState {
  const eventIndex = state.eventCount + 1;
  const meta = {
    ...state.meta,
    startedAtMs: state.meta.startedAtMs ?? ev.ts_ms,
    latestTsMs:
      state.meta.latestTsMs === null ? ev.ts_ms : Math.max(state.meta.latestTsMs, ev.ts_ms),
  };

  let nodes = state.nodes;
  let inspectorTruth = state.inspectorTruth;
  let inspectorFaults = state.inspectorFaults;
  let tasks = state.tasks;
  let taskOrder = state.taskOrder;
  let latestDecisionTaskId = state.latestDecisionTaskId;
  let activeTaskId = state.activeTaskId;
  let stages = state.stages;
  let currentStage = state.currentStage;
  let captions = state.captions;
  let faultEventCount = state.faultEventCount;

  switch (ev.event) {
    case 'run_meta': {
      const cfgLambda =
        typeof ev.config?.lambda_param === 'number' ? ev.config.lambda_param : meta.lambdaParam;
      meta.policy = ev.policy;
      meta.seed = ev.seed;
      meta.lambdaParam = cfgLambda;
      meta.gitSha = ev.git_sha;
      captions = pushCaption(
        captions,
        {
          ts_ms: ev.ts_ms,
          text: `Run initialized with ${ev.policy.toUpperCase()} policy${
            cfgLambda !== null ? ` (λ=${cfgLambda})` : ''
          }`,
          tone: 'info',
          relatedNodeId: null,
          relatedTaskId: null,
        },
        eventIndex,
      );
      break;
    }

    case 'part_released': {
      const task: TaskState = {
        photoId: ev.photo_id,
        imagePath: ev.image_path ?? ev.thumbnail_ref ?? null,
        thumbnailRef: ev.thumbnail_ref ?? ev.image_path ?? null,
        trueLabel: ev.true_label ?? null,
        arrivalMs: ev.arrival_ms,
        deadlineMs: ev.deadline_ms,
        durationMs: ev.duration_ms ?? ev.deadline_ms - ev.arrival_ms,
        status: 'received',
        chosenNode: null,
        placementTsMs: null,
        candidates: [],
        lambda: null,
        reasonCodes: [],
        startMs: null,
        finishMs: null,
        deadlineMet: null,
        defectivePred: null,
        predictionCorrect: null,
        anomalyScore: null,
        blurScore: null,
        predictedTimeMs: null,
        actualTimeMs: null,
        errorMs: null,
      };
      tasks = { ...tasks, [ev.photo_id]: task };
      if (!taskOrder.includes(ev.photo_id)) {
        taskOrder = [...taskOrder, ev.photo_id];
      }
      activeTaskId = ev.photo_id;
      captions = pushCaption(
        captions,
        {
          ts_ms: ev.ts_ms,
          text: `Part ${ev.photo_id} arrived on belt (${task.durationMs ?? '?'}ms budget)`,
          tone: 'neutral',
          relatedNodeId: null,
          relatedTaskId: ev.photo_id,
        },
        eventIndex,
      );
      break;
    }

    case 'report_received': {
      const prevNode = nodes[ev.node_id] ?? createEmptyNode(ev.node_id);
      const updatedNode: SchedulerNodeState = {
        ...prevNode,
        claimed: {
          cpu_pct: ev.cpu_pct,
          ram_pct: ev.ram_pct,
          bandwidth_mbps: ev.bandwidth_mbps,
          latency_ms: ev.latency_ms,
          queue_length: ev.queue_length,
          report_age_s: ev.report_age_s,
          sequence: ev.sequence,
          ts_ms: ev.ts_ms,
        },
      };
      nodes = { ...nodes, [ev.node_id]: updatedNode };
      currentStage = 'REPORT';
      stages = advanceStage(
        stages,
        'REPORT',
        ev.ts_ms,
        `${ev.node_id} seq#${ev.sequence} · CPU ${ev.cpu_pct.toFixed(0)}% · ${ev.latency_ms.toFixed(1)}ms`,
      );
      if (ev.report_age_s > 5.0) {
        captions = pushCaption(
          captions,
          {
            ts_ms: ev.ts_ms,
            text: `${ev.node_id} report is ${ev.report_age_s.toFixed(1)}s stale (seq #${ev.sequence})`,
            tone: 'warning',
            relatedNodeId: ev.node_id,
            relatedTaskId: activeTaskId,
          },
          eventIndex,
        );
      }
      break;
    }

    case 'reliability_updated': {
      const prevNode = nodes[ev.node_id] ?? createEmptyNode(ev.node_id);
      const prevTrust = prevNode.meanTrust;
      const trustByResource = {
        ...prevNode.trustByResource,
        [ev.resource]: ev.reliability,
      };
      const uncertaintyByResource = {
        ...prevNode.uncertaintyByResource,
        [ev.resource]: ev.uncertainty,
      };
      const meanTrust = meanOfRecord(trustByResource);
      const meanUncertainty = meanOfRecord(uncertaintyByResource);

      // Record one trustHistory snapshot on the last resource of a report ('queue_length') or when history empty
      let trustHistory = prevNode.trustHistory;
      if (
        (ev.resource === 'queue_length' || trustHistory.length === 0) &&
        meanTrust !== null &&
        meanUncertainty !== null
      ) {
        trustHistory = [
          ...trustHistory,
          {
            ts_ms: ev.ts_ms,
            meanTrust,
            meanUncertainty,
            source: 'report',
          },
        ];
      }

      nodes = {
        ...nodes,
        [ev.node_id]: {
          ...prevNode,
          trustByResource,
          uncertaintyByResource,
          meanTrust,
          meanUncertainty,
          trustHistory,
        },
      };

      currentStage = 'TRUST';
      stages = advanceStage(
        stages,
        'TRUST',
        ev.ts_ms,
        `${ev.node_id} trust ${meanTrust !== null ? meanTrust.toFixed(2) : '—'} (±${
          meanUncertainty !== null ? meanUncertainty.toFixed(2) : '—'
        })`,
      );

      if (
        ev.resource === 'queue_length' &&
        prevTrust !== null &&
        meanTrust !== null &&
        meanTrust < prevTrust - 0.08
      ) {
        captions = pushCaption(
          captions,
          {
            ts_ms: ev.ts_ms,
            text: `Trust in ${ev.node_id} dropped from ${prevTrust.toFixed(2)} to ${meanTrust.toFixed(2)}`,
            tone: 'warning',
            relatedNodeId: ev.node_id,
            relatedTaskId: activeTaskId,
          },
          eventIndex,
        );
      }
      break;
    }

    case 'placement_decided': {
      const taskId = ev.photo_id || ev.task_id || '';
      const existingTask = tasks[taskId];
      if (existingTask) {
        tasks = {
          ...tasks,
          [taskId]: {
            ...existingTask,
            status: 'assigned',
            chosenNode: ev.chosen_node,
            placementTsMs: ev.ts_ms,
            candidates: ev.candidates,
            lambda: ev.lambda,
            reasonCodes: ev.reason_codes,
          },
        };
      }
      const chosenPrev = nodes[ev.chosen_node] ?? createEmptyNode(ev.chosen_node);
      nodes = {
        ...nodes,
        [ev.chosen_node]: {
          ...chosenPrev,
          currentTaskId: taskId || chosenPrev.currentTaskId,
          tasksAssigned: chosenPrev.tasksAssigned + 1,
        },
      };
      latestDecisionTaskId = taskId || latestDecisionTaskId;
      activeTaskId = taskId || activeTaskId;
      meta.lambdaParam = ev.lambda;
      currentStage = 'PLACE';
      stages = advanceStage(
        stages,
        'PLACE',
        ev.ts_ms,
        `${taskId} → ${ev.chosen_node} (obj ${ev.objective.toFixed(3)})`,
        {
          RISK: {
            ts_ms: ev.ts_ms,
            summary: `risk ${ev.decision_risk.toFixed(3)} · λ=${ev.lambda}`,
          },
        },
      );
      captions = pushCaption(
        captions,
        {
          ts_ms: ev.ts_ms,
          text: `${taskId} placed on ${ev.chosen_node} (obj ${ev.objective.toFixed(3)}, risk ${ev.decision_risk.toFixed(3)})`,
          tone: 'accent',
          relatedNodeId: ev.chosen_node,
          relatedTaskId: taskId,
        },
        eventIndex,
      );
      break;
    }

    case 'execution_finished': {
      const existingTask = tasks[ev.photo_id];
      const alreadyCompleted = existingTask?.status === 'completed';
      const execMs = ev.finish_ms - ev.start_ms;
      const deadlineMet = ev.success === true;
      if (existingTask) {
        tasks = {
          ...tasks,
          [ev.photo_id]: {
            ...existingTask,
            status: 'completed',
            chosenNode: existingTask.chosenNode ?? ev.node_id,
            startMs: ev.start_ms,
            finishMs: ev.finish_ms,
            deadlineMet,
            defectivePred: ev.defective_pred ?? null,
            predictionCorrect: ev.prediction_correct ?? null,
            anomalyScore: ev.anomaly_score ?? null,
            blurScore: ev.blur_score ?? null,
          },
        };
      }
      const prevNode = nodes[ev.node_id] ?? createEmptyNode(ev.node_id);
      nodes = {
        ...nodes,
        [ev.node_id]: {
          ...prevNode,
          currentTaskId: prevNode.currentTaskId === ev.photo_id ? null : prevNode.currentTaskId,
          tasksCompleted: alreadyCompleted ? prevNode.tasksCompleted : prevNode.tasksCompleted + 1,
          tasksDeadlineMet: alreadyCompleted
            ? prevNode.tasksDeadlineMet
            : prevNode.tasksDeadlineMet + (deadlineMet ? 1 : 0),
        },
      };
      const predLabel =
        ev.defective_pred === true ? 'DEFECT' : ev.defective_pred === false ? 'PASS' : 'DONE';
      const deadlineText = ev.success ? 'ON TIME' : 'DEADLINE MISSED';
      currentStage = 'RUN';
      stages = advanceStage(
        stages,
        'RUN',
        ev.ts_ms,
        `${ev.node_id} ${execMs}ms · ${predLabel} · ${deadlineText}`,
      );
      captions = pushCaption(
        captions,
        {
          ts_ms: ev.ts_ms,
          text: `${ev.node_id} completed ${ev.photo_id} in ${execMs}ms (${predLabel}, ${deadlineText})`,
          tone: ev.success ? 'healthy' : 'fault',
          relatedNodeId: ev.node_id,
          relatedTaskId: ev.photo_id,
        },
        eventIndex,
      );
      break;
    }

    case 'feedback_applied': {
      const existingTask = tasks[ev.photo_id];
      if (existingTask) {
        tasks = {
          ...tasks,
          [ev.photo_id]: {
            ...existingTask,
            predictedTimeMs: ev.predicted_time_ms,
            actualTimeMs: ev.actual_time_ms,
            errorMs: ev.error_ms,
          },
        };
      }
      const prevNode = nodes[ev.node_id] ?? createEmptyNode(ev.node_id);
      let trustByResource = prevNode.trustByResource;
      let meanTrust = prevNode.meanTrust;
      if (typeof ev.updated_trust === 'number') {
        meanTrust = ev.updated_trust;
      } else if (ev.updated_trust && typeof ev.updated_trust === 'object') {
        trustByResource = { ...prevNode.trustByResource, ...ev.updated_trust };
        meanTrust = meanOfRecord(trustByResource);
      }

      const trustHistory =
        meanTrust !== null
          ? [
              ...prevNode.trustHistory,
              {
                ts_ms: ev.ts_ms,
                meanTrust,
                meanUncertainty: prevNode.meanUncertainty ?? 0,
                source: 'feedback' as const,
                errorMs: ev.error_ms,
              },
            ]
          : prevNode.trustHistory;

      nodes = {
        ...nodes,
        [ev.node_id]: {
          ...prevNode,
          trustByResource,
          meanTrust,
          lastErrorMs: ev.error_ms,
          lastActualTimeMs: ev.actual_time_ms,
          trustHistory,
        },
      };

      const errSign = ev.error_ms >= 0 ? '+' : '';
      currentStage = 'LEARN';
      stages = advanceStage(
        stages,
        'LEARN',
        ev.ts_ms,
        `${ev.node_id} err ${errSign}${ev.error_ms.toFixed(1)}ms · trust ${
          meanTrust !== null ? meanTrust.toFixed(2) : '—'
        }`,
      );

      if (Math.abs(ev.error_ms) > 50) {
        captions = pushCaption(
          captions,
          {
            ts_ms: ev.ts_ms,
            text: `Feedback on ${ev.node_id}: ${errSign}${ev.error_ms.toFixed(
              0,
            )}ms latency error, trust → ${meanTrust !== null ? meanTrust.toFixed(2) : '—'}`,
            tone: 'warning',
            relatedNodeId: ev.node_id,
            relatedTaskId: ev.photo_id,
          },
          eventIndex,
        );
      }
      break;
    }

    case 'fault_injected':
    case 'fault_cleared': {
      faultEventCount += 1;
      const isInjected = ev.event === 'fault_injected';
      const existingFaults =
        inspectorFaults[ev.node_id] ?? inspectorTruth[ev.node_id]?.activeFaults ?? [];
      const nextFaults: FaultType[] = isInjected
        ? Array.from(new Set([...existingFaults, ev.fault_type]))
        : existingFaults.filter((f) => f !== ev.fault_type);

      inspectorFaults = {
        ...inspectorFaults,
        [ev.node_id]: nextFaults,
      };

      const prevTruth = inspectorTruth[ev.node_id];
      if (prevTruth) {
        inspectorTruth = {
          ...inspectorTruth,
          [ev.node_id]: {
            ...prevTruth,
            activeFaults: nextFaults,
            ts_ms: ev.ts_ms,
          },
        };
      }

      captions = pushCaption(
        captions,
        {
          ts_ms: ev.ts_ms,
          text: `${isInjected ? 'Fault injected' : 'Fault cleared'} on ${ev.node_id}: ${ev.fault_type.toUpperCase()}`,
          tone: isInjected ? 'fault' : 'info',
          relatedNodeId: ev.node_id,
          relatedTaskId: null,
          inspectorOnly: true,
        },
        eventIndex,
      );
      break;
    }

    case 'ground_truth_observed': {
      const faults = ev.active_faults ?? [];
      const truth: InspectorNodeGroundTruth = {
        nodeId: ev.node_id,
        realCpuPct: ev.real_cpu_pct,
        realRamPct: ev.real_ram_pct,
        realBandwidthMbps: ev.real_bandwidth_mbps,
        realLatencyMs: ev.real_latency_ms,
        claimedCpuPct: ev.claimed_cpu_pct ?? null,
        claimedRamPct: ev.claimed_ram_pct ?? null,
        claimedLatencyMs: ev.claimed_latency_ms ?? null,
        activeFaults: faults,
        ts_ms: ev.ts_ms,
      };
      inspectorTruth = { ...inspectorTruth, [ev.node_id]: truth };
      inspectorFaults = { ...inspectorFaults, [ev.node_id]: faults };
      break;
    }
  }

  return {
    meta,
    nodes,
    inspectorTruth,
    inspectorFaults,
    tasks,
    taskOrder,
    latestDecisionTaskId,
    activeTaskId,
    stages,
    currentStage,
    captions,
    eventCount: eventIndex,
    faultEventCount,
    timelineEvents: [...state.timelineEvents, ev],
  };
}

export interface TaskOutcomeCounts {
  total: number;
  completed: number;
  met: number;
  missed: number;
}

/**
 * Single source of truth for deadline-met counts across TopBar, Belt, NodeCards,
 * DeadlineRings, and Comparison/Results:
 * deadline met = execution_finished.success === true.
 */
export function computeTaskOutcomeCounts(
  state: DerivedSimulationState,
): TaskOutcomeCounts {
  let completed = 0;
  let met = 0;
  for (const id of state.taskOrder) {
    const t = state.tasks[id];
    if (!t || t.status !== 'completed') continue;
    completed += 1;
    if (t.deadlineMet === true) {
      met += 1;
    }
  }
  return {
    total: state.taskOrder.length,
    completed,
    met,
    missed: completed - met,
  };
}

export function reduceEvents(events: ArrroEvent[]): DerivedSimulationState {
  let state = createInitialSimulationState();
  for (const ev of events) {
    state = applyArrroEvent(state, ev);
  }
  return state;
}

export function isInspectorOnlyEvent(ev: ArrroEvent): boolean {
  return (
    ev.event === 'ground_truth_observed' ||
    ev.event === 'fault_injected' ||
    ev.event === 'fault_cleared'
  );
}

/**
 * Enforce strict Scheduler vs Inspector view separation:
 * in Scheduler view, strip all fault_injected, fault_cleared, and ground_truth_observed
 * data from every visual, caption, and timeline marker.
 */
export function projectStateForView(
  state: DerivedSimulationState,
  viewRole: ViewRole,
): DerivedSimulationState {
  if (viewRole === 'inspector') {
    return state;
  }
  return {
    ...state,
    inspectorTruth: {},
    inspectorFaults: {},
    captions: state.captions.filter((c) => !c.inspectorOnly),
    timelineEvents: state.timelineEvents.filter((ev) => !isInspectorOnlyEvent(ev)),
    faultEventCount: 0,
  };
}

/**
 * Rebuild complete derived state from all events up to targetTsMs (inclusive).
 * Used by the event-sourced Replay scrubber.
 */
export function reconstructStateAtTime(
  events: ArrroEvent[],
  targetTsMs: number,
): DerivedSimulationState {
  let state = createInitialSimulationState();
  for (const ev of events) {
    if (ev.ts_ms <= targetTsMs) {
      state = applyArrroEvent(state, ev);
    }
  }
  return state;
}

