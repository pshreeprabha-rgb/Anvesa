import React from 'react';
import type {
  ConnectionHealth,
  ExperimentConfig,
} from '../hooks/useArrroController';
import type { TaskOutcomeCounts } from '../store/eventReducer';
import type {
  DataSourceMode,
  ExperimentStatusResponse,
  PolicyId,
  SavedComparison,
  ViewRole,
} from '../types/arrro';
import { Button, StatusBadge } from './ui/Primitives';
import styles from './TopControlBar.module.css';

interface TopControlBarProps {
  mode: DataSourceMode;
  onChangeMode: (m: DataSourceMode) => void;
  viewRole: ViewRole;
  onChangeViewRole: (r: ViewRole) => void;
  apiBaseUrl: string;
  onChangeApiBaseUrl: (url: string) => void;
  samplePolicy: PolicyId;
  onChangeSamplePolicy: (p: PolicyId) => void;
  samplePlaying: boolean;
  onToggleSamplePlay: () => void;
  onStepSample: () => void;
  onRestartSample: () => void;
  onJumpSampleToEnd: () => void;
  sampleCursor: number;
  sampleEventsCount: number;
  connectionHealth: ConnectionHealth;
  experimentStatus: ExperimentStatusResponse | null;
  taskCounts: TaskOutcomeCounts;
  controlPending: boolean;
  actionError: string | null;
  sampleLoadError: string | null;
  config: ExperimentConfig;
  onChangeConfig: React.Dispatch<React.SetStateAction<ExperimentConfig>>;
  onStart: () => void;
  onPause: () => void;
  onResume: () => void;
  onReset: () => void;
  runtimeLabel: string;
  // Replay controls
  replaySourceLabel: string;
  savedComparisons: SavedComparison[];
  onLoadComparisonIntoReplay: (comparisonId: string, policy: PolicyId) => void;
  onLoadSampleIntoReplay: (policy: PolicyId) => void;
}

