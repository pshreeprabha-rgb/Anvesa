import React, { useMemo } from 'react';
import {
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import {
  computeTaskOutcomeCounts,
  NODE_IDS,
  reduceEvents,
} from '../store/eventReducer';
import type {
  ArrroEvent,
  ComparisonPolicySummary,
  SavedComparison,
  StatsVerdictResponse,
} from '../types/arrro';
import { Button, EmptyState, KeyValue, StatusBadge } from './ui/Primitives';
import styles from './ComparisonAndResultsPanel.module.css';

interface ComparisonAndResultsPanelProps {
  comparison: SavedComparison | null;
  greedyEvents: ArrroEvent[];
  arrroEvents: ArrroEvent[];
  verdict: StatsVerdictResponse | null;
  isSampleData: boolean;
  canRunComparison: boolean;
  runningComparison: boolean;
  onRunComparison?: () => void;
  compact?: boolean;
  onOpenFullView?: () => void;
}

const NODE_COLORS: Record<string, string> = {
  'node-a': '#8298A5',
  'node-b': '#84977B',
  'node-c': '#C87960',
  'node-d': '#B58A58',
};

function computeLatencyStats(events: ArrroEvent[]): {
  medianMs: number | null;
  slowestMs: number | null;
  latencies: number[];
  durationMs: number | null;
  gitSha: string | null;
} {
  const latencyByTask = new Map<string, number>();
  const taskOrder: string[] = [];
  let gitSha: string | null = null;
  let minTs: number | null = null;
  let maxTs: number | null = null;

  for (const ev of events) {
    if (minTs === null || ev.ts_ms < minTs) minTs = ev.ts_ms;
    if (maxTs === null || ev.ts_ms > maxTs) maxTs = ev.ts_ms;
    if (ev.event === 'run_meta' && ev.git_sha) {
      gitSha = ev.git_sha;
    } else if (ev.event === 'execution_finished') {
      const execMs = ev.finish_ms - ev.start_ms;
      if (Number.isFinite(execMs) && execMs >= 0) {
        if (!latencyByTask.has(ev.photo_id)) {
          taskOrder.push(ev.photo_id);
        }
        latencyByTask.set(ev.photo_id, execMs);
      }
    } else if (
      ev.event === 'feedback_applied' &&
      typeof ev.actual_time_ms === 'number' &&
      Number.isFinite(ev.actual_time_ms)
    ) {
      if (!latencyByTask.has(ev.photo_id)) {
        taskOrder.push(ev.photo_id);
      }
      latencyByTask.set(ev.photo_id, ev.actual_time_ms);
    }
  }

  const latencies = taskOrder
    .map((id) => latencyByTask.get(id))
    .filter((v): v is number => v !== undefined);

  if (latencies.length === 0) {
    return {
      medianMs: null,
      slowestMs: null,
      latencies: [],
      durationMs: minTs !== null && maxTs !== null ? maxTs - minTs : null,
      gitSha,
    };
  }

  const sorted = [...latencies].sort((a, b) => a - b);
  const mid = Math.floor(sorted.length / 2);
  const medianMs =
    sorted.length % 2 === 0
      ? (sorted[mid - 1] + sorted[mid]) / 2
      : sorted[mid];
  const slowestMs = sorted[sorted.length - 1];

  return {
    medianMs,
    slowestMs,
    latencies,
    durationMs: minTs !== null && maxTs !== null ? maxTs - minTs : null,
    gitSha,
  };
}

export const ComparisonAndResultsPanel: React.FC<
  ComparisonAndResultsPanelProps
> = ({
  comparison,
  greedyEvents,
  arrroEvents,
  verdict,
  isSampleData,
  canRunComparison,
  runningComparison,
  onRunComparison,
  compact = false,
  onOpenFullView,
}) => {
  const greedyStats = useMemo(() => computeLatencyStats(greedyEvents), [greedyEvents]);
  const arrroStats = useMemo(() => computeLatencyStats(arrroEvents), [arrroEvents]);

  const greedyDerived = useMemo(
    () => (greedyEvents.length > 0 ? computeTaskOutcomeCounts(reduceEvents(greedyEvents)) : null),
    [greedyEvents],
  );
  const arrroDerived = useMemo(
    () => (arrroEvents.length > 0 ? computeTaskOutcomeCounts(reduceEvents(arrroEvents)) : null),
    [arrroEvents],
  );

  const timeSeriesData = useMemo(() => {
    const len = Math.max(greedyStats.latencies.length, arrroStats.latencies.length);
    const rows: Array<{ task: number; greedy?: number; arrro?: number }> = [];
    for (let i = 0; i < len; i++) {
      rows.push({
        task: i + 1,
        greedy:
          greedyStats.latencies[i] !== undefined
            ? Number(greedyStats.latencies[i].toFixed(1))
            : undefined,
        arrro:
          arrroStats.latencies[i] !== undefined
            ? Number(arrroStats.latencies[i].toFixed(1))
            : undefined,
      });
    }
    return rows;
  }, [greedyStats.latencies, arrroStats.latencies]);

  if (!comparison) {
    return (
      <div className={styles.wrap}>
        <EmptyState message="Comparison data not available. Run a comparison." />
        {canRunComparison && onRunComparison && (
          <div>
            <Button
              variant="primary"
              disabled={runningComparison}
              onClick={onRunComparison}
            >
              {runningComparison ? 'Running Sequential Comparison...' : 'Run Plain vs ARRRO Comparison'}
            </Button>
          </div>
        )}
      </div>
    );
  }

  const greedy: ComparisonPolicySummary | undefined = comparison.policies.greedy;
  const arrro: ComparisonPolicySummary | undefined = comparison.policies.arrro;

  const renderZone = (
    title: string,
    summary: ComparisonPolicySummary | undefined,
    latStats: ReturnType<typeof computeLatencyStats>,
    derivedCounts: ReturnType<typeof computeTaskOutcomeCounts> | null,
    isArrro: boolean,
  ) => {
    if (!summary && !derivedCounts) {
      return (
        <div className={styles.zoneCard}>
          <div className={styles.zoneTitle}>{title}</div>
          <EmptyState message="Policy run not available in this comparison." />
        </div>
      );
    }

    const totalTasks = derivedCounts ? derivedCounts.total : (summary?.total_tasks ?? 0);
    const completedTasks = derivedCounts
      ? derivedCounts.completed
      : ((summary?.passed_tasks ?? 0) + (summary?.failed_tasks ?? 0));
    const metTasks = derivedCounts ? derivedCounts.met : (summary?.passed_tasks ?? 0);
    const missedTasks = derivedCounts ? derivedCounts.missed : (summary?.failed_tasks ?? 0);
    const metRatePct =
      completedTasks > 0
        ? (metTasks / completedTasks) * 100
        : (summary?.completion_rate_pct ?? 0);

    return (
      <div className={`${styles.zoneCard} ${isArrro ? styles.zoneArrro : ''}`}>
        <div className={styles.zoneHead}>
          <span className={styles.zoneTitle}>{title}</span>
          <StatusBadge tone={isArrro ? 'accent' : 'neutral'}>
            {isArrro ? 'RISK-AWARE' : 'PLAIN'}
          </StatusBadge>
        </div>

        <div>
          <span className={styles.bigScore}>
            {`${metRatePct.toFixed(1)}%`}
          </span>
          <span className={styles.bigScoreLabel}>deadline-met rate</span>
        </div>

        <div className={styles.metricsGrid}>
          <KeyValue label="Tasks (Done)" value={`${totalTasks} (${completedTasks})`} />
          <KeyValue
            label="Met / Missed"
            value={`${metTasks} / ${missedTasks}`}
          />
          <KeyValue
            label="Median Latency"
            value={
              latStats.medianMs !== null
                ? `${latStats.medianMs.toFixed(1)}ms`
                : '—'
            }
          />
          <KeyValue
            label="Slowest Latency"
            value={
              latStats.slowestMs !== null
                ? `${latStats.slowestMs.toFixed(1)}ms`
                : '—'
            }
          />
        </div>

        <div className={styles.distRow}>
          {NODE_IDS.map((nid) => (
            <span key={nid} className={styles.distPill}>
              {`${nid}: ${summary?.node_selections?.[nid] ?? 0}`}
            </span>
          ))}
        </div>
      </div>
    );
  };

  const arrroDonutData = NODE_IDS.map((nid) => ({
    name: nid,
    value: arrro?.node_selections?.[nid] ?? 0,
  })).filter((d) => d.value > 0);

  // Verdict rule: show "Needs more seeds" unless /stats/verdict says available=true and within_noise !== null
  const verdictReady =
    Boolean(verdict?.available) &&
    verdict?.within_noise !== null &&
    verdict?.within_noise !== undefined;

  return (
    <div className={styles.wrap}>
      <div className={styles.topNotice}>
        <span>
          {`SAVED COMPARISON (${comparison.comparison_id}) · Same workload (seed ${comparison.seed}), run one after the other`}
          {isSampleData ? ' · SAMPLE RUN (DEVELOPMENT DATA)' : ''}
        </span>
        <div style={{ display: 'flex', gap: 8 }}>
          {compact && onOpenFullView && (
            <Button onClick={onOpenFullView}>Full Results &amp; Verdict</Button>
          )}
          {canRunComparison && onRunComparison && (
            <Button
              variant="primary"
              disabled={runningComparison}
              onClick={onRunComparison}
            >
              {runningComparison ? 'Running Comparison...' : 'Run New Comparison'}
            </Button>
          )}
        </div>
      </div>

      <div className={styles.zones}>
        {renderZone('Plain Scheduler (greedy)', greedy, greedyStats, greedyDerived, false)}
        {renderZone('ARRRO Scheduler (arrro)', arrro, arrroStats, arrroDerived, true)}
      </div>

      {!compact && (
        <>
          <div className={styles.chartsRow}>
            <div className={styles.chartCard}>
              <div className={styles.chartTitle}>
                PER-TASK ACTUAL LATENCY (GREEDY VS ARRRO)
              </div>
              <div className={styles.chartBox}>
                {timeSeriesData.length > 0 ? (
                  <ResponsiveContainer width="100%" height="100%">
                    <LineChart
                      data={timeSeriesData}
                      margin={{ top: 6, right: 12, left: -10, bottom: 2 }}
                    >
                      <CartesianGrid
                        stroke="#45443D"
                        strokeDasharray="2 3"
                        strokeOpacity={0.5}
                      />
                      <XAxis
                        dataKey="task"
                        tick={{
                          fill: '#A49F91',
                          fontSize: 10,
                          fontFamily: 'IBM Plex Mono',
                        }}
                      />
                      <YAxis
                        tick={{
                          fill: '#A49F91',
                          fontSize: 10,
                          fontFamily: 'IBM Plex Mono',
                        }}
                        tickFormatter={(v) => `${v}ms`}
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
                        wrapperStyle={{
                          fontSize: 10,
                          fontFamily: 'IBM Plex Mono',
                        }}
                      />
                      <Line
                        type="monotone"
                        dataKey="greedy"
                        name="Plain (greedy)"
                        stroke="#C87960"
                        strokeWidth={1.8}
                        dot={false}
                        connectNulls
                        isAnimationActive={false}
                      />
                      <Line
                        type="monotone"
                        dataKey="arrro"
                        name="ARRRO"
                        stroke="#B58A58"
                        strokeWidth={2}
                        dot={false}
                        connectNulls
                        isAnimationActive={false}
                      />
                    </LineChart>
                  </ResponsiveContainer>
                ) : (
                  <EmptyState message="Comparison event logs not loaded." />
                )}
              </div>
            </div>

            <div className={styles.chartCard}>
              <div className={styles.chartTitle}>
                ARRRO IMAGES PER NODE (A–D)
              </div>
              <div className={styles.chartBox}>
                {arrroDonutData.length > 0 ? (
                  <ResponsiveContainer width="100%" height="100%">
                    <PieChart>
                      <Pie
                        data={arrroDonutData}
                        dataKey="value"
                        nameKey="name"
                        innerRadius={45}
                        outerRadius={72}
                        paddingAngle={2}
                        isAnimationActive={false}
                      >
                        {arrroDonutData.map((entry) => (
                          <Cell
                            key={entry.name}
                            fill={NODE_COLORS[entry.name] ?? '#8298A5'}
                          />
                        ))}
                      </Pie>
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
                        wrapperStyle={{
                          fontSize: 10,
                          fontFamily: 'IBM Plex Mono',
                        }}
                      />
                    </PieChart>
                  </ResponsiveContainer>
                ) : (
                  <EmptyState message="No node placement counts available." />
                )}
              </div>
            </div>
          </div>

          <div className={styles.bottomRow}>
            <div className={styles.verdictBox}>
              <div className={styles.boxHeading}>Statistical Verdict</div>
              {verdictReady && verdict ? (
                <>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                    <StatusBadge
                      tone={verdict.within_noise ? 'warning' : 'healthy'}
                    >
                      {verdict.within_noise
                        ? 'Within noise'
                        : 'Statistically significant'}
                    </StatusBadge>
                    <span className="mono" style={{ fontSize: 11, color: 'var(--color-text-2)' }}>
                      {`simulation sweep, ${verdict.n_seeds} seeds`}
                    </span>
                  </div>
                  <div style={{ fontSize: 12 }}>{verdict.verdict_text}</div>
                  <KeyValue
                    label="95% CI (ARRRO − Greedy)"
                    value={`[${verdict.ci_95_low?.toFixed(2)}, ${verdict.ci_95_high?.toFixed(2)}]`}
                  />
                  <KeyValue
                    label="Mean (ARRRO vs Greedy)"
                    value={`${verdict.arrro_mean?.toFixed(2)} vs ${verdict.greedy_mean?.toFixed(2)}`}
                  />
                </>
              ) : (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                  <span className="mono" style={{ fontSize: 13, fontWeight: 600 }}>
                    Needs more seeds
                  </span>
                  <span style={{ fontSize: 11, color: 'var(--color-text-2)' }}>
                    {verdict?.verdict_text ??
                      'Multi-seed CI from /stats/verdict is not available yet.'}
                  </span>
                </div>
              )}
            </div>

            <div className={styles.integrityBox}>
              <div className={styles.boxHeading}>
                {isSampleData
                  ? 'Results Integrity (Development / Sample Data)'
                  : 'Results Integrity'}
              </div>
              <KeyValue label="Total Tasks" value={comparison.count} />
              <KeyValue
                label="Run Duration (ARRRO)"
                value={
                  arrroStats.durationMs !== null
                    ? `${(arrroStats.durationMs / 1000).toFixed(2)}s`
                    : '—'
                }
              />
              <KeyValue
                label="Workload / Seed / λ"
                value={`MVTec bottles · seed=${comparison.seed} · λ=${comparison.lambda_param}`}
              />
              <KeyValue
                label="Scheduled Fault Changes"
                value={comparison.fault_schedule?.length ?? 0}
              />
              <KeyValue
                label="git_sha"
                value={arrroStats.gitSha ?? greedyStats.gitSha ?? 'unknown'}
              />
            </div>
          </div>
        </>
      )}
    </div>
  );
};

