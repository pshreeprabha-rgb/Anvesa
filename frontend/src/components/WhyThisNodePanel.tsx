import React from 'react';
import type { PlacementCandidate, TaskState } from '../types/arrro';
import { EmptyState, StatusBadge } from './ui/Primitives';
import styles from './WhyThisNodePanel.module.css';

interface WhyThisNodePanelProps {
  task: TaskState | null;
  policy: string | null;
}

function numVal(v: number | undefined): number {
  return typeof v === 'number' && Number.isFinite(v) ? v : 0;
}

function buildSentence(
  task: TaskState,
  sorted: PlacementCandidate[],
  policy: string | null,
): string {
  const winner = sorted.find((c) => c.node_id === task.chosenNode) ?? sorted[0];
  if (!winner) return `Placed ${task.photoId} on ${task.chosenNode}.`;
  const runnerUp = sorted.find((c) => c.node_id !== winner.node_id);

  if (policy === 'greedy') {
    return `Plain scheduler placed ${task.photoId} on ${winner.node_id} with lowest claimed cost ${numVal(winner.cost).toFixed(3)} (${numVal(winner.expected_time).toFixed(1)}ms expected, risk ignored).`;
  }
  const runnerPart = runnerUp
    ? `, ahead of ${runnerUp.node_id} (obj ${winner.objective.toFixed(3)} vs ${runnerUp.objective.toFixed(3)})`
    : '';
  return `ARRRO placed ${task.photoId} on ${winner.node_id}: objective ${winner.objective.toFixed(3)} (cost ${numVal(winner.cost).toFixed(3)}, risk ${numVal(winner.risk).toFixed(3)}, λ=${task.lambda ?? '—'})${runnerPart}.`;
}

export const WhyThisNodePanel: React.FC<WhyThisNodePanelProps> = ({
  task,
  policy,
}) => {
  if (!task || !task.chosenNode || task.candidates.length === 0) {
    return (
      <EmptyState message="Placement breakdown not available yet. Waiting for placement_decided event." />
    );
  }

  const sorted = [...task.candidates].sort((a, b) => a.objective - b.objective);
  const maxTime = Math.max(1, ...sorted.map((c) => numVal(c.expected_time)));
  const maxRisk = Math.max(0.01, ...sorted.map((c) => numVal(c.risk)));
  const maxCost = Math.max(0.01, ...sorted.map((c) => numVal(c.cost)));
  const maxObj = Math.max(0.01, ...sorted.map((c) => c.objective));

  const renderMetricCell = (
    val: number | undefined,
    max: number,
    unit: string,
    decimals: number,
    color: string,
  ) => {
    const hasVal = typeof val === 'number' && Number.isFinite(val);
    const pct = hasVal ? Math.min(100, Math.max(2, (val / max) * 100)) : 0;
    return (
      <div className={styles.metricCell}>
        <span className={styles.metricVal}>
          {hasVal ? `${val.toFixed(decimals)}${unit}` : '—'}
        </span>
        <div className={styles.barTrack}>
          <div
            className={styles.barFill}
            style={{ width: `${pct}%`, background: color }}
          />
        </div>
      </div>
    );
  };

  return (
    <div className={styles.wrap}>
      <div className={styles.sentence}>{buildSentence(task, sorted, policy)}</div>

      <div className={styles.metaRow}>
        <StatusBadge tone="accent">{`TASK ${task.photoId}`}</StatusBadge>
        <span>{`CHOSEN: ${task.chosenNode}`}</span>
        <span>{`λ=${task.lambda ?? '—'}`}</span>
        {task.reasonCodes.length > 0 && (
          <span>{`CODES: ${task.reasonCodes.join(', ')}`}</span>
        )}
      </div>

      <div className={styles.table}>
        <div className={styles.headerRow}>
          <span>Node</span>
          <span>Exp. Time</span>
          <span>Risk</span>
          <span>Cost</span>
          <span>Objective</span>
        </div>

        {sorted.map((cand) => {
          const isWinner = cand.node_id === task.chosenNode;
          const barColor = isWinner ? 'var(--color-accent)' : 'var(--color-info)';
          return (
            <div
              key={cand.node_id}
              className={`${styles.candRow} ${isWinner ? styles.candWinner : ''}`}
            >
              <div className={styles.nodeCell}>
                <span>{isWinner ? '◆' : '○'}</span>
                <span>{cand.node_id}</span>
              </div>
              {renderMetricCell(cand.expected_time, maxTime, 'ms', 1, barColor)}
              {renderMetricCell(cand.risk, maxRisk, '', 3, 'var(--color-warning)')}
              {renderMetricCell(cand.cost, maxCost, '', 3, 'var(--color-info)')}
              {renderMetricCell(cand.objective, maxObj, '', 3, barColor)}
            </div>
          );
        })}
      </div>
    </div>
  );
};

