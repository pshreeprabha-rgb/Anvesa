import React, { useMemo } from 'react';
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { NODE_IDS } from '../store/eventReducer';
import type {
  InspectorNodeGroundTruth,
  SchedulerNodeState,
  TaskState,
  ViewRole,
} from '../types/arrro';
import { EmptyState, StatusBadge } from './ui/Primitives';
import styles from './LearningPanel.module.css';

interface LearningPanelProps {
  nodes: Record<string, SchedulerNodeState>;
  inspectorTruth: Record<string, InspectorNodeGroundTruth>;
  tasks: Record<string, TaskState>;
  taskOrder: string[];
  startedAtMs: number | null;
  viewRole: ViewRole;
}

const NODE_COLORS: Record<string, string> = {
  'node-a': '#8298A5',
  'node-b': '#84977B',
  'node-c': '#C87960',
  'node-d': '#B58A58',
};

function nodeSentence(node: SchedulerNodeState): string {
  const trustStr =
    node.meanTrust !== null ? node.meanTrust.toFixed(2) : 'not yet measured';
  const errPart =
    node.lastErrorMs !== null
      ? `last estimation error ${node.lastErrorMs >= 0 ? '+' : ''}${node.lastErrorMs.toFixed(1)}ms`
      : 'no feedback yet';
  return `${node.nodeId}: trust ${trustStr}, ${errPart}, used ${node.tasksAssigned}x (${node.tasksDeadlineMet}/${node.tasksCompleted} met).`;
}

