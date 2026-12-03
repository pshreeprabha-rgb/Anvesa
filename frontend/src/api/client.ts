import type {
  ArrroEvent,
  ExperimentStartPayload,
  ExperimentStatusResponse,
  NodeFaultSwitchPayload,
  NodeStatusRow,
  SavedComparison,
  StatsVerdictResponse,
} from '../types/arrro';

export const DEFAULT_API_BASE =
  (import.meta.env.VITE_API_BASE as string | undefined) ?? 'http://localhost:8000';

export const DOCKER_NODE_URLS: Record<string, string> = {
  'node-a': 'http://node-a:8001',
  'node-b': 'http://node-b:8002',
  'node-c': 'http://node-c:8003',
  'node-d': 'http://node-d:8004',
};

export const LOCAL_NODE_URLS: Record<string, string> = {
  'node-a': 'http://localhost:8001',
  'node-b': 'http://localhost:8002',
  'node-c': 'http://localhost:8003',
  'node-d': 'http://localhost:8004',
};

async function requestJson<T>(
  baseUrl: string,
  path: string,
  init?: RequestInit,
): Promise<T> {
  const url = `${baseUrl.replace(/\/$/, '')}${path}`;
  const resp = await fetch(url, {
    headers: {
      'Content-Type': 'application/json',
      ...(init?.headers ?? {}),
    },
    ...init,
  });
  if (!resp.ok) {
    let detail = `HTTP ${resp.status}`;
    try {
      const errBody = await resp.json();
      if (typeof errBody?.detail === 'string') {
        detail = errBody.detail;
      }
    } catch {
      // ignore non-json error body
    }
    throw new Error(detail);
  }
  return (await resp.json()) as T;
}

export const arrroApi = {
  getHealth(baseUrl: string) {
    return requestJson<{ status: string; policy: string; known_nodes: string[] }>(
      baseUrl,
      '/health',
    );
  },

  getExperimentStatus(baseUrl: string) {
    return requestJson<ExperimentStatusResponse>(baseUrl, '/experiment/status');
  },

  startExperiment(baseUrl: string, payload: ExperimentStartPayload) {
    return requestJson<ExperimentStatusResponse>(baseUrl, '/experiment/start', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  pauseExperiment(baseUrl: string) {
    return requestJson<ExperimentStatusResponse>(baseUrl, '/experiment/pause', {
      method: 'POST',
    });
  },

  resumeExperiment(baseUrl: string) {
    return requestJson<ExperimentStatusResponse>(baseUrl, '/experiment/resume', {
      method: 'POST',
    });
  },

  resetExperiment(baseUrl: string, policy?: string) {
    const query = policy ? `?policy=${encodeURIComponent(policy)}` : '';
    return requestJson<ExperimentStatusResponse>(
      baseUrl,
      `/experiment/reset${query}`,
      { method: 'POST' },
    );
  },

  /**
   * Note: includeInspector=false MUST be used for Scheduler view (Ground Rule 4).
   */
  getNodesStatus(baseUrl: string, includeInspector: boolean) {
    return requestJson<{ policy: string; nodes: NodeStatusRow[] }>(
      baseUrl,
      `/nodes/status?include_inspector=${includeInspector ? 'true' : 'false'}`,
    );
  },

  setNodeFaults(baseUrl: string, nodeId: string, payload: NodeFaultSwitchPayload) {
    return requestJson<{
      node_id: string;
      confirmed_faults: Record<string, unknown>;
      emitted_events: ArrroEvent[];
    }>(baseUrl, `/nodes/${encodeURIComponent(nodeId)}/faults`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  getEvents(baseUrl: string, params?: { since?: number; offset?: number; limit?: number }) {
    const qs = new URLSearchParams();
    if (params?.since !== undefined) qs.set('since', String(params.since));
    if (params?.offset !== undefined) qs.set('offset', String(params.offset));
    if (params?.limit !== undefined) qs.set('limit', String(params.limit));
    const q = qs.toString();
    return requestJson<{ events: ArrroEvent[]; next_offset: number }>(
      baseUrl,
      `/events${q ? `?${q}` : ''}`,
    );
  },

  getStreamUrl(baseUrl: string, fromStart = true): string {
    return `${baseUrl.replace(/\/$/, '')}/events/stream?from_start=${fromStart ? 'true' : 'false'}`;
  },

  getImageUrl(
    imagePath: string | null | undefined,
    mode: 'sample' | 'live' | 'replay',
    baseUrl: string,
    preferSampleAssets = false,
  ): string | null {
    if (!imagePath) return null;
    if (mode === 'sample' || preferSampleAssets) {
      return `/sample-photos/${imagePath.replace(/^\/+/, '')}`;
    }
    return `${baseUrl.replace(/\/$/, '')}/image/${imagePath.replace(/^\/+/, '')}`;
  },

  listComparisons(baseUrl: string) {
    return requestJson<{
      comparisons: SavedComparison[];
    }>(baseUrl, '/comparisons');
  },

  getComparison(baseUrl: string, comparisonId: string) {
    return requestJson<SavedComparison>(
      baseUrl,
      `/comparisons/${encodeURIComponent(comparisonId)}`,
    );
  },

  runComparison(baseUrl: string, payload: ExperimentStartPayload) {
    return requestJson<SavedComparison>(baseUrl, '/experiment/compare', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  getStatsVerdict(baseUrl: string, metric = 'completion_rate') {
    return requestJson<StatsVerdictResponse>(
      baseUrl,
      `/stats/verdict?metric=${encodeURIComponent(metric)}`,
    );
  },

  getComparisonEvents(baseUrl: string, comparisonId: string, policy: string) {
    return requestJson<{
      comparison_id: string;
      policy: string;
      events: ArrroEvent[];
    }>(
      baseUrl,
      `/comparisons/${encodeURIComponent(comparisonId)}/${encodeURIComponent(policy)}/events`,
    );
  },
};

