import type {
  ActiveTasks,
  BackendControlState,
  BatchSummary,
  Generation,
  PodcastDraft,
  PodcastJobDetail,
  Profile,
  ProfileSample,
  RuntimeMetrics,
  Stats,
} from './types';

const API = '/api';

const mixToApi = (mix = {} as NonNullable<PodcastDraft['mixSettings']>) => ({
  preset: mix.preset || 'normal',
  curve: mix.curve || 'equal_power',
  default_crossfade_ms: mix.defaultCrossfadeMs ?? 70,
  short_line_chars: mix.shortLineChars ?? 70,
  short_crossfade_ms: mix.shortCrossfadeMs ?? 180,
  long_line_chars: mix.longLineChars ?? 260,
  long_crossfade_ms: mix.longCrossfadeMs ?? 35,
  cutoff_fade_ms: mix.cutoffFadeMs ?? 45,
});

function podcastJobFromApi(payload: any): PodcastJobDetail {
  const mix = payload.job.mix || {};
  const generationById = new Map<string, Generation>((payload.generations || []).map((item: Generation) => [item.id, item]));
  return {
    job: {
      batchId: payload.job.batch_id,
      jobId: payload.job.job_id,
      title: payload.job.title,
      batchSize: payload.job.batch_size,
      mode: payload.job.mode,
      mixSettings: {
        preset: mix.preset || 'normal', curve: mix.curve || 'equal_power',
        defaultCrossfadeMs: mix.default_crossfade_ms ?? 70,
        shortLineChars: mix.short_line_chars ?? 70, shortCrossfadeMs: mix.short_crossfade_ms ?? 180,
        longLineChars: mix.long_line_chars ?? 260, longCrossfadeMs: mix.long_crossfade_ms ?? 35,
        cutoffFadeMs: mix.cutoff_fade_ms ?? 45, includeMp3: mix.include_mp3 ?? false,
        mp3BitrateKbps: mix.mp3_bitrate_kbps ?? 192,
      },
      rows: (payload.job.rows || []).map((row: any) => {
        const generation = generationById.get(row.generation_id);
        return {
          order: row.source_order, sourceOrder: row.source_order, speaker: row.speaker,
          text: row.text, language: row.language, pauseMs: row.pause_ms,
          profileId: row.profile_id, generationId: row.generation_id,
          previousGenerationIds: row.previous_generation_ids || [],
          status: generation?.status, error: generation?.error,
          performance: generation?.performance, duration: generation?.duration,
        };
      }),
      createdAt: payload.job.created_at, updatedAt: payload.job.updated_at,
      inferred: Boolean(payload.job.inferred), exports: payload.job.exports || [],
    },
    generations: payload.generations || [],
    hasExports: Boolean(payload.has_exports),
    exportDirectory: payload.export_directory,
  };
}

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch(`${API}${path}`, options);
  if (!response.ok) {
    let detail = response.statusText;
    const raw = await response.text();
    try {
      const body = JSON.parse(raw);
      detail = typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail ?? body);
    } catch {
      detail = raw;
    }
    throw new Error(detail || `Request failed (${response.status})`);
  }
  return response.json() as Promise<T>;
}

async function controlRequest<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch(`/studio-control${path}`, options);
  if (!response.ok) {
    const raw = await response.text();
    let body: { detail?: unknown } = { detail: raw || response.statusText };
    try { body = JSON.parse(raw); } catch { /* keep plain-text detail */ }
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
  regenerate: (id: string) => request<Generation>(`/generate/${id}/regenerate`, { method: 'POST' }),
  cancelGeneration: (id: string) => request<{ message: string }>(`/generate/${id}/cancel`, { method: 'POST' }),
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
    return request<ProfileSample>(`/profiles/${profileId}/samples`, { method: 'POST', body });
  },
  profileSamples: (profileId: string) => request<ProfileSample[]>(`/profiles/${profileId}/samples`),
  updateProfile: (profile: Profile, patch: { name: string; language: string; description: string }) =>
    request<Profile>(`/profiles/${profile.id}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        name: patch.name,
        language: patch.language,
        description: patch.description,
        voice_type: profile.voice_type || 'cloned',
        default_engine: profile.default_engine || 'qwen',
      }),
    }),
  updateSampleText: (sampleId: string, referenceText: string) =>
    request<ProfileSample>(`/profiles/samples/${sampleId}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ reference_text: referenceText }),
    }),
  replaceSampleAudio: async (sampleId: string, file: File) => {
    const body = new FormData();
    body.append('file', file);
    return request<ProfileSample>(`/profiles/samples/${sampleId}/audio`, { method: 'PUT', body });
  },
  convertSampleToMono: (sampleId: string) =>
    request<{ sample: ProfileSample; changed: boolean }>(`/profiles/samples/${sampleId}/mono`, { method: 'POST' }),
  deleteSample: (sampleId: string) =>
    request<{ message: string }>(`/profiles/samples/${sampleId}`, { method: 'DELETE' }),
  podcastJob: async (batchId: string) => podcastJobFromApi(await request<any>(`/studio/podcast/jobs/${batchId}`)),
  savePodcastJob: async (draft: PodcastDraft) => {
    if (!draft.batchId) throw new Error('Podcast batch id is missing.');
    const payload = await request<any>(`/studio/podcast/jobs/${draft.batchId}`, {
      method: 'PUT', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        job_id: draft.batchId,
        title: draft.title || 'Voicebox Podcast', batch_size: draft.batchSize, mode: draft.mode,
        mix: mixToApi(draft.mixSettings),
        include_mp3: draft.mixSettings?.includeMp3 ?? false,
        mp3_bitrate_kbps: draft.mixSettings?.mp3BitrateKbps ?? 192,
        rows: draft.preparedRows.map((row) => ({
          generation_id: row.generationId, source_order: row.order, speaker: row.speaker,
          text: row.text, language: row.language, pause_ms: row.pauseMs,
          profile_id: row.profileId, previous_generation_ids: [],
        })),
      }),
    });
    return podcastJobFromApi(payload);
  },
  rerenderPodcastRow: (batchId: string, row: { order: number; profileId: string; speaker: string; text: string; language: string; pauseMs: number }) =>
    request<Generation>(`/studio/podcast/jobs/${batchId}/rows/${row.order}/rerender`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ profile_id: row.profileId, speaker: row.speaker, text: row.text, language: row.language, pause_ms: row.pauseMs }),
    }),
  openPodcastDirectory: (batchId: string) => request<{ path: string }>(`/studio/podcast/jobs/${batchId}/open-directory`, { method: 'POST' }),
  podcastExport: async (draft: Pick<PodcastDraft, 'jobId' | 'batchId' | 'title' | 'preparedRows' | 'mixSettings'>) => {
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
      body: JSON.stringify({
        job_id: draft.jobId,
        batch_id: draft.batchId,
        title: draft.title || 'Voicebox Podcast',
        rows,
        mix: mixToApi(draft.mixSettings),
        include_mp3: draft.mixSettings?.includeMp3 ?? false,
        mp3_bitrate_kbps: draft.mixSettings?.mp3BitrateKbps ?? 192,
      }),
    });
    if (!response.ok) {
      const raw = await response.text();
      let body: { detail?: unknown } = { detail: raw || response.statusText };
      try { body = JSON.parse(raw); } catch { /* keep plain-text detail */ }
      throw new Error(typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail));
    }
    return response.blob();
  },
};

export const audioUrl = (generationId: string) => `${API}/audio/${generationId}`;
export const sampleAudioUrl = (sampleId: string) => `${API}/profiles/samples/${sampleId}/audio`;
