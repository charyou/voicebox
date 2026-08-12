import type {
  ActiveTasks,
  BackendControlState,
  BatchSummary,
  Generation,
  PodcastDraft,
  Profile,
  RuntimeMetrics,
  Stats,
} from './types';

const API = '/api';

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch(`${API}${path}`, options);
  if (!response.ok) {
    let detail = response.statusText;
    try {
      const body = await response.json();
      detail = typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail ?? body);
    } catch {
      detail = await response.text();
    }
    throw new Error(detail || `Request failed (${response.status})`);
  }
  return response.json() as Promise<T>;
}

async function controlRequest<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch(`/studio-control${path}`, options);
  if (!response.ok) {
    const body = await response.json().catch(() => ({ detail: response.statusText }));
    throw new Error(typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail));
  }
  return response.json() as Promise<T>;
}

export const studioApi = {
  backendStatus: () => controlRequest<BackendControlState>('/status'),
  startBackend: () => controlRequest<BackendControlState>('/start', { method: 'POST' }),
  restartBackend: () => controlRequest<BackendControlState>('/restart', { method: 'POST' }),
  health: () => request<Record<string, unknown>>('/health'),
  runtime: () => request<RuntimeMetrics>('/health/runtime'),
  profiles: () => request<Profile[]>('/profiles'),
  stats: () => request<Stats>('/history/stats'),
  active: () => request<ActiveTasks>('/tasks/active'),
  history: (limit = 40, offset = 0) =>
    request<{ items: Generation[]; total: number }>(`/history?limit=${limit}&offset=${offset}`),
  generation: (id: string) => request<Generation>(`/history/${id}`),
  recentBatches: () => request<{ items: BatchSummary[] }>('/generate/qwen-batches/recent'),
  batch: (id: string) => request<{ batch_id: string; items: Generation[] }>(`/generate/qwen-batch/${id}`),
  generate: (payload: {
    profile_id: string;
    text: string;
    language: string;
    seed: number;
    optimization_mode: string;
    max_chunk_chars: number;
    crossfade_ms: number;
    normalize: boolean;
  }) =>
    request<Generation>('/generate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ...payload, engine: 'qwen', model_size: '1.7B' }),
    }),
  generateBatch: (
    items: Array<{ profile_id: string; text: string; language: string; seed: number }>,
    options: { batchSize: number; mode: string; source: string; sortByLength?: boolean },
  ) =>
    request<{ batch_id: string; batch_size: number; generations: Generation[] }>('/generate/qwen-batch', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        items,
        batch_size: options.batchSize,
        model_size: '1.7B',
        optimization_mode: options.mode,
        normalize: true,
        sort_by_length: options.sortByLength ?? true,
        source: options.source,
      }),
    }),
  cancelBatch: (batchId: string, generationIds: string[]) =>
    request<{ message: string }>(`/generate/qwen-batch/${batchId}/cancel`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ generation_ids: generationIds }),
    }),
  retry: (id: string) => request<Generation>(`/generate/${id}/retry`, { method: 'POST' }),
  flag: (id: string) => request<{ message: string }>(`/generate/${id}/flag`, { method: 'POST' }),
  createProfile: (name: string, language: string) =>
    request<Profile>('/profiles', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        name,
        language,
        voice_type: 'cloned',
        default_engine: 'qwen',
        description: 'Created in Voicebox Studio.',
      }),
    }),
  addSample: async (profileId: string, file: File, transcript: string) => {
    const body = new FormData();
    body.append('file', file);
    body.append('reference_text', transcript);
    return request<Record<string, unknown>>(`/profiles/${profileId}/samples`, { method: 'POST', body });
  },
  podcastExport: async (draft: PodcastDraft) => {
    const rows = draft.preparedRows.map((row) => ({
      generation_id: row.generationId,
      speaker: row.speaker,
      text: row.text,
      language: row.language,
      pause_ms: row.pauseMs,
      source_order: row.order,
    }));
    const response = await fetch(`${API}/studio/podcast/export`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ job_id: draft.jobId, title: draft.title || 'Voicebox Podcast', rows }),
    });
    if (!response.ok) {
      const body = await response.json().catch(() => ({ detail: response.statusText }));
      throw new Error(typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail));
    }
    return response.blob();
  },
};

export const audioUrl = (generationId: string) => `${API}/audio/${generationId}`;
