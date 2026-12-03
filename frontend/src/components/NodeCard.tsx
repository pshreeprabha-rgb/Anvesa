import React from 'react';
import type {
  InspectorNodeGroundTruth,
  SchedulerNodeState,
  ViewRole,
} from '../types/arrro';
import { StatusBadge, type Tone } from './ui/Primitives';
import styles from './NodeCard.module.css';

interface TrustRingProps {
  trust: number | null;
  uncertainty: number | null;
}

export const TrustRing: React.FC<TrustRingProps> = ({ trust, uncertainty }) => {
  const size = 44;
  const r = 17;
  const c = 2 * Math.PI * r;
  const pct = trust !== null ? Math.max(0, Math.min(1, trust)) : 0;
  const dash = pct * c;
  const stroke =
    trust === null
      ? 'var(--color-border)'
      : trust < 0.45
        ? 'var(--color-fault)'
        : trust < 0.65
          ? 'var(--color-warning)'
          : 'var(--color-healthy)';

  return (
    <svg
      width={size}
      height={size}
      viewBox={`0 0 ${size} ${size}`}
      aria-label={`Trust ${trust !== null ? trust.toFixed(2) : 'unavailable'}`}
    >
      <circle
        cx={size / 2}
        cy={size / 2}
        r={r}
        fill="none"
        stroke="var(--color-background)"
        strokeWidth="4"
      />
      <circle
        cx={size / 2}
        cy={size / 2}
        r={r}
        fill="none"
        stroke={stroke}
        strokeWidth="4"
        strokeDasharray={`${dash} ${c}`}
        strokeLinecap="butt"
        transform={`rotate(-90 ${size / 2} ${size / 2})`}
      />
      <text
        x={size / 2}
        y={size / 2 + 1}
        textAnchor="middle"
        dominantBaseline="middle"
        fill="var(--color-text)"
        fontSize="10"
        fontFamily="var(--font-mono)"
        fontWeight="600"
      >
        {trust !== null ? trust.toFixed(2) : '—'}
      </text>
      {uncertainty !== null && (
        <title>{`Mean trust ${trust?.toFixed(3) ?? '—'} · uncertainty ±${uncertainty.toFixed(3)}`}</title>
      )}
    </svg>
  );
};

interface ResourceGaugeProps {
  label: string;
  claimedPct: number | null;
  actualPct: number | null;
  showActual: boolean;
}

const ResourceGauge: React.FC<ResourceGaugeProps> = ({
  label,
  claimedPct,
  actualPct,
  showActual,
}) => {
  const claimedW = claimedPct !== null ? Math.max(0, Math.min(100, claimedPct)) : 0;
  const actualLeft = actualPct !== null ? Math.max(0, Math.min(100, actualPct)) : null;
  const discrepancy =
    showActual && claimedPct !== null && actualPct !== null
      ? Math.abs(actualPct - claimedPct)
      : 0;
  const largeGap = discrepancy >= 20;

  return (
    <div className={styles.gaugeRow}>
      <div className={styles.gaugeHeader}>
        <span style={{ color: 'var(--color-text-2)' }}>{label}</span>
        <span>
          {claimedPct !== null ? `${claimedPct.toFixed(1)}%` : '—'}
          {showActual && actualPct !== null && (
            <span
              style={{
                color: largeGap ? 'var(--color-fault)' : 'var(--color-warning)',
                marginLeft: 6,
              }}
            >
              / real {actualPct.toFixed(1)}%
            </span>
          )}
        </span>
      </div>
      <div className={styles.gaugeTrack}>
        <div className={styles.gaugeClaimed} style={{ width: `${claimedW}%` }} />
        {showActual && actualLeft !== null && (
          <div
            className={`${styles.gaugeActualMarker} ${
              largeGap ? styles.gaugeActualMarkerFault : ''
            }`}
            style={{ left: `${actualLeft}%` }}
            title={`Actual ${label}: ${actualPct?.toFixed(1)}%`}
          />
        )}
      </div>
    </div>
  );
};

