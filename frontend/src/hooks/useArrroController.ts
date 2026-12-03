import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  arrroApi,
  DEFAULT_API_BASE,
  DOCKER_NODE_URLS,
  LOCAL_NODE_URLS,
} from '../api/client';
import {
  applyArrroEvent,
  createInitialSimulationState,
  reconstructStateAtTime,
  reduceEvents,
} from '../store/eventReducer';
import type {
  ArrroEvent,
  DataSourceMode,
  DerivedSimulationState,
  ExperimentStatusResponse,
  FaultScheduleItem,
  FaultType,
  PolicyId,
  SavedComparison,
  StatsVerdictResponse,
  ViewRole,
} from '../types/arrro';

export interface ExperimentConfig {
  policy: PolicyId;
  count: number;
  interval_s: number;
  lambda_param: number;
  seed: number;
  nodePreset: 'docker' | 'local';
  useDemoFaultSchedule: boolean;
}

const DEFAULT_DEMO_FAULT_SCHEDULE: FaultScheduleItem[] = [
  {
    at_seq: 4,
    node_id: 'node-c',
    stale: false,
    stale_age_s: 45.0,
    lie: true,
    overload: true,
    overload_delay_ms: 180.0,
  },
  {
    at_seq: 16,
    node_id: 'node-c',
    stale: false,
    stale_age_s: 45.0,
    lie: false,
    overload: false,
    overload_delay_ms: 180.0,
  },
];

export type ConnectionHealth = 'disconnected' | 'connecting' | 'connected' | 'error';

