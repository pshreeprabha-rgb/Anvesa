import React, { useMemo, useState } from 'react';
import { ConveyorBelt } from './components/ConveyorBelt';
import { DeadlineRings } from './components/DeadlineRings';
import { LearningPanel } from './components/LearningPanel';
import { NetworkTopology } from './components/NetworkTopology';
import { NodeCard } from './components/NodeCard';
import { NodeDetailPanel } from './components/NodeDetailPanel';
import { SixStageStrip } from './components/SixStageStrip';
import { StoryBanner } from './components/StoryBanner';
import { TimelineScrubber } from './components/TimelineScrubber';
import { TopControlBar } from './components/TopControlBar';
import { WhyThisNodePanel } from './components/WhyThisNodePanel';
import { Panel, StatusBadge } from './components/ui/Primitives';
import { useArrroController } from './hooks/useArrroController';
import { NODE_IDS, projectStateForView } from './store/eventReducer';
import styles from './App.module.css';

function formatRuntime(
  startedAtMs: number | null,
  clockMs: number | null,
): string {
  if (startedAtMs === null || clockMs === null) return 'elapsed 0.0s';
  const sec = Math.max(0, (clockMs - startedAtMs) / 1000);
  return `elapsed ${sec.toFixed(1)}s`;
}

export const App: React.FC = () => {
  const ctrl = useArrroController();
  const [selectedNodeId, setSelectedNodeId] = useState<string>('node-c');
  const [selectedTaskId, setSelectedTaskId] = useState<string | null>(null);
  const [storyEnabled, setStoryEnabled] = useState<boolean>(true);
  const [highlightedNodeId, setHighlightedNodeId] = useState<string | null>(null);

  // Strict Scheduler vs Inspector projection enforced for all visuals, captions & timeline
  const simState = useMemo(
    () => projectStateForView(ctrl.simState, ctrl.viewRole),
    [ctrl.simState, ctrl.viewRole],
  );

  const activeTask = useMemo(() => {
    const id = selectedTaskId ?? simState.activeTaskId;
    return id ? simState.tasks[id] ?? null : null;
  }, [selectedTaskId, simState.activeTaskId, simState.tasks]);

  const decisionTask = useMemo(() => {
    if (selectedTaskId && simState.tasks[selectedTaskId]?.candidates.length) {
      return simState.tasks[selectedTaskId];
    }
    const id = simState.latestDecisionTaskId;
    return id ? simState.tasks[id] ?? null : null;
  }, [selectedTaskId, simState.latestDecisionTaskId, simState.tasks]);

  const selectedNode = simState.nodes[selectedNodeId] ?? simState.nodes['node-a'];
  const selectedInspectorTruth =
    ctrl.viewRole === 'inspector'
      ? simState.inspectorTruth[selectedNodeId]
      : undefined;

  return (
    <div className={styles.app}>
      {/* 1. Identity, status, runtime, controls */}
      <TopControlBar
        mode={ctrl.mode}
        onChangeMode={ctrl.setMode}
        viewRole={ctrl.viewRole}
        onChangeViewRole={ctrl.setViewRole}
        apiBaseUrl={ctrl.apiBaseUrl}
        onChangeApiBaseUrl={ctrl.setApiBaseUrl}
        samplePolicy={ctrl.samplePolicy}
        onChangeSamplePolicy={ctrl.setSamplePolicy}
        samplePlaying={ctrl.samplePlaying}
        onToggleSamplePlay={() => ctrl.setSamplePlaying((p) => !p)}
        onStepSample={ctrl.stepSample}
        onRestartSample={ctrl.restartSample}
        onJumpSampleToEnd={ctrl.jumpSampleToEnd}
        sampleCursor={ctrl.sampleCursor}
        sampleEventsCount={ctrl.sampleEventsCount}
        connectionHealth={ctrl.connectionHealth}
        experimentStatus={ctrl.experimentStatus}
        controlPending={ctrl.controlPending}
        actionError={ctrl.actionError}
        sampleLoadError={ctrl.sampleLoadError}
        config={ctrl.config}
        onChangeConfig={ctrl.setConfig}
        onStart={ctrl.startExperiment}
        onPause={ctrl.pauseExperiment}
        onResume={ctrl.resumeExperiment}
        onReset={ctrl.resetExperiment}
        runtimeLabel={formatRuntime(
          simState.meta.startedAtMs,
          ctrl.activeClockMs ?? simState.meta.latestTsMs,
        )}
        replaySourceLabel={ctrl.replaySourceLabel}
        savedComparisons={ctrl.savedComparisons}
        onLoadComparisonIntoReplay={ctrl.loadComparisonIntoReplay}
        onLoadSampleIntoReplay={ctrl.loadSampleIntoReplay}
      />

      {/* 2. Six-stage strip and one-line story caption */}
      <SixStageStrip stages={simState.stages} />

      <StoryBanner
        captions={simState.captions}
        enabled={storyEnabled}
        onToggleEnabled={() => setStoryEnabled((v) => !v)}
        viewRole={ctrl.viewRole}
        onHighlight={(nid, tid) => {
          if (nid) {
            setSelectedNodeId(nid);
            setHighlightedNodeId(nid);
          }
          if (tid) setSelectedTaskId(tid);
        }}
      />

      {/* 3. Primary Visual Area: Belt (left), Topology (center), Node Detail (right) */}
      <div className={styles.primaryGrid}>
        <Panel
          index="01"
          title="Conveyor Belt"
          meta={
            <StatusBadge tone="accent">
              {`${simState.taskOrder.length} PARTS`}
            </StatusBadge>
          }
        >
          <ConveyorBelt
            tasks={simState.tasks}
            taskOrder={simState.taskOrder}
            selectedTaskId={selectedTaskId ?? simState.activeTaskId}
            onSelectTask={(tid) => setSelectedTaskId(tid)}
            mode={ctrl.mode}
            apiBaseUrl={ctrl.apiBaseUrl}
            preferSampleAssets={ctrl.mode === 'replay' && ctrl.replayUsesSampleAssets}
          />
        </Panel>

        <Panel
          index="02"
          title="Scheduler Topology"
          meta={
            <span className="mono">
              {simState.meta.policy
                ? `${simState.meta.policy.toUpperCase()} · ${simState.eventCount} events`
                : 'IDLE'}
            </span>
          }
        >
          <NetworkTopology
            policy={simState.meta.policy}
            lambdaParam={simState.meta.lambdaParam}
            nodes={simState.nodes}
            inspectorTruth={simState.inspectorTruth}
            inspectorFaults={simState.inspectorFaults}
            viewRole={ctrl.viewRole}
            selectedNodeId={selectedNodeId}
            onSelectNode={(nid) => {
              setSelectedNodeId(nid);
              setHighlightedNodeId(null);
            }}
            activeTask={activeTask}
            highlightedNodeId={highlightedNodeId}
          />
        </Panel>

        <Panel
          index="03"
          title={`Node Detail · ${selectedNodeId.toUpperCase()}`}
          className={styles.detailCol}
          meta={
            <StatusBadge tone={ctrl.viewRole === 'inspector' ? 'warning' : 'info'}>
              {ctrl.viewRole === 'inspector' ? 'INSPECTOR' : 'SCHEDULER'}
            </StatusBadge>
          }
        >
          <NodeDetailPanel
            node={selectedNode}
            inspectorTruth={selectedInspectorTruth}
            inspectorFaults={
              ctrl.viewRole === 'inspector'
                ? simState.inspectorFaults[selectedNodeId]
                : undefined
            }
            viewRole={ctrl.viewRole}
            mode={ctrl.mode}
            pendingFaults={ctrl.pendingFaults}
            onToggleFault={ctrl.toggleNodeFault}
            onSwitchToInspector={() => ctrl.setViewRole('inspector')}
          />
        </Panel>
      </div>

      {/* 4. Four Interactive Node Cards */}
      <div className={styles.nodesRow}>
        {NODE_IDS.map((nid) => (
          <NodeCard
            key={nid}
            node={simState.nodes[nid]}
            inspectorTruth={
              ctrl.viewRole === 'inspector'
                ? simState.inspectorTruth[nid]
                : undefined
            }
            inspectorFaults={
              ctrl.viewRole === 'inspector'
                ? simState.inspectorFaults[nid]
                : undefined
            }
            viewRole={ctrl.viewRole}
            selected={selectedNodeId === nid}
            onSelect={() => {
              setSelectedNodeId(nid);
              setHighlightedNodeId(null);
            }}
          />
        ))}
      </div>

      {/* 5. Phase 5: Why this node & Deadline rings */}
      <div className={styles.secondaryGrid}>
        <Panel
          index="04"
          title="Why This Node?"
          meta={
            decisionTask ? (
              <span className="mono">{decisionTask.photoId}</span>
            ) : (
              <span className="mono">NO DECISION</span>
            )
          }
        >
          <WhyThisNodePanel
            task={decisionTask}
            policy={simState.meta.policy}
          />
        </Panel>

        <Panel
          index="05"
          title="Deadline Rings"
          meta={
            <span className="mono">
              {ctrl.mode === 'replay' ? 'REPLAY CLOCK' : 'EXPERIMENT CLOCK'}
            </span>
          }
        >
          <DeadlineRings
            tasks={simState.tasks}
            taskOrder={simState.taskOrder}
            clockMs={ctrl.activeClockMs}
            selectedTaskId={selectedTaskId ?? simState.activeTaskId}
            onSelectTask={(tid) => setSelectedTaskId(tid)}
          />
        </Panel>
      </div>

      {/* 6. Phase 5 & 6: Learning Panel + Event-Sourced Timeline Scrubber */}
      <Panel
        index="06"
        title="Learning & Trust Adaptation"
        meta={
          <StatusBadge tone={ctrl.viewRole === 'inspector' ? 'warning' : 'info'}>
            {ctrl.viewRole === 'inspector' ? 'CLAIMED VS ACTUAL' : 'SCHEDULER TRUST'}
          </StatusBadge>
        }
      >
        <LearningPanel
          nodes={simState.nodes}
          inspectorTruth={simState.inspectorTruth}
          tasks={simState.tasks}
          taskOrder={simState.taskOrder}
          startedAtMs={simState.meta.startedAtMs}
          viewRole={ctrl.viewRole}
        />
      </Panel>

      <Panel
        index="07"
        title="Event Timeline & Replay Scrubber"
        meta={
          <StatusBadge tone={ctrl.mode === 'replay' ? 'accent' : 'neutral'}>
            {ctrl.mode === 'replay' ? 'REPLAY ACTIVE' : 'EVENT LOG'}
          </StatusBadge>
        }
      >
        <TimelineScrubber
          events={simState.timelineEvents}
          minTsMs={ctrl.timelineBounds.minTsMs}
          maxTsMs={ctrl.timelineBounds.maxTsMs}
          cursorMs={
            ctrl.mode === 'replay'
              ? ctrl.replayCursorMs
              : ctrl.timelineBounds.maxTsMs
          }
          isReplayMode={ctrl.mode === 'replay'}
          isPlaying={ctrl.replayPlaying}
          speed={ctrl.replaySpeed}
          viewRole={ctrl.viewRole}
          onTogglePlay={() => ctrl.setReplayPlaying((p) => !p)}
          onSeekMs={ctrl.seekReplayMs}
          onStepEvents={ctrl.stepReplayEvents}
          onChangeSpeed={ctrl.setReplaySpeed}
          onEnterReplayAt={ctrl.enterReplayAt}
        />
      </Panel>

      <div className={styles.phaseBanner}>
        <span className="mono">
          PHASES 1–6 COMPLETE · Why this node · Deadline rings (replay/experiment clock) · Learning panel · Replay scrubber with full reconstruction
        </span>
        <span className="mono">
          Queued for Phases 7–8: Plain vs ARRRO comparison · /stats/verdict · How it works diagram
        </span>
      </div>
    </div>
  );
};

export default App;