interface NodeCardProps {
  node: SchedulerNodeState;
  inspectorTruth?: InspectorNodeGroundTruth;
  inspectorFaults?: import('../types/arrro').FaultType[];
  viewRole: ViewRole;
  selected: boolean;
  onSelect: () => void;
}

export const NodeCard: React.FC<NodeCardProps> = ({
  node,
  inspectorTruth,
  inspectorFaults,
  viewRole,
  selected,
  onSelect,
}) => {
  const showActual = viewRole === 'inspector' && Boolean(inspectorTruth);
  const activeFaults =
    viewRole === 'inspector'
      ? (inspectorFaults ?? inspectorTruth?.activeFaults ?? [])
      : [];
  const hasFault = activeFaults.length > 0;

  const isStale = node.claimed !== null && node.claimed.report_age_s > 5.0;
  const lowTrust = node.meanTrust !== null && node.meanTrust < 0.5;

  let healthTone: Tone = 'neutral';
  let healthLabel = 'NO DATA';
  if (hasFault) {
    healthTone = 'fault';
    healthLabel = `FAULT: ${activeFaults.join('+').toUpperCase()}`;
  } else if (node.claimed) {
    if (lowTrust) {
      healthTone = 'warning';
      healthLabel = 'LOW TRUST';
    } else if (isStale) {
      healthTone = 'warning';
      healthLabel = 'STALE RPT';
    } else {
      healthTone = 'healthy';
      healthLabel = 'NOMINAL';
    }
  }

  return (
    <button
      type="button"
      onClick={onSelect}
      className={`${styles.card} ${selected ? styles.cardSelected : ''} ${
        hasFault ? styles.cardFault : ''
      }`}
    >
      <div className={styles.top}>
        <div className={styles.idBlock}>
          <span className={styles.nodeName}>{node.nodeId.toUpperCase()}</span>
          <span className={styles.subMeta}>
            {node.currentTaskId
              ? `RUN ${node.currentTaskId.slice(-8)}`
              : `DONE ${node.tasksCompleted} · MET ${node.tasksDeadlineMet}`}
          </span>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <StatusBadge tone={healthTone}>{healthLabel}</StatusBadge>
          <TrustRing trust={node.meanTrust} uncertainty={node.meanUncertainty} />
        </div>
      </div>

      <div className={styles.gaugeGroup}>
        <ResourceGauge
          label="CPU"
          claimedPct={node.claimed?.cpu_pct ?? null}
          actualPct={showActual ? inspectorTruth!.realCpuPct : null}
          showActual={showActual}
        />
        <ResourceGauge
          label="RAM"
          claimedPct={node.claimed?.ram_pct ?? null}
          actualPct={showActual ? inspectorTruth!.realRamPct : null}
          showActual={showActual}
        />
      </div>

      <div className={styles.statsGrid}>
        <div className={styles.statCell}>
          <span className={styles.statLabel}>Latency</span>
          <span className={styles.statVal}>
            {node.claimed ? `${node.claimed.latency_ms.toFixed(1)}ms` : '—'}
          </span>
        </div>
        <div className={styles.statCell}>
          <span className={styles.statLabel}>Age / Q</span>
          <span className={styles.statVal}>
            {node.claimed
              ? `${node.claimed.report_age_s.toFixed(2)}s / q${node.claimed.queue_length}`
              : '—'}
          </span>
        </div>
        <div className={styles.statCell}>
          <span className={styles.statLabel}>Uncert.</span>
          <span className={styles.statVal}>
            {node.meanUncertainty !== null ? `±${node.meanUncertainty.toFixed(2)}` : '—'}
          </span>
        </div>
      </div>

      {showActual && inspectorTruth && (
        <div className={styles.faultStrip}>
          <StatusBadge tone={hasFault ? 'fault' : 'info'}>
            {`REAL LAT ${inspectorTruth.realLatencyMs.toFixed(1)}ms`}
          </StatusBadge>
          <StatusBadge tone="info">
            {`REAL BW ${inspectorTruth.realBandwidthMbps.toFixed(0)}Mb/s`}
          </StatusBadge>
        </div>
      )}
    </button>
  );
};