export const LearningPanel: React.FC<LearningPanelProps> = ({
  nodes,
  inspectorTruth,
  tasks,
  taskOrder,
  startedAtMs,
  viewRole,
}) => {
  const trustSeries = useMemo(() => {
    const t0 = startedAtMs ?? 0;
    const rowsByBucket = new Map<number, Record<string, number>>();
    for (const nid of NODE_IDS) {
      for (const pt of nodes[nid]?.trustHistory ?? []) {
        const relSec = Math.round(((pt.ts_ms - t0) / 1000) * 10) / 10;
        const row = rowsByBucket.get(relSec) ?? { tSec: relSec };
        row[nid] = Number(pt.meanTrust.toFixed(3));
        rowsByBucket.set(relSec, row);
      }
    }
    return [...rowsByBucket.values()].sort((a, b) => a.tSec - b.tSec);
  }, [nodes, startedAtMs]);

  const feedbackSeries = useMemo(() => {
    const rows: Array<{
      seq: string;
      nodeId: string;
      errorMs: number;
      actualMs: number;
      predictedMs: number;
    }> = [];
    for (const tid of taskOrder) {
      const t = tasks[tid];
      if (!t || t.errorMs === null || t.actualTimeMs === null || t.predictedTimeMs === null) {
        continue;
      }
      rows.push({
        seq: tid.replace(/^belt-/, '#').slice(0, 5),
        nodeId: t.chosenNode ?? '?',
        errorMs: Number(t.errorMs.toFixed(1)),
        actualMs: Number(t.actualTimeMs.toFixed(1)),
        predictedMs: Number(t.predictedTimeMs.toFixed(1)),
      });
    }
    return rows;
  }, [tasks, taskOrder]);

  if (trustSeries.length === 0 && feedbackSeries.length === 0) {
    return (
      <EmptyState message="Learning trends not available yet. Waiting for reliability_updated and feedback_applied events." />
    );
  }

  return (
    <div className={styles.wrap}>
      <div className={styles.chartsGrid}>
        <div className={styles.chartCard}>
          <div className={styles.chartHeader}>
            <span>TRUST OVER TIME (PER NODE)</span>
            <StatusBadge tone="info">{`${trustSeries.length} SAMPLES`}</StatusBadge>
          </div>
          <div className={styles.chartBox}>
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={trustSeries} margin={{ top: 6, right: 12, left: -16, bottom: 2 }}>
                <CartesianGrid stroke="#45443D" strokeDasharray="2 3" strokeOpacity={0.5} />
                <XAxis
                  dataKey="tSec"
                  tick={{ fill: '#A49F91', fontSize: 10, fontFamily: 'IBM Plex Mono' }}
                  tickFormatter={(v) => `${v}s`}
                />
                <YAxis
                  domain={[0, 1]}
                  tick={{ fill: '#A49F91', fontSize: 10, fontFamily: 'IBM Plex Mono' }}
                />
                <Tooltip
                  contentStyle={{
                    backgroundColor: '#252622',
                    border: '1px solid #45443D',
                    fontSize: 11,
                    fontFamily: 'IBM Plex Mono',
                    color: '#EAE3D5',
                  }}
                />
                <Legend
                  wrapperStyle={{ fontSize: 10, fontFamily: 'IBM Plex Mono' }}
                />
                {NODE_IDS.map((nid) => (
                  <Line
                    key={nid}
                    type="monotone"
                    dataKey={nid}
                    stroke={NODE_COLORS[nid]}
                    strokeWidth={1.8}
                    dot={false}
                    connectNulls
                    isAnimationActive={false}
                  />
                ))}
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className={styles.chartCard}>
          <div className={styles.chartHeader}>
            <span>LATENCY ESTIMATION ERROR (ACTUAL − PREDICTED)</span>
            <StatusBadge tone="accent">{`${feedbackSeries.length} TASKS`}</StatusBadge>
          </div>
          <div className={styles.chartBox}>
            {feedbackSeries.length > 0 ? (
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={feedbackSeries} margin={{ top: 6, right: 12, left: -10, bottom: 2 }}>
                  <CartesianGrid stroke="#45443D" strokeDasharray="2 3" strokeOpacity={0.5} />
                  <XAxis
                    dataKey="seq"
                    tick={{ fill: '#A49F91', fontSize: 10, fontFamily: 'IBM Plex Mono' }}
                  />
                  <YAxis
                    tick={{ fill: '#A49F91', fontSize: 10, fontFamily: 'IBM Plex Mono' }}
                    tickFormatter={(v) => `${v}ms`}
                  />
                  <ReferenceLine y={0} stroke="#A49F91" strokeDasharray="3 3" />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: '#252622',
                      border: '1px solid #45443D',
                      fontSize: 11,
                      fontFamily: 'IBM Plex Mono',
                      color: '#EAE3D5',
                    }}
                  />
                  <Line
                    type="monotone"
                    dataKey="errorMs"
                    name="error_ms"
                    stroke="#B58A58"
                    strokeWidth={1.8}
                    dot={{ r: 2.5, fill: '#B58A58' }}
                    isAnimationActive={false}
                  />
                </LineChart>
              </ResponsiveContainer>
            ) : (
              <EmptyState message="Awaiting first feedback_applied event." />
            )}
          </div>
        </div>
      </div>

      {/* Per-node recorded summary + Inspector-only claimed vs actual discrepancy */}
      <div className={styles.nodeSummaryGrid}>
        {NODE_IDS.map((nid) => {
          const node = nodes[nid];
          const truth = viewRole === 'inspector' ? inspectorTruth[nid] : undefined;
          const cpuGap =
            truth && node?.claimed
              ? truth.realCpuPct - node.claimed.cpu_pct
              : null;
          const latGap =
            truth && node?.claimed
              ? truth.realLatencyMs - node.claimed.latency_ms
              : null;

          return (
            <div key={nid} className={styles.nodeLine}>
              <div className={styles.nodeLineHead}>
                <span>{nid.toUpperCase()}</span>
                <span>
                  {node.meanTrust !== null ? `trust ${node.meanTrust.toFixed(2)}` : '—'}
                </span>
              </div>
              <div>{nodeSentence(node)}</div>
              {viewRole === 'inspector' && truth && node.claimed && (
                <div className={styles.inspectorCompare}>
                  {`INSPECTOR GAP · CPU real ${truth.realCpuPct.toFixed(1)}% vs claimed ${node.claimed.cpu_pct.toFixed(1)}% (${cpuGap !== null && cpuGap >= 0 ? '+' : ''}${cpuGap?.toFixed(1)}%) · Lat gap ${latGap !== null && latGap >= 0 ? '+' : ''}${latGap?.toFixed(1)}ms`}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
};

