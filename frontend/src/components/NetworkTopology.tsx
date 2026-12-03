import React from 'react';
import { NODE_IDS } from '../store/eventReducer';
import type {
  FaultType,
  InspectorNodeGroundTruth,
  SchedulerNodeState,
  TaskState,
  ViewRole,
} from '../types/arrro';
import styles from './NetworkTopology.module.css';

interface NetworkTopologyProps {
  policy: string | null;
  lambdaParam: number | null;
  nodes: Record<string, SchedulerNodeState>;
  inspectorTruth: Record<string, InspectorNodeGroundTruth>;
  inspectorFaults: Record<string, FaultType[]>;
  viewRole: ViewRole;
  selectedNodeId: string | null;
  onSelectNode: (nodeId: string) => void;
  activeTask: TaskState | null;
  highlightedNodeId: string | null;
}

const NODE_Y_POSITIONS: Record<string, number> = {
  'node-a': 44,
  'node-b': 112,
  'node-c': 180,
  'node-d': 248,
};

export const NetworkTopology: React.FC<NetworkTopologyProps> = ({
  policy,
  lambdaParam,
  nodes,
  inspectorTruth,
  inspectorFaults,
  viewRole,
  selectedNodeId,
  onSelectNode,
  activeTask,
  highlightedNodeId,
}) => {
  const chosenNode = activeTask?.chosenNode ?? null;
  const isGreedy = policy === 'greedy';

  return (
    <div className={styles.wrap}>
      <svg
        viewBox="0 0 560 292"
        className={styles.svgFrame}
        role="img"
        aria-label="ARRRO scheduler and four edge nodes topology"
      >
        <defs>
          <marker
            id="arrow-accent"
            viewBox="0 0 10 10"
            refX="8"
            refY="5"
            markerWidth="6"
            markerHeight="6"
            orient="auto-start-reverse"
          >
            <path d="M 0 1 L 10 5 L 0 9 z" fill="var(--color-accent)" />
          </marker>
          <marker
            id="arrow-muted"
            viewBox="0 0 10 10"
            refX="8"
            refY="5"
            markerWidth="5"
            markerHeight="5"
            orient="auto-start-reverse"
          >
            <path d="M 0 1 L 10 5 L 0 9 z" fill="var(--color-border)" />
          </marker>
        </defs>

        {/* Subtle technical grid lines */}
        <g stroke="var(--color-border)" strokeOpacity="0.22" strokeWidth="0.5">
          <line x1="140" y1="0" x2="140" y2="292" />
          <line x1="280" y1="0" x2="280" y2="292" />
          <line x1="420" y1="0" x2="420" y2="292" />
        </g>

        {/* Belt input -> Scheduler */}
        <line
          x1="96"
          y1="146"
          x2="178"
          y2="146"
          stroke="var(--color-accent)"
          strokeWidth="1.75"
          markerEnd="url(#arrow-accent)"
        />
        <rect
          x="14"
          y="120"
          width="82"
          height="52"
          rx="3"
          fill="var(--color-panel)"
          stroke="var(--color-border)"
          strokeWidth="1"
        />
        <text
          x="55"
          y="142"
          textAnchor="middle"
          fill="var(--color-text)"
          fontSize="10"
          fontFamily="var(--font-mono)"
          fontWeight="600"
        >
          BELT FEED
        </text>
        <text
          x="55"
          y="158"
          textAnchor="middle"
          fill="var(--color-text-2)"
          fontSize="9"
          fontFamily="var(--font-mono)"
        >
          {activeTask ? activeTask.photoId.slice(-8) : 'IDLE'}
        </text>

        {/* Central Scheduler Box */}
        <rect
          x="182"
          y="96"
          width="136"
          height="100"
          rx="3"
          fill="var(--color-surface)"
          stroke="var(--color-accent)"
          strokeWidth="1.5"
        />
        <text
          x="250"
          y="118"
          textAnchor="middle"
          fill="var(--color-accent)"
          fontSize="10"
          fontFamily="var(--font-mono)"
          fontWeight="600"
        >
          {isGreedy ? 'PLAIN SCHEDULER' : 'ARRRO SCHEDULER'}
        </text>
        <text
          x="250"
          y="136"
          textAnchor="middle"
          fill="var(--color-text)"
          fontSize="11"
          fontFamily="var(--font-mono)"
        >
          policy: {policy ?? '—'}
        </text>
        <text
          x="250"
          y="154"
          textAnchor="middle"
          fill="var(--color-text-2)"
          fontSize="10"
          fontFamily="var(--font-mono)"
        >
          {isGreedy
            ? 'trusts all reports'
            : `cost + ${lambdaParam ?? '—'} × risk`}
        </text>
        <text
          x="250"
          y="176"
          textAnchor="middle"
          fill="var(--color-text-2)"
          fontSize="9"
          fontFamily="var(--font-mono)"
        >
          {chosenNode ? `LAST → ${chosenNode}` : 'AWAITING TASK'}
        </text>

        {/* Edges and Node Boxes */}
        {NODE_IDS.map((nid) => {
          const y = NODE_Y_POSITIONS[nid];
          const node = nodes[nid];
          const truth = viewRole === 'inspector' ? inspectorTruth[nid] : undefined;
          const faults =
            viewRole === 'inspector'
              ? (inspectorFaults[nid] ?? truth?.activeFaults ?? [])
              : [];
          const isChosen = chosenNode === nid;
          const isSelected = selectedNodeId === nid;
          const isHighlighted = highlightedNodeId === nid;
          const hasInspectorFault = faults.length > 0;
          const lowTrust = node?.meanTrust !== null && node.meanTrust < 0.5;
          const staleReport =
            node?.claimed !== null && node.claimed.report_age_s > 5.0;

          const strokeColor = hasInspectorFault
            ? 'var(--color-fault)'
            : isChosen || isSelected
              ? 'var(--color-accent)'
              : lowTrust || staleReport
                ? 'var(--color-warning)'
                : 'var(--color-border)';

          return (
            <g key={nid}>
              {/* Telemetry return path (subtle dashed line) */}
              <path
                d={`M 392 ${y - 8} C 355 ${y - 8}, 355 134, 318 134`}
                fill="none"
                stroke={staleReport ? 'var(--color-warning)' : 'var(--color-info)'}
                strokeOpacity="0.45"
                strokeWidth="1"
                strokeDasharray="3 3"
              />

              {/* Dispatch path Scheduler -> Node */}
              <path
                d={`M 318 146 C 355 146, 355 ${y + 6}, 388 ${y + 6}`}
                fill="none"
                stroke={isChosen ? 'var(--color-accent)' : 'var(--color-border)'}
                strokeWidth={isChosen ? '2.2' : '1'}
                markerEnd={isChosen ? 'url(#arrow-accent)' : 'url(#arrow-muted)'}
              />

              {/* Clickable Edge Node Box */}
              <g
                onClick={() => onSelectNode(nid)}
                style={{ cursor: 'pointer' }}
              >
                <rect
                  x="392"
                  y={y - 24}
                  width="154"
                  height="48"
                  rx="3"
                  fill={
                    isSelected || isHighlighted
                      ? 'var(--color-surface)'
                      : 'var(--color-panel)'
                  }
                  stroke={strokeColor}
                  strokeWidth={isSelected || isChosen || hasInspectorFault ? '1.6' : '1'}
                />
                <text
                  x="402"
                  y={y - 6}
                  fill="var(--color-text)"
                  fontSize="11"
                  fontFamily="var(--font-mono)"
                  fontWeight="600"
                >
                  {nid.toUpperCase()}
                </text>
                <text
                  x="536"
                  y={y - 6}
                  textAnchor="end"
                  fill={
                    lowTrust
                      ? 'var(--color-warning)'
                      : 'var(--color-healthy)'
                  }
                  fontSize="10"
                  fontFamily="var(--font-mono)"
                >
                  T:{node?.meanTrust !== null ? node.meanTrust.toFixed(2) : '—'}
                </text>
                <text
                  x="402"
                  y={y + 12}
                  fill="var(--color-text-2)"
                  fontSize="9.5"
                  fontFamily="var(--font-mono)"
                >
                  {node?.claimed
                    ? `CPU ${node.claimed.cpu_pct.toFixed(0)}% · ${node.claimed.latency_ms.toFixed(1)}ms`
                    : 'NO REPORT'}
                </text>
                {viewRole === 'inspector' && hasInspectorFault ? (
                  <text
                    x="536"
                    y={y + 12}
                    textAnchor="end"
                    fill="var(--color-fault)"
                    fontSize="9.5"
                    fontFamily="var(--font-mono)"
                    fontWeight="600"
                  >
                    {faults.join('+').toUpperCase()}
                  </text>
                ) : (
                  <text
                    x="536"
                    y={y + 12}
                    textAnchor="end"
                    fill="var(--color-text-2)"
                    fontSize="9.5"
                    fontFamily="var(--font-mono)"
                  >
                    {node?.currentTaskId
                      ? 'BUSY'
                      : `n=${node?.tasksCompleted ?? 0}`}
                  </text>
                )}
              </g>
            </g>
          );
        })}
      </svg>

      <div className={styles.footer}>
        <span>Dashed = claimed report · Solid bronze = active placement</span>
        <span>
          {viewRole === 'scheduler'
            ? 'SCHEDULER VIEW (claimed + trust only)'
            : 'INSPECTOR VIEW (faults visible)'}
        </span>
      </div>
    </div>
  );
};