export const TopControlBar: React.FC<TopControlBarProps> = ({
  mode,
  onChangeMode,
  viewRole,
  onChangeViewRole,
  apiBaseUrl,
  onChangeApiBaseUrl,
  samplePolicy,
  onChangeSamplePolicy,
  samplePlaying,
  onToggleSamplePlay,
  onStepSample,
  onRestartSample,
  onJumpSampleToEnd,
  sampleCursor,
  sampleEventsCount,
  connectionHealth,
  experimentStatus,
  taskCounts,
  controlPending,
  actionError,
  sampleLoadError,
  config,
  onChangeConfig,
  onStart,
  onPause,
  onResume,
  onReset,
  runtimeLabel,
  replaySourceLabel,
  savedComparisons,
  onLoadComparisonIntoReplay,
  onLoadSampleIntoReplay,
}) => {
  const expState = experimentStatus?.status ?? 'idle';

  return (
    <header className={styles.bar}>
      <div className={styles.mainRow}>
        <div className={styles.brandGroup}>
          <span className={styles.brandMark}>ARRRO</span>
          <span className={styles.subtitle}>
            Risk-Aware Edge Task Offloading Instrument
          </span>
          {mode === 'sample' ? (
            <StatusBadge tone="info">
              SAMPLE RUN (DEVELOPMENT DATA) · results/comparisons/cmp-1796241924494
            </StatusBadge>
          ) : mode === 'replay' ? (
            <StatusBadge tone="accent">{`REPLAY · ${replaySourceLabel}`}</StatusBadge>
          ) : (
            <StatusBadge
              tone={
                connectionHealth === 'connected'
                  ? 'healthy'
                  : connectionHealth === 'connecting'
                    ? 'accent'
                    : 'fault'
              }
            >
              {connectionHealth === 'connected'
                ? 'BACKEND CONNECTED'
                : connectionHealth === 'connecting'
                  ? 'CONNECTING...'
                  : 'BACKEND OFFLINE'}
            </StatusBadge>
          )}
          <span className="mono" style={{ fontSize: 11, color: 'var(--color-text-2)' }}>
            {runtimeLabel}
          </span>
        </div>

        <div className={styles.switchGroup}>
          <Button
            variant={mode === 'sample' ? 'active' : 'default'}
            onClick={() => onChangeMode('sample')}
          >
            Sample Run
          </Button>
          <Button
            variant={mode === 'live' ? 'active' : 'default'}
            onClick={() => onChangeMode('live')}
          >
            Live Backend
          </Button>
          <Button
            variant={mode === 'replay' ? 'active' : 'default'}
            onClick={() => onChangeMode('replay')}
          >
            Replay
          </Button>

          <span className={styles.divider} />

          <Button
            variant={viewRole === 'scheduler' ? 'active' : 'default'}
            onClick={() => onChangeViewRole('scheduler')}
            title="Shows only claimed reports and trust (what the scheduler actually sees)"
          >
            Scheduler View
          </Button>
          <Button
            variant={viewRole === 'inspector' ? 'active' : 'default'}
            onClick={() => onChangeViewRole('inspector')}
            title="Reveals ground-truth CPU/RAM, active faults, and fault injection controls"
          >
            Inspector View
          </Button>
        </div>
      </div>

      {mode === 'sample' ? (
        <div className={styles.controlsRow}>
          <div className={styles.fieldGroup}>
            <label className={styles.field}>
              <span>Recorded Policy</span>
              <select
                className={styles.select}
                value={samplePolicy}
                onChange={(e) => onChangeSamplePolicy(e.target.value as PolicyId)}
              >
                <option value="arrro">ARRRO (full method)</option>
                <option value="greedy">Plain Scheduler (greedy)</option>
              </select>
            </label>
            <span className="mono" style={{ fontSize: 11, color: 'var(--color-text-2)' }}>
              Events {sampleCursor}/{sampleEventsCount}
            </span>
          </div>

          <div className={styles.fieldGroup}>
            <Button variant="primary" onClick={onToggleSamplePlay}>
              {samplePlaying ? 'Pause' : 'Play'}
            </Button>
            <Button onClick={onStepSample} disabled={sampleCursor >= sampleEventsCount}>
              Step
            </Button>
            <Button onClick={onRestartSample}>Restart</Button>
            <Button onClick={onJumpSampleToEnd} disabled={sampleCursor >= sampleEventsCount}>
              Load All
            </Button>
          </div>
        </div>
      ) : mode === 'replay' ? (
        <div className={styles.controlsRow}>
          <div className={styles.fieldGroup}>
            <span className="mono" style={{ fontSize: 11, color: 'var(--color-text-2)' }}>
              Load Run Into Replay:
            </span>
            <Button onClick={() => onLoadSampleIntoReplay('arrro')}>
              Sample ARRRO (Dev Data)
            </Button>
            <Button onClick={() => onLoadSampleIntoReplay('greedy')}>
              Sample Greedy (Dev Data)
            </Button>
            {savedComparisons.map((cmp) => (
              <React.Fragment key={cmp.comparison_id}>
                <Button
                  onClick={() => onLoadComparisonIntoReplay(cmp.comparison_id, 'arrro')}
                >
                  {`${cmp.comparison_id} · arrro`}
                </Button>
                <Button
                  onClick={() => onLoadComparisonIntoReplay(cmp.comparison_id, 'greedy')}
                >
                  {`${cmp.comparison_id} · greedy`}
                </Button>
              </React.Fragment>
            ))}
          </div>
          <span className="mono" style={{ fontSize: 11, color: 'var(--color-text-2)' }}>
            Use timeline scrubber below to seek &amp; rebuild all views
          </span>
        </div>
      ) : (
        <div className={styles.controlsRow}>
          <div className={styles.fieldGroup}>
            <label className={styles.field}>
              <span>Orchestrator</span>
              <input
                type="text"
                className={`${styles.input} ${styles.inputUrl}`}
                value={apiBaseUrl}
                onChange={(e) => onChangeApiBaseUrl(e.target.value)}
              />
            </label>

            <label className={styles.field}>
              <span>Policy</span>
              <select
                className={styles.select}
                value={config.policy}
                onChange={(e) =>
                  onChangeConfig((c) => ({
                    ...c,
                    policy: e.target.value as PolicyId,
                  }))
                }
                disabled={expState === 'running' || expState === 'paused'}
              >
                <option value="arrro">arrro</option>
                <option value="greedy">greedy (plain)</option>
              </select>
            </label>

            <label className={styles.field}>
              <span>Count</span>
              <input
                type="number"
                min={1}
                max={1000}
                className={`${styles.input} ${styles.inputNum}`}
                value={config.count}
                onChange={(e) =>
                  onChangeConfig((c) => ({
                    ...c,
                    count: Math.max(1, Math.min(1000, Number(e.target.value) || 20)),
                  }))
                }
              />
            </label>

            <label className={styles.field}>
              <span>Interval(s)</span>
              <input
                type="number"
                min={0}
                max={60}
                step={0.1}
                className={`${styles.input} ${styles.inputNum}`}
                value={config.interval_s}
                onChange={(e) =>
                  onChangeConfig((c) => ({
                    ...c,
                    interval_s: Math.max(0, Number(e.target.value) || 0),
                  }))
                }
              />
            </label>

            <label className={styles.field}>
              <span>λ</span>
              <input
                type="number"
                min={0}
                max={20}
                step={0.5}
                className={`${styles.input} ${styles.inputNum}`}
                value={config.lambda_param}
                onChange={(e) =>
                  onChangeConfig((c) => ({
                    ...c,
                    lambda_param: Math.max(0, Number(e.target.value) || 0),
                  }))
                }
              />
            </label>

            <label className={styles.field}>
              <span>Nodes</span>
              <select
                className={styles.select}
                value={config.nodePreset}
                onChange={(e) =>
                  onChangeConfig((c) => ({
                    ...c,
                    nodePreset: e.target.value as 'docker' | 'local',
                  }))
                }
              >
                <option value="docker">docker (node-a..d)</option>
                <option value="local">local (localhost:8001..4)</option>
              </select>
            </label>

            <label className={styles.field}>
              <input
                type="checkbox"
                checked={config.useDemoFaultSchedule}
                onChange={(e) =>
                  onChangeConfig((c) => ({
                    ...c,
                    useDemoFaultSchedule: e.target.checked,
                  }))
                }
              />
              <span>Fault schedule (node-c seq 4..15)</span>
            </label>
          </div>

          <div className={styles.fieldGroup}>
            {experimentStatus && (
              <StatusBadge
                tone={
                  expState === 'running'
                    ? 'accent'
                    : expState === 'completed'
                      ? 'healthy'
                      : expState === 'error'
                        ? 'fault'
                        : 'neutral'
                }
              >
                {`${expState.toUpperCase()} · ${taskCounts.completed}/${experimentStatus.total_tasks} (MET ${taskCounts.met} · MISS ${taskCounts.missed})`}
              </StatusBadge>
            )}

            <Button
              variant="primary"
              disabled={
                controlPending || expState === 'running' || expState === 'paused'
              }
              onClick={onStart}
            >
              Start
            </Button>
            {expState === 'paused' ? (
              <Button disabled={controlPending} onClick={onResume}>
                Resume
              </Button>
            ) : (
              <Button
                disabled={controlPending || expState !== 'running'}
                onClick={onPause}
              >
                Pause
              </Button>
            )}
            <Button variant="danger" disabled={controlPending} onClick={onReset}>
              Reset
            </Button>
          </div>
        </div>
      )}

      {(actionError || sampleLoadError || experimentStatus?.last_error) && (
        <div className={styles.errorBanner} role="alert">
          ✕ ERROR: {actionError ?? sampleLoadError ?? experimentStatus?.last_error}
        </div>
      )}
    </header>
  );
};
