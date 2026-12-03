import React, { useState } from 'react';
import type {
  DataSourceMode,
  FaultType,
  InspectorNodeGroundTruth,
  SchedulerNodeState,
  ViewRole,
} from '../types/arrro';
import { Button, KeyValue, StatusBadge } from './ui/Primitives';
import styles from './NodeDetailPanel.module.css';

interface NodeDetailPanelProps {
  node: SchedulerNodeState;
  inspectorTruth?: InspectorNodeGroundTruth;
  inspectorFaults?: FaultType[];
  viewRole: ViewRole;
  mode: DataSourceMode;
  pendingFaults: Record<string, boolean>;
  onToggleFault: (
    nodeId: string,
    faultType: FaultType,
    nextEnabled: boolean,
    opts: { stale_age_s: number; overload_delay_ms: number },
  ) => void;
  onSwitchToInspector: () => void;
}

export const NodeDetailPanel: React.FC<NodeDetailPanelProps> = ({
  node,
  inspectorTruth,
  inspectorFaults,
  viewRole,
  mode,
  pendingFaults,
  onToggleFault,
  onSwitchToInspector,
}) => {
  const [staleAgeS, setStaleAgeS] = useState(45);
  const [overloadDelayMs, setOverloadDelayMs] = useState(180);

  const resourceEntries = Object.entries(node.trustByResource);
  const activeFaults =
    viewRole === 'inspector'
      ? (inspectorFaults ?? inspectorTruth?.activeFaults ?? [])
      : [];

  return (
    <div className={styles.wrap}>
      {/* Claimed Telemetry (Scheduler-visible) */}
      <div className={styles.section}>
        <div className={styles.sectionLabel}>
          {node.nodeId.toUpperCase()} · Claimed Report
        </div>
        {node.claimed ? (
          <>
            <KeyValue label="Report Sequence" value={`#${node.claimed.sequence}`} />
            <KeyValue
              label="Claimed CPU / RAM"
              value={`${node.claimed.cpu_pct.toFixed(1)}% / ${node.claimed.ram_pct.toFixed(1)}%`}
            />
            <KeyValue
              label="Claimed Latency / BW"
              value={`${node.claimed.latency_ms.toFixed(1)}ms / ${node.claimed.bandwidth_mbps.toFixed(0)} Mb/s`}
            />
            <KeyValue
              label="Report Age / Queue"
              value={`${node.claimed.report_age_s.toFixed(3)}s / q=${node.claimed.queue_length}`}
            />
            <KeyValue
              label="Current Assigned Task"
              value={node.currentTaskId ?? 'Idle'}
            />
          </>
        ) : (
          <div className={styles.notice}>No resource report received yet.</div>
        )}
      </div>

      {/* Per-Resource Trust & Uncertainty */}
      <div className={styles.section}>
        <div className={styles.sectionLabel}>Reliability By Resource</div>
        {resourceEntries.length > 0 ? (
          <div className={styles.resourceGrid}>
            {resourceEntries.map(([res, score]) => {
              const unc = node.uncertaintyByResource[res];
              return (
                <div key={res} className={styles.resRow}>
                  <span style={{ color: 'var(--color-text-2)' }}>{res}</span>
                  <div className={styles.resBarTrack}>
                    <div
                      className={styles.resBarFill}
                      style={{
                        width: `${Math.max(0, Math.min(100, score * 100))}%`,
                        background:
                          score < 0.45
                            ? 'var(--color-fault)'
                            : score < 0.65
                              ? 'var(--color-warning)'
                              : 'var(--color-healthy)',
                      }}
                    />
                  </div>
                  <span title={unc !== undefined ? `uncertainty ±${unc.toFixed(3)}` : undefined}>
                    {score.toFixed(2)}
                  </span>
                </div>
              );
            })}
          </div>
        ) : (
          <div className={styles.notice}>Trust scores will appear after first report.</div>
        )}
      </div>

      {/* Inspector Ground Truth & Fault Switches (Strictly isolated from Scheduler view) */}
      <div className={styles.section}>
        <div className={styles.sectionLabel}>
          {viewRole === 'inspector'
            ? 'Inspector Ground Truth & Fault Actuator'
            : 'Ground Truth Isolation'}
        </div>

        {viewRole === 'scheduler' ? (
          <div className={styles.notice}>
            <div>
              Scheduler view hides injected faults and real CPU/RAM to match
              what the scheduler actually observes.
            </div>
            <div style={{ marginTop: 8 }}>
              <Button onClick={onSwitchToInspector}>
                Switch to Inspector View
              </Button>
            </div>
          </div>
        ) : (
          <>
            {inspectorTruth ? (
              <>
                <KeyValue
                  label="Real CPU / RAM"
                  value={`${inspectorTruth.realCpuPct.toFixed(1)}% / ${inspectorTruth.realRamPct.toFixed(1)}%`}
                />
                <KeyValue
                  label="Real Latency / BW"
                  value={`${inspectorTruth.realLatencyMs.toFixed(1)}ms / ${inspectorTruth.realBandwidthMbps.toFixed(0)} Mb/s`}
                />
                <KeyValue
                  label="Active Faults"
                  value={
                    activeFaults.length > 0 ? (
                      <StatusBadge tone="fault">
                        {activeFaults.map((f) => f.toUpperCase()).join(', ')}
                      </StatusBadge>
                    ) : (
                      <StatusBadge tone="healthy">NONE</StatusBadge>
                    )
                  }
                />
              </>
            ) : (
              <div className={styles.notice}>
                No ground_truth_observed event recorded yet for {node.nodeId}.
              </div>
            )}

            <div className={styles.faultControls}>
              {(['stale', 'lie', 'overload'] as FaultType[]).map((ft) => {
                const isActive = activeFaults.includes(ft);
                const isPending = Boolean(pendingFaults[`${node.nodeId}:${ft}`]);
                const disabled = mode !== 'live' || isPending;

                return (
                  <div key={ft} className={styles.faultRow}>
                    <div className={styles.faultMeta}>
                      <span className={styles.faultTitle}>
                        {ft.toUpperCase()}
                        {isPending ? ' · PENDING...' : isActive ? ' · ACTIVE' : ''}
                      </span>
                      <span className={styles.faultDesc}>
                        {ft === 'stale'
                          ? 'Backdates report timestamp'
                          : ft === 'lie'
                            ? 'Reports 8% CPU & 4ms latency'
                            : 'Adds real CPU load + delay'}
                      </span>
                    </div>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                      {ft === 'stale' && (
                        <input
                          type="number"
                          min={1}
                          max={300}
                          value={staleAgeS}
                          onChange={(e) => setStaleAgeS(Number(e.target.value) || 45)}
                          className={styles.paramInput}
                          aria-label="Stale age seconds"
                          title="stale_age_s"
                        />
                      )}
                      {ft === 'overload' && (
                        <input
                          type="number"
                          min={0}
                          max={2000}
                          step={20}
                          value={overloadDelayMs}
                          onChange={(e) =>
                            setOverloadDelayMs(Number(e.target.value) || 180)
                          }
                          className={styles.paramInput}
                          aria-label="Overload delay ms"
                          title="overload_delay_ms"
                        />
                      )}
                      <Button
                        variant={isActive ? 'danger' : 'default'}
                        disabled={disabled}
                        onClick={() =>
                          onToggleFault(node.nodeId, ft, !isActive, {
                            stale_age_s: staleAgeS,
                            overload_delay_ms: overloadDelayMs,
                          })
                        }
                        title={
                          mode !== 'live'
                            ? 'Switch to Live Backend mode to inject faults'
                            : undefined
                        }
                      >
                        {isPending ? 'Pending' : isActive ? 'Clear' : 'Inject'}
                      </Button>
                    </div>
                  </div>
                );
              })}
            </div>
          </>
        )}
      </div>
    </div>
  );
};