export function useArrroController() {
  const [mode, setMode] = useState<DataSourceMode>('sample');
  const [viewRole, setViewRole] = useState<ViewRole>('scheduler');
  const [apiBaseUrl, setApiBaseUrl] = useState<string>(DEFAULT_API_BASE);
  const [samplePolicy, setSamplePolicy] = useState<PolicyId>('arrro');

  const [simState, setSimState] = useState<DerivedSimulationState>(() =>
    createInitialSimulationState(),
  );

  // Sample playback state
  const [sampleEvents, setSampleEvents] = useState<ArrroEvent[]>([]);
  const [sampleCursor, setSampleCursor] = useState<number>(0);
  const [samplePlaying, setSamplePlaying] = useState<boolean>(true);
  const [sampleLoadError, setSampleLoadError] = useState<string | null>(null);

  // Live backend state
  const [connectionHealth, setConnectionHealth] =
    useState<ConnectionHealth>('disconnected');
  const [experimentStatus, setExperimentStatus] =
    useState<ExperimentStatusResponse | null>(null);
  const [controlPending, setControlPending] = useState<boolean>(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [pendingFaults, setPendingFaults] = useState<Record<string, boolean>>({});
  const [streamEpoch, setStreamEpoch] = useState<number>(0);
  const [liveClockMs, setLiveClockMs] = useState<number | null>(null);

  // Replay mode state
  const [replayEvents, setReplayEvents] = useState<ArrroEvent[]>([]);
  const [replayCursorMs, setReplayCursorMs] = useState<number | null>(null);
  const [replayPlaying, setReplayPlaying] = useState<boolean>(false);
  const [replaySpeed, setReplaySpeed] = useState<number>(1);
  const [replaySourceLabel, setReplaySourceLabel] = useState<string>(
    'SAMPLE RUN (DEVELOPMENT DATA) · results/comparisons/cmp-1796241924494',
  );
  const [replayUsesSampleAssets, setReplayUsesSampleAssets] = useState<boolean>(true);
  const [savedComparisons, setSavedComparisons] = useState<SavedComparison[]>([]);

  // Phase 7: Comparison & Verdict state
  const [activeComparison, setActiveComparison] = useState<SavedComparison | null>(null);
  const [compGreedyEvents, setCompGreedyEvents] = useState<ArrroEvent[]>([]);
  const [compArrroEvents, setCompArrroEvents] = useState<ArrroEvent[]>([]);
  const [runningComparison, setRunningComparison] = useState<boolean>(false);
  const [verdict, setVerdict] = useState<StatsVerdictResponse | null>(null);

  const [config, setConfig] = useState<ExperimentConfig>({
    policy: 'arrro',
    count: 20,
    interval_s: 0.5,
    lambda_param: 2.0,
    seed: 42,
    nodePreset: 'docker',
    useDemoFaultSchedule: true,
  });

  const eventSourceRef = useRef<EventSource | null>(null);
  const lastBackendSyncRef = useRef<{ tsMs: number; perfMs: number } | null>(null);

  // Load recorded sample JSONL when in sample mode
  useEffect(() => {
    if (mode !== 'sample') return;
    let cancelled = false;
    setSampleLoadError(null);
    const url =
      samplePolicy === 'greedy'
        ? '/sample-data/greedy-events.jsonl'
        : '/sample-data/arrro-events.jsonl';

    fetch(url)
      .then((res) => {
        if (!res.ok) throw new Error(`Failed to load sample run (${res.status})`);
        return res.text();
      })
      .then((text) => {
        if (cancelled) return;
        const parsed: ArrroEvent[] = text
          .split(/\r?\n/)
          .filter((l) => l.trim().length > 0)
          .map((l) => JSON.parse(l) as ArrroEvent);
        setSampleEvents(parsed);
        const initialBatch = Math.min(parsed.length, 33);
        setSampleCursor(initialBatch);
        setSimState(reduceEvents(parsed.slice(0, initialBatch)));
        setSamplePlaying(true);
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        setSampleLoadError(err instanceof Error ? err.message : 'Sample load error');
      });

    return () => {
      cancelled = true;
    };
  }, [mode, samplePolicy]);

  // Sample playback timer driven strictly by recorded event deltas
  useEffect(() => {
    if (mode !== 'sample' || !samplePlaying) return;
    if (sampleCursor >= sampleEvents.length) {
      setSamplePlaying(false);
      return;
    }

    const prevTs =
      sampleCursor > 0
        ? sampleEvents[sampleCursor - 1].ts_ms
        : sampleEvents[sampleCursor].ts_ms;
    const nextTs = sampleEvents[sampleCursor].ts_ms;
    const rawDelta = Math.max(0, nextTs - prevTs);
    const delayMs = rawDelta <= 5 ? 25 : Math.min(450, Math.max(60, rawDelta));

    const timer = window.setTimeout(() => {
      setSampleCursor((prev) => {
        const nextIdx = Math.min(sampleEvents.length, prev + 1);
        if (nextIdx > prev) {
          const ev = sampleEvents[prev];
          setSimState((s) => applyArrroEvent(s, ev));
        }
        return nextIdx;
      });
    }, delayMs);

    return () => window.clearTimeout(timer);
  }, [mode, samplePlaying, sampleCursor, sampleEvents]);

  const restartSample = useCallback(() => {
    setSampleCursor(0);
    setSimState(createInitialSimulationState());
    setSamplePlaying(true);
  }, []);

  const jumpSampleToEnd = useCallback(() => {
    setSamplePlaying(false);
    setSampleCursor(sampleEvents.length);
    setSimState(reduceEvents(sampleEvents));
  }, [sampleEvents]);

  const stepSample = useCallback(() => {
    setSamplePlaying(false);
    setSampleCursor((prev) => {
      if (prev >= sampleEvents.length) return prev;
      const ev = sampleEvents[prev];
      setSimState((s) => applyArrroEvent(s, ev));
      return prev + 1;
    });
  }, [sampleEvents]);

  // Live SSE + Experiment Status polling
  useEffect(() => {
    if (mode !== 'live') {
      if (eventSourceRef.current) {
        eventSourceRef.current.close();
        eventSourceRef.current = null;
      }
      setConnectionHealth('disconnected');
      return;
    }

    let cancelled = false;
    setConnectionHealth('connecting');
    setActionError(null);
    setSimState(createInitialSimulationState());
    lastBackendSyncRef.current = null;
    setLiveClockMs(null);

    const pollStatus = async () => {
      try {
        const st = await arrroApi.getExperimentStatus(apiBaseUrl);
        if (!cancelled) {
          setExperimentStatus(st);
          setConnectionHealth('connected');
        }
      } catch (err) {
        if (!cancelled) {
          setConnectionHealth('error');
          setActionError(
            err instanceof Error ? err.message : 'Unable to reach orchestrator',
          );
        }
      }
    };

    void pollStatus();
    const statusTimer = window.setInterval(pollStatus, 1500);

    const es = new EventSource(arrroApi.getStreamUrl(apiBaseUrl, true));
    eventSourceRef.current = es;

    es.onopen = () => {
      if (!cancelled) setConnectionHealth('connected');
    };

    es.onmessage = (msg) => {
      if (cancelled) return;
      try {
        const ev = JSON.parse(msg.data) as ArrroEvent;
        lastBackendSyncRef.current = {
          tsMs: ev.ts_ms,
          perfMs: performance.now(),
        };
        setLiveClockMs(ev.ts_ms);
        setSimState((prev) => applyArrroEvent(prev, ev));
        if (ev.event === 'fault_injected' || ev.event === 'fault_cleared') {
          setPendingFaults((pf) => {
            const key = `${ev.node_id}:${ev.fault_type}`;
            if (!pf[key]) return pf;
            const copy = { ...pf };
            delete copy[key];
            return copy;
          });
        }
      } catch {
        // ignore keepalives or malformed lines
      }
    };

    es.onerror = () => {
      if (!cancelled) {
        setConnectionHealth('error');
      }
    };

    return () => {
      cancelled = true;
      window.clearInterval(statusTimer);
      es.close();
      eventSourceRef.current = null;
    };
  }, [mode, apiBaseUrl, streamEpoch]);

  // Smooth experiment clock for Live mode while running (synced to backend ts_ms, never raw wall clock)
  useEffect(() => {
    if (mode !== 'live' || experimentStatus?.status !== 'running') return;
    const tick = window.setInterval(() => {
      const sync = lastBackendSyncRef.current;
      if (sync) {
        setLiveClockMs(sync.tsMs + (performance.now() - sync.perfMs));
      }
    }, 50);
    return () => window.clearInterval(tick);
  }, [mode, experimentStatus?.status]);

  // Fetch saved comparisons & /stats/verdict (in Sample mode, load bundled sample comparison; never fabricate verdict)
  useEffect(() => {
    let cancelled = false;
    if (mode === 'sample') {
      setVerdict(null);
      Promise.all([
        fetch('/sample-data/comparison.json').then((r) => (r.ok ? r.json() : null)),
        fetch('/sample-data/greedy-events.jsonl').then((r) => (r.ok ? r.text() : '')),
        fetch('/sample-data/arrro-events.jsonl').then((r) => (r.ok ? r.text() : '')),
      ])
        .then(([cmp, gText, aText]) => {
          if (cancelled) return;
          setActiveComparison(cmp as SavedComparison | null);
          const parseLines = (t: string): ArrroEvent[] =>
            t
              .split(/\r?\n/)
              .filter((l) => l.trim().length > 0)
              .map((l) => JSON.parse(l) as ArrroEvent);
          setCompGreedyEvents(gText ? parseLines(gText) : []);
          setCompArrroEvents(aText ? parseLines(aText) : []);
        })
        .catch(() => {
          if (!cancelled) setActiveComparison(null);
        });
      return () => {
        cancelled = true;
      };
    }

    // Live or Replay: query backend /comparisons and /stats/verdict
    arrroApi
      .getStatsVerdict(apiBaseUrl, 'completion_rate')
      .then((v) => {
        if (!cancelled) setVerdict(v);
      })
      .catch(() => {
        if (!cancelled) setVerdict(null);
      });

    arrroApi
      .listComparisons(apiBaseUrl)
      .then(async (res) => {
        if (cancelled) return;
        const list = res.comparisons ?? [];
        setSavedComparisons(list);
        if (list.length === 0) {
          setActiveComparison(null);
          setCompGreedyEvents([]);
          setCompArrroEvents([]);
          return;
        }
        const latest = list[0];
        setActiveComparison(latest);
        try {
          const [gRes, aRes] = await Promise.allSettled([
            arrroApi.getComparisonEvents(apiBaseUrl, latest.comparison_id, 'greedy'),
            arrroApi.getComparisonEvents(apiBaseUrl, latest.comparison_id, 'arrro'),
          ]);
          if (!cancelled) {
            setCompGreedyEvents(
              gRes.status === 'fulfilled' ? (gRes.value.events ?? []) : [],
            );
            setCompArrroEvents(
              aRes.status === 'fulfilled' ? (aRes.value.events ?? []) : [],
            );
          }
        } catch {
          // ignore if comparison events unavailable
        }
      })
      .catch(() => {
        if (!cancelled) {
          setSavedComparisons([]);
          setActiveComparison(null);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [mode, apiBaseUrl]);

  const runComparison = useCallback(async () => {
    setRunningComparison(true);
    setActionError(null);
    try {
      const nodeUrls =
        config.nodePreset === 'docker' ? DOCKER_NODE_URLS : LOCAL_NODE_URLS;
      const summary = await arrroApi.runComparison(apiBaseUrl, {
        policy: 'arrro',
        lambda_param: config.lambda_param,
        count: config.count,
        interval_s: config.interval_s,
        seed: config.seed,
        node_urls: nodeUrls,
        fault_schedule: config.useDemoFaultSchedule
          ? DEFAULT_DEMO_FAULT_SCHEDULE
          : [],
        reset_before_start: true,
      });
      setActiveComparison(summary);
      const [gRes, aRes, listRes] = await Promise.all([
        arrroApi.getComparisonEvents(apiBaseUrl, summary.comparison_id, 'greedy'),
        arrroApi.getComparisonEvents(apiBaseUrl, summary.comparison_id, 'arrro'),
        arrroApi.listComparisons(apiBaseUrl),
      ]);
      setCompGreedyEvents(gRes.events ?? []);
      setCompArrroEvents(aRes.events ?? []);
      setSavedComparisons(listRes.comparisons ?? []);
    } catch (err) {
      setActionError(
        err instanceof Error ? err.message : 'Comparison run failed',
      );
    } finally {
      setRunningComparison(false);
    }
  }, [apiBaseUrl, config]);

  // Load Replay from an array of events at target timestamp
  const loadReplayEvents = useCallback(
    (
      events: ArrroEvent[],
      label: string,
      useSampleAssets: boolean,
      initialTsMs?: number,
    ) => {
      setReplayEvents(events);
      setReplaySourceLabel(label);
      setReplayUsesSampleAssets(useSampleAssets);
      setReplayPlaying(false);
      if (events.length === 0) {
        setReplayCursorMs(null);
        setSimState(createInitialSimulationState());
        return;
      }
      const minTs = events[0].ts_ms;
      const maxTs = events[events.length - 1].ts_ms;
      const target =
        initialTsMs !== undefined
          ? Math.max(minTs, Math.min(maxTs, initialTsMs))
          : minTs;
      setReplayCursorMs(target);
      setSimState(reconstructStateAtTime(events, target));
    },
    [],
  );

  // Enter replay mode from current Sample or Live timeline
  const enterReplayAt = useCallback(
    (targetTsMs: number) => {
      const sourceEvents =
        mode === 'sample' && sampleEvents.length > 0
          ? sampleEvents
          : simState.timelineEvents;
      const label =
        mode === 'sample'
          ? `SAMPLE RUN (DEVELOPMENT DATA) · results/comparisons/cmp-1796241924494 (${samplePolicy})`
          : `LIVE LOG SNAPSHOT (${simState.meta.policy ?? 'arrro'})`;
      const isSampleAssets = mode === 'sample';
      setSamplePlaying(false);
      setMode('replay');
      loadReplayEvents(sourceEvents, label, isSampleAssets, targetTsMs);
    },
    [mode, sampleEvents, samplePolicy, simState.timelineEvents, simState.meta.policy, loadReplayEvents],
  );

  // When switching directly to Replay mode with no loaded replay events yet, load sample arrro log
  useEffect(() => {
    if (mode !== 'replay' || replayEvents.length > 0) return;
    let cancelled = false;
    fetch('/sample-data/arrro-events.jsonl')
      .then((r) => (r.ok ? r.text() : ''))
      .then((text) => {
        if (cancelled || !text) return;
        const parsed = text
          .split(/\r?\n/)
          .filter((l) => l.trim().length > 0)
          .map((l) => JSON.parse(l) as ArrroEvent);
        loadReplayEvents(
          parsed,
          'SAMPLE RUN (DEVELOPMENT DATA) · results/comparisons/cmp-1796241924494 (arrro)',
          true,
        );
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [mode, replayEvents.length, loadReplayEvents]);

  const loadComparisonIntoReplay = useCallback(
    async (comparisonId: string, policy: PolicyId) => {
      setActionError(null);
      try {
        const res = await arrroApi.getComparisonEvents(apiBaseUrl, comparisonId, policy);
        loadReplayEvents(
          res.events,
          `SAVED COMPARISON · ${comparisonId} (${policy})`,
          false,
        );
      } catch (err) {
        setActionError(
          err instanceof Error ? err.message : 'Failed to load comparison events',
        );
      }
    },
    [apiBaseUrl, loadReplayEvents],
  );

  const loadSampleIntoReplay = useCallback(
    async (policy: PolicyId) => {
      const url =
        policy === 'greedy'
          ? '/sample-data/greedy-events.jsonl'
          : '/sample-data/arrro-events.jsonl';
      const res = await fetch(url);
      if (!res.ok) return;
      const text = await res.text();
      const parsed = text
        .split(/\r?\n/)
        .filter((l) => l.trim().length > 0)
        .map((l) => JSON.parse(l) as ArrroEvent);
      loadReplayEvents(
        parsed,
        `SAMPLE RUN (DEVELOPMENT DATA) · results/comparisons/cmp-1796241924494 (${policy})`,
        true,
      );
    },
    [loadReplayEvents],
  );

  const seekReplayMs = useCallback(
    (tsMs: number) => {
      if (replayEvents.length === 0) return;
      const minTs = replayEvents[0].ts_ms;
      const maxTs = replayEvents[replayEvents.length - 1].ts_ms;
      const clamped = Math.max(minTs, Math.min(maxTs, tsMs));
      setReplayCursorMs(clamped);
      setSimState(reconstructStateAtTime(replayEvents, clamped));
    },
    [replayEvents],
  );

  const stepReplayEvents = useCallback(
    (delta: -1 | 1) => {
      if (replayEvents.length === 0) return;
      setReplayPlaying(false);
      const cur = replayCursorMs ?? replayEvents[0].ts_ms;
      if (delta > 0) {
        const nextEv = replayEvents.find((e) => e.ts_ms > cur);
        if (nextEv) seekReplayMs(nextEv.ts_ms);
      } else {
        const prevEvents = replayEvents.filter((e) => e.ts_ms < cur);
        if (prevEvents.length > 0) {
          seekReplayMs(prevEvents[prevEvents.length - 1].ts_ms);
        }
      }
    },
    [replayEvents, replayCursorMs, seekReplayMs],
  );

  // Replay clock playback loop
  useEffect(() => {
    if (mode !== 'replay' || !replayPlaying || replayEvents.length === 0) return;
    const minTs = replayEvents[0].ts_ms;
    const maxTs = replayEvents[replayEvents.length - 1].ts_ms;
    const intervalMs = 60;

    const timer = window.setInterval(() => {
      setReplayCursorMs((prev) => {
        const current = prev ?? minTs;
        const next = Math.min(maxTs, current + intervalMs * replaySpeed);
        setSimState(reconstructStateAtTime(replayEvents, next));
        if (next >= maxTs) {
          setReplayPlaying(false);
        }
        return next;
      });
    }, intervalMs);

    return () => window.clearInterval(timer);
  }, [mode, replayPlaying, replayEvents, replaySpeed]);

  // Backend Actions (never fake success before backend confirms)
  const startExperiment = useCallback(async () => {
    setControlPending(true);
    setActionError(null);
    try {
      const nodeUrls =
        config.nodePreset === 'docker' ? DOCKER_NODE_URLS : LOCAL_NODE_URLS;
      const st = await arrroApi.startExperiment(apiBaseUrl, {
        policy: config.policy,
        lambda_param: config.lambda_param,
        count: config.count,
        interval_s: config.interval_s,
        seed: config.seed,
        node_urls: nodeUrls,
        fault_schedule: config.useDemoFaultSchedule
          ? DEFAULT_DEMO_FAULT_SCHEDULE
          : [],
        reset_before_start: true,
      });
      setExperimentStatus(st);
      setSimState(createInitialSimulationState());
      lastBackendSyncRef.current = null;
      setLiveClockMs(null);
      setStreamEpoch((e) => e + 1);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Start failed');
    } finally {
      setControlPending(false);
    }
  }, [apiBaseUrl, config]);

  const pauseExperiment = useCallback(async () => {
    setControlPending(true);
    setActionError(null);
    try {
      const st = await arrroApi.pauseExperiment(apiBaseUrl);
      setExperimentStatus(st);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Pause failed');
    } finally {
      setControlPending(false);
    }
  }, [apiBaseUrl]);

  const resumeExperiment = useCallback(async () => {
    setControlPending(true);
    setActionError(null);
    try {
      const st = await arrroApi.resumeExperiment(apiBaseUrl);
      setExperimentStatus(st);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Resume failed');
    } finally {
      setControlPending(false);
    }
  }, [apiBaseUrl]);

  const resetExperiment = useCallback(async () => {
    setControlPending(true);
    setActionError(null);
    try {
      const st = await arrroApi.resetExperiment(apiBaseUrl, config.policy);
      setExperimentStatus(st);
      setSimState(createInitialSimulationState());
      lastBackendSyncRef.current = null;
      setLiveClockMs(null);
      setPendingFaults({});
      setStreamEpoch((e) => e + 1);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Reset failed');
    } finally {
      setControlPending(false);
    }
  }, [apiBaseUrl, config.policy]);

  const toggleNodeFault = useCallback(
    async (
      nodeId: string,
      faultType: FaultType,
      nextEnabled: boolean,
      opts: { stale_age_s: number; overload_delay_ms: number },
    ) => {
      const key = `${nodeId}:${faultType}`;
      setPendingFaults((pf) => ({ ...pf, [key]: true }));
      setActionError(null);

      try {
        const currentFaults =
          simState.inspectorFaults[nodeId] ??
          simState.inspectorTruth[nodeId]?.activeFaults ??
          [];
        const hasFault = (t: FaultType) =>
          t === faultType ? nextEnabled : currentFaults.includes(t);
        const nodeUrls =
          config.nodePreset === 'docker' ? DOCKER_NODE_URLS : LOCAL_NODE_URLS;

        await arrroApi.setNodeFaults(apiBaseUrl, nodeId, {
          node_url: nodeUrls[nodeId],
          stale: hasFault('stale'),
          stale_age_s: opts.stale_age_s,
          lie: hasFault('lie'),
          overload: hasFault('overload'),
          overload_delay_ms: opts.overload_delay_ms,
        });
        setPendingFaults((pf) => {
          const copy = { ...pf };
          delete copy[key];
          return copy;
        });
      } catch (err) {
        setPendingFaults((pf) => {
          const copy = { ...pf };
          delete copy[key];
          return copy;
        });
        setActionError(
          err instanceof Error ? err.message : `Fault update failed on ${nodeId}`,
        );
      }
    },
    [apiBaseUrl, config.nodePreset, simState.inspectorFaults, simState.inspectorTruth],
  );

  // Clock used by DeadlineRings (strictly replay clock in Replay, event clock in Sample, experiment clock in Live)
  const activeClockMs = useMemo(() => {
    if (mode === 'replay') return replayCursorMs;
    if (mode === 'sample') return simState.meta.latestTsMs;
    return liveClockMs ?? simState.meta.latestTsMs;
  }, [mode, replayCursorMs, liveClockMs, simState.meta.latestTsMs]);

  // Bounds for TimelineScrubber
  const timelineBounds = useMemo(() => {
    const evs = mode === 'replay' ? replayEvents : simState.timelineEvents;
    if (evs.length === 0) {
      return { minTsMs: null, maxTsMs: null };
    }
    return {
      minTsMs: evs[0].ts_ms,
      maxTsMs: evs[evs.length - 1].ts_ms,
    };
  }, [mode, replayEvents, simState.timelineEvents]);

  return {
    mode,
    setMode,
    viewRole,
    setViewRole,
    apiBaseUrl,
    setApiBaseUrl,
    samplePolicy,
    setSamplePolicy,
    simState,
    sampleEventsCount: sampleEvents.length,
    sampleCursor,
    samplePlaying,
    setSamplePlaying,
    sampleLoadError,
    restartSample,
    jumpSampleToEnd,
    stepSample,
    connectionHealth,
    experimentStatus,
    controlPending,
    actionError,
    pendingFaults,
    config,
    setConfig,
    startExperiment,
    pauseExperiment,
    resumeExperiment,
    resetExperiment,
    toggleNodeFault,
    // Phase 5 & 6 additions
    activeClockMs,
    timelineBounds,
    replayEvents,
    replayCursorMs,
    replayPlaying,
    setReplayPlaying,
    replaySpeed,
    setReplaySpeed,
    replaySourceLabel,
    replayUsesSampleAssets,
    savedComparisons,
    enterReplayAt,
    seekReplayMs,
    stepReplayEvents,
    loadComparisonIntoReplay,
    loadSampleIntoReplay,
    // Phase 7
    activeComparison,
    compGreedyEvents,
    compArrroEvents,
    runningComparison,
    verdict,
    runComparison,
  };
}
