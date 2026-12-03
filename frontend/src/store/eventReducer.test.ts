import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {
  isInspectorOnlyEvent,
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
});
