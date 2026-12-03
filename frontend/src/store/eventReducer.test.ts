import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {
  computeTaskOutcomeCounts,
  isInspectorOnlyEvent,
  NODE_IDS,
  projectStateForView,
  reconstructStateAtTime,
  reduceEvents,
} from './eventReducer.ts';
import type { ArrroEvent } from '../types/arrro.ts';

function loadSampleArrroEvents(): ArrroEvent[] {
  const samplePath = path.resolve(
    process.cwd(),
    'public/sample-data/arrro-events.jsonl',
  );
  const raw = fs.readFileSync(samplePath, 'utf8');
  return raw
    .split(/\r?\n/)
    .filter((l) => l.trim().length > 0)
    .map((l) => JSON.parse(l) as ArrroEvent);
}

describe('Scheduler vs Inspector view isolation', () => {
  it('strips all fault_injected, fault_cleared, and ground_truth_observed data in Scheduler view', () => {
    const events = loadSampleArrroEvents();
    const fullState = reduceEvents(events);

    // Sanity check: the recorded sample run actually contains all three inspector-only event types
    assert.ok(
      events.some((e) => e.event === 'fault_injected'),
      'sample data must include fault_injected',
    );
    assert.ok(
      events.some((e) => e.event === 'fault_cleared'),
      'sample data must include fault_cleared',
    );
    assert.ok(
      events.some((e) => e.event === 'ground_truth_observed'),
      'sample data must include ground_truth_observed',
    );
    assert.ok(
      Object.keys(fullState.inspectorTruth).length > 0,
      'raw state should capture inspectorTruth',
    );
    assert.ok(fullState.faultEventCount > 0, 'raw state should count fault events');

    const schedulerState = projectStateForView(fullState, 'scheduler');

    // 1. Visual node ground truth and fault flags must be completely empty
    assert.deepEqual(schedulerState.inspectorTruth, {});
    assert.deepEqual(schedulerState.inspectorFaults, {});
    assert.equal(schedulerState.faultEventCount, 0);

    // 2. Story captions must contain zero inspector-only / fault captions
    for (const cap of schedulerState.captions) {
      assert.notEqual(cap.inspectorOnly, true);
      assert.doesNotMatch(cap.text, /Fault (injected|cleared)/i);
    }

    // 3. Timeline markers / events must contain zero fault_injected, fault_cleared, or ground_truth_observed
    for (const ev of schedulerState.timelineEvents) {
      assert.equal(
        isInspectorOnlyEvent(ev),
        false,
        `Scheduler timeline leaked ${ev.event}`,
      );
      assert.notEqual(ev.event, 'fault_injected');
      assert.notEqual(ev.event, 'fault_cleared');
      assert.notEqual(ev.event, 'ground_truth_observed');
    }

    // 4. Inspector view preserves ground truth and fault timeline markers
    const inspectorState = projectStateForView(fullState, 'inspector');
    assert.ok(Object.keys(inspectorState.inspectorTruth).length > 0);
    assert.ok(
      inspectorState.timelineEvents.some((e) => e.event === 'fault_injected'),
    );
    assert.ok(
      inspectorState.timelineEvents.some((e) => e.event === 'ground_truth_observed'),
    );
  });

  it('reconstructStateAtTime rebuilds state accurately up to targetTsMs', () => {
    const events = loadSampleArrroEvents();
    const earlyIdx = Math.floor(events.length * 0.25);
    const lateIdx = Math.floor(events.length * 0.85);
    const earlyTs = events[earlyIdx].ts_ms;
    const lateTs = events[lateIdx].ts_ms;

    const lateState = reconstructStateAtTime(events, lateTs);
    const earlyState = reconstructStateAtTime(events, earlyTs);

    assert.equal(
      earlyState.eventCount,
      events.filter((e) => e.ts_ms <= earlyTs).length,
    );
    assert.ok(lateState.taskOrder.length > earlyState.taskOrder.length);
    assert.ok(
      lateState.nodes['node-c'].trustHistory.length >=
        earlyState.nodes['node-c'].trustHistory.length,
    );
    // Seeking backwards must drop later tasks and later fault events
    for (const tid of earlyState.taskOrder) {
      assert.ok(earlyState.tasks[tid].arrivalMs <= earlyTs);
    }
    assert.equal(
      projectStateForView(earlyState, 'scheduler').timelineEvents.some(
        isInspectorOnlyEvent,
      ),
      false,
    );
  });

  it('computes identical deadline-met counts (success === true) across top bar, belt, node cards, and deadline rings', () => {
    const t0 = 1_796_240_000_000;
    const mixedEvents: ArrroEvent[] = [
      { ts_ms: t0, event: 'run_meta', policy: 'arrro', seed: 42, config: {}, git_sha: 'abc' },
      // Task 1: success=true, verdict="pass"
      { ts_ms: t0 + 10, event: 'part_released', photo_id: 'p1', arrival_ms: t0 + 10, deadline_ms: t0 + 110, duration_ms: 100 },
      { ts_ms: t0 + 15, event: 'placement_decided', photo_id: 'p1', chosen_node: 'node-a', candidates: [{ node_id: 'node-a', objective: 1.1 }], performance_cost: 0.1, decision_risk: 0.5, objective: 1.1, lambda: 2, reason_codes: [] },
      { ts_ms: t0 + 80, event: 'execution_finished', photo_id: 'p1', node_id: 'node-a', start_ms: t0 + 20, finish_ms: t0 + 80, success: true, verdict: 'pass', defective_pred: true },
      // Task 2: success=false, verdict="fail"
      { ts_ms: t0 + 100, event: 'part_released', photo_id: 'p2', arrival_ms: t0 + 100, deadline_ms: t0 + 195, duration_ms: 95 },
      { ts_ms: t0 + 105, event: 'placement_decided', photo_id: 'p2', chosen_node: 'node-c', candidates: [{ node_id: 'node-c', objective: 1.2 }], performance_cost: 0.1, decision_risk: 0.55, objective: 1.2, lambda: 2, reason_codes: [] },
      { ts_ms: t0 + 230, event: 'execution_finished', photo_id: 'p2', node_id: 'node-c', start_ms: t0 + 110, finish_ms: t0 + 230, success: false, verdict: 'fail', defective_pred: false },
      // Task 3: success=true, even if verdict string differs, deadlineMet follows success === true
      { ts_ms: t0 + 250, event: 'part_released', photo_id: 'p3', arrival_ms: t0 + 250, deadline_ms: t0 + 430, duration_ms: 180 },
      { ts_ms: t0 + 255, event: 'placement_decided', photo_id: 'p3', chosen_node: 'node-d', candidates: [{ node_id: 'node-d', objective: 1.0 }], performance_cost: 0.1, decision_risk: 0.45, objective: 1.0, lambda: 2, reason_codes: [] },
      { ts_ms: t0 + 340, event: 'execution_finished', photo_id: 'p3', node_id: 'node-d', start_ms: t0 + 260, finish_ms: t0 + 340, success: true, verdict: 'pass', defective_pred: false },
      // Task 4: still in-flight (not completed yet)
      { ts_ms: t0 + 400, event: 'part_released', photo_id: 'p4', arrival_ms: t0 + 400, deadline_ms: t0 + 580, duration_ms: 180 },
    ];

    const state = reduceEvents(mixedEvents);
    const counts = computeTaskOutcomeCounts(state);

    // Top bar & Comparison single source of truth
    assert.equal(counts.total, 4);
    assert.equal(counts.completed, 3);
    assert.equal(counts.met, 2);
    assert.equal(counts.missed, 1);
    assert.equal(counts.met + counts.missed, counts.completed);

    // Belt / Deadline rings task list
    const tasks = state.taskOrder.map((id) => state.tasks[id]);
    const beltCompleted = tasks.filter((t) => t.status === 'completed').length;
    const beltMet = tasks.filter((t) => t.status === 'completed' && t.deadlineMet === true).length;
    assert.equal(beltCompleted, counts.completed);
    assert.equal(beltMet, counts.met);

    // Node cards sum
    const nodeCompletedSum = NODE_IDS.reduce((acc, id) => acc + state.nodes[id].tasksCompleted, 0);
    const nodeMetSum = NODE_IDS.reduce((acc, id) => acc + state.nodes[id].tasksDeadlineMet, 0);
    assert.equal(nodeCompletedSum, counts.completed);
    assert.equal(nodeMetSum, counts.met);
  });
});
