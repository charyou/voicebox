import type {
  ActiveTasks,
  BackendControlState,
  BatchSummary,
  Generation,
  ModelStatus,
  PodcastDraft,
  PodcastJobDetail,
  Profile,
  ProfileSample,
  RuntimeMetrics,
  SpeakerSpaceStatus,
  Stats,
  VoiceAnalysis,
} from './types';
import type { ExperimentDetail, ExperimentManifest, ExperimentSummary, FeedbackEvent, MethodEvidence } from './research.ts';
import type { LabBatchItem, LabEngine, LabSession } from './voiceLab.ts';
// Explicit extension: the Node contract tests load this module via strip-types.
import { buildBriefRefinementRequest, DESIGN_ENGINE, sanitizeRefinedBrief } from './voiceDesign.ts';
import { buildVoiceIdeasPrompt, finalizeIdeas, libraryIdeas, parseVoiceIdeas } from './voiceIdeas.ts';
import type { VoiceIdea, VoiceIdeaRequest } from './voiceIdeas.ts';
import { buildDirectionPrompt, parseDirections } from './delivery.ts';
import { sparkIdea, sparkToInstruct, surpriseSpark } from './surprise.ts';
import type { SurpriseLevel } from './surprise.ts';
import type { QwenModelSize, StudioVoiceEngine } from './voices';

const API = '/api';

export type VoiceboxResearchMode = 'upstream' | 'fast' | 'graph';

export type VoiceboxServerCapabilities = {
  schema_version: 1;
  api_contract: 'voicebox-http/1';
  server_version: string | null;
  features: {
    single_generation: boolean;
    generation_cancel: boolean;
    profile_samples: boolean;
    runtime_metrics: boolean;
    tensor_batch: boolean;
    podcast_jobs: boolean;
    generation_exports: boolean;
    research_modes: VoiceboxResearchMode[];
    sample_maintenance: boolean;
    research_output_flagging: boolean;
    true_audio_streaming: boolean;
    /** Server renders designed profiles with a VoiceDesign engine. */
    voice_design: boolean;
    /** POST /profiles/from-generation exists (keep a take as a voice). */
    profile_from_generation: boolean;
    /** Cloned voices render with CustomVoice + a delivery direction. */
    expressive_clone: boolean;
    /** Batch rows accept ``speaker`` voice recipes; /voices/space exists (ADR-0007). */
    speaker_recipes: boolean;
    /** /voices/analysis/{id} gives automated estimates for a take. */
    voice_analysis: boolean;
    /** The experimental merged engine ``qwen_hybrid`` is registered. */
    hybrid_engine: boolean;
  };
};

export type StudioFeatureAvailability = {
  runtime: boolean;
  tensorBatch: boolean;
  podcastSerial: boolean;
  podcastDurable: boolean;
  generationExports: boolean;
  researchModes: VoiceboxResearchMode[];
  sampleMaintenance: boolean;
  outputFlagging: boolean;
  singleGeneration: boolean;
  voiceDesign: boolean;
  profileFromGeneration: boolean;
  expressiveClone: boolean;
  speakerRecipes: boolean;
  voiceAnalysis: boolean;
  hybridEngine: boolean;
};

type OpenApiDocument = { paths?: Record<string, Record<string, unknown>> };

class ApiError extends Error {
  readonly status: number;

  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

export class UnsupportedServerFeatureError extends Error {}

function isRecord(value: unknown): value is Record<string, unknown> {
  return Boolean(value) && typeof value === 'object' && !Array.isArray(value);
}

function parseAdvertisedCapabilities(value: unknown): VoiceboxServerCapabilities {
  if (!isRecord(value) || value.schema_version !== 1 || value.api_contract !== 'voicebox-http/1' || !isRecord(value.features)) {
    throw new Error('Voicebox returned an unsupported capabilities contract.');
  }
  const features = value.features;
  const booleans = [
    'single_generation', 'generation_cancel', 'profile_samples', 'runtime_metrics', 'tensor_batch',
    'podcast_jobs', 'sample_maintenance', 'research_output_flagging', 'true_audio_streaming',
  ];
  if (booleans.some((key) => typeof features[key] !== 'boolean') || !Array.isArray(features.research_modes)) {
    throw new Error('Voicebox returned an invalid capabilities document.');
  }
  const researchModes = features.research_modes.filter(
    (mode): mode is VoiceboxResearchMode => mode === 'upstream' || mode === 'fast' || mode === 'graph',
  );
  if (researchModes.length !== features.research_modes.length) {
    throw new Error('Voicebox advertised an unknown research mode.');
  }
  return {
    schema_version: 1,
    api_contract: 'voicebox-http/1',
    server_version: typeof value.server_version === 'string' ? value.server_version : null,
    features: {
      single_generation: features.single_generation as boolean,
      generation_cancel: features.generation_cancel as boolean,
      profile_samples: features.profile_samples as boolean,
      runtime_metrics: features.runtime_metrics as boolean,
      tensor_batch: features.tensor_batch as boolean,
      podcast_jobs: features.podcast_jobs as boolean,
      generation_exports: features.generation_exports === true,
      research_modes: researchModes,
      sample_maintenance: features.sample_maintenance as boolean,
      research_output_flagging: features.research_output_flagging as boolean,
      true_audio_streaming: features.true_audio_streaming as boolean,
      // Additive v1 fields: older enhanced servers omit them (= unsupported).
      voice_design: features.voice_design === true,
      profile_from_generation: features.profile_from_generation === true,
      expressive_clone: features.expressive_clone === true,
      speaker_recipes: features.speaker_recipes === true,
      voice_analysis: features.voice_analysis === true,
      hybrid_engine: features.hybrid_engine === true,
    },
  };
}

function hasOperation(document: OpenApiDocument, path: string, method: string): boolean {
  return Boolean(document.paths?.[path]?.[method.toLowerCase()]);
}

function baselineCapabilities(document: OpenApiDocument): VoiceboxServerCapabilities {
  const singleGeneration = hasOperation(document, '/generate', 'post')
    && hasOperation(document, '/profiles', 'get')
    && hasOperation(document, '/history', 'get');
  return {
    schema_version: 1,
    api_contract: 'voicebox-http/1',
    server_version: null,
    features: {
      single_generation: singleGeneration,
      generation_cancel: hasOperation(document, '/generate/{generation_id}/cancel', 'post'),
      profile_samples: hasOperation(document, '/profiles/{profile_id}/samples', 'get')
        && hasOperation(document, '/profiles/{profile_id}/samples', 'post'),
      runtime_metrics: false,
      tensor_batch: false,
      podcast_jobs: false,
      generation_exports: false,
      research_modes: singleGeneration ? ['upstream'] : [],
      sample_maintenance: false,
      research_output_flagging: false,
      true_audio_streaming: false,
      // A stock server advertises no capability document; the engine is
      // detected later from its model registry (/models/status).
      voice_design: false,
      profile_from_generation: hasOperation(document, '/profiles/from-generation', 'post'),
      expressive_clone: false,
      speaker_recipes: false,
      voice_analysis: false,
      hybrid_engine: false,
    },
  };
}

export function studioFeatureAvailability(capabilities: VoiceboxServerCapabilities | null): StudioFeatureAvailability {
  const features = capabilities?.features;
  return {
    runtime: Boolean(features?.runtime_metrics),
    tensorBatch: Boolean(features?.tensor_batch),
    podcastSerial: Boolean(features?.single_generation && features.profile_samples),
    podcastDurable: Boolean(features?.podcast_jobs),
    generationExports: Boolean(features?.generation_exports),
    researchModes: features?.research_modes || [],
    sampleMaintenance: Boolean(features?.sample_maintenance),
    outputFlagging: Boolean(features?.research_output_flagging),
    singleGeneration: Boolean(features?.single_generation),
    voiceDesign: Boolean(features?.voice_design),
    profileFromGeneration: Boolean(features?.profile_from_generation),
    expressiveClone: Boolean(features?.expressive_clone),
    speakerRecipes: Boolean(features?.speaker_recipes),
    voiceAnalysis: Boolean(features?.voice_analysis),
    hybridEngine: Boolean(features?.hybrid_engine),
  };
}

/**
 * VoiceDesign is usable when the server advertises it or its model registry
 * lists the VoiceDesign checkpoint (a stock server that ships the engine but
 * no Studio capability document). Installation state is separate.
 */
export function voiceDesignSupported(
  capabilities: VoiceboxServerCapabilities | null,
  models: ModelStatus[] | null,
): boolean {
  if (!capabilities?.features.single_generation) return false;
  return capabilities.features.voice_design
    || Boolean(models?.some((model) => model.model_name.startsWith('qwen-voice-design-')));
}

export function reconcilePodcastDraftCapabilities(
  draft: PodcastDraft,
  capabilities: VoiceboxServerCapabilities | null,
): PodcastDraft {
  if (!capabilities) return draft;
  const available = studioFeatureAvailability(capabilities);
  const batchSize = available.tensorBatch ? draft.batchSize : 1;
  const mode = available.researchModes.includes(draft.mode) ? draft.mode : 'upstream';
  if (batchSize === draft.batchSize && mode === draft.mode) return draft;
  return { ...draft, batchSize, mode };
}

export function voiceboxConnectionLabel(capabilities: VoiceboxServerCapabilities | null): string {
  if (!capabilities) return 'Disconnected';
  const features = capabilities.features;
  const enhanced = features.runtime_metrics || features.tensor_batch || features.podcast_jobs
    || features.generation_exports
    || features.sample_maintenance || features.research_output_flagging
    || features.research_modes.some((mode) => mode !== 'upstream');
  return enhanced ? 'Voicebox enhanced' : 'Voicebox baseline';
}

type ServerAdapter = { kind: 'baseline' | 'enhanced'; capabilities: VoiceboxServerCapabilities };
let serverAdapter: ServerAdapter | null = null;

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
      schemaVersion: 1,
      kind: 'durable-job-snapshot',
      id: payload.job.id || payload.job.job_id || payload.job.batch_id,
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
      inferred: Boolean(payload.job.inferred),
      exports: (payload.job.exports || []).map((item: { created_at?: string; revision: string; artifact_name?: string }) => ({
        createdAt: item.created_at || payload.job.updated_at,
        revision: item.revision,
        artifactName: item.artifact_name || 'podcast.zip',
      })),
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
    throw new ApiError(detail || `Request failed (${response.status})`, response.status);
  }
  return response.json() as Promise<T>;
}

export async function negotiateVoiceboxCapabilities(): Promise<VoiceboxServerCapabilities> {
  try {
    const advertised = parseAdvertisedCapabilities(await request<unknown>('/studio/capabilities'));
    serverAdapter = { kind: 'enhanced', capabilities: advertised };
    return advertised;
  } catch (error) {
    if (!(error instanceof ApiError) || error.status !== 404) throw error;
  }

  // A 404 means an older server. Health and OpenAPI are read-only and let us
  // prove exact baseline operations without guessing from vendor or version.
  const [health, openApi] = await Promise.all([
    request<Record<string, unknown>>('/health'),
    request<OpenApiDocument>('/openapi.json'),
  ]);
  if (health.status !== 'healthy') throw new Error('Voicebox health probe did not report a healthy server.');
  const capabilities = baselineCapabilities(openApi);
  serverAdapter = { kind: 'baseline', capabilities };
  return capabilities;
}

function activeCapabilities(): VoiceboxServerCapabilities {
  if (!serverAdapter) throw new Error('Voicebox capabilities have not been negotiated.');
  return serverAdapter.capabilities;
}

function requireFeature(feature: keyof StudioFeatureAvailability, message: string): void {
  if (!studioFeatureAvailability(activeCapabilities())[feature]) throw new UnsupportedServerFeatureError(message);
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

export type AssistProvider = 'auto' | 'chatgpt' | 'local';
export type AssistStatus = {
  chatgpt: { signed_in: boolean; email?: string | null; plan?: string | null; model?: string | null; sign_in_pending: boolean; last_error?: string | null };
  local: { available: boolean; model: string };
};
export type AssistResult = { text: string; provider: 'chatgpt' | 'local'; model?: string };
export type FinalVoiceIdea = VoiceIdea & { estSeconds: number; trimmed: boolean; fits: boolean };
export type VoiceIdeasResult = {
  ideas: FinalVoiceIdea[];
  provider: 'chatgpt' | 'local' | 'library';
  model?: string;
  notice?: string | null;
};

const guideCache = new Map<string, string | null>();
let libraryRotation = 0;

/** The Studio companion (supervisor) is absent, e.g. under plain Vite. */
export class AssistUnavailableError extends Error {}

/** Assistant errors carry a stable code from the companion. */
export class AssistError extends Error {
  readonly code: string;
  constructor(message: string, code: string) {
    super(message);
    this.code = code;
  }
}

async function assistRequest<T>(path: string, options?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/studio-control${path}`, options);
  } catch {
    throw new AssistUnavailableError('The Studio companion is not running.');
  }
  const raw = await response.text();
  let body: any = null;
  try { body = JSON.parse(raw); } catch { /* not a companion response */ }
  if (!body || typeof body !== 'object') throw new AssistUnavailableError('The Studio companion is not running.');
  if (!response.ok) {
    if (typeof body.code === 'string') throw new AssistError(String(body.detail || body.code), body.code);
    throw new AssistUnavailableError(String(body.detail || 'The Studio companion is not available.'));
  }
  return body as T;
}

export const studioApi = {
  connect: negotiateVoiceboxCapabilities,
  capabilities: () => serverAdapter?.capabilities || null,
  backendStatus: () => controlRequest<BackendControlState>('/status'),
  startBackend: () => controlRequest<BackendControlState>('/start', { method: 'POST' }),
  restartBackend: () => controlRequest<BackendControlState>('/restart', { method: 'POST' }),
  health: () => request<Record<string, unknown>>('/health'),
  runtime: () => activeCapabilities().features.runtime_metrics
    ? request<RuntimeMetrics>('/health/runtime')
    : Promise.resolve(null),
  profiles: () => request<Profile[]>('/profiles'),
  modelStatus: () => request<{ models: ModelStatus[] }>('/models/status'),
  stats: () => request<Stats>('/history/stats'),
  active: () => request<ActiveTasks>('/tasks/active'),
  history: (limit = 40, offset = 0) =>
    request<{ items: Generation[]; total: number }>(`/history?limit=${limit}&offset=${offset}`),
  generation: (id: string) => request<Generation>(`/history/${id}`),
  recentBatches: (limit = 50) => activeCapabilities().features.tensor_batch
    ? request<{ items: BatchSummary[] }>(`/generate/qwen-batches/recent?limit=${limit}`)
    : Promise.resolve({ items: [] }),
  batch: (id: string) => request<{ batch_id: string; items: Generation[] }>(`/generate/qwen-batch/${id}`),
  generate: async (payload: {
    profile_id: string;
    text: string;
    language: string;
    seed: number;
    optimization_mode: string;
    max_chunk_chars: number;
    crossfade_ms: number;
    normalize: boolean;
    engine?: StudioVoiceEngine;
    model_size?: QwenModelSize;
    instruct?: string;
  }) => {
    requireFeature('singleGeneration', 'This Voicebox server does not expose the core generation contract.');
    const engine = payload.engine || 'qwen';
    const allowedModes = activeCapabilities().features.research_modes;
    const optimizationMode = allowedModes.includes(payload.optimization_mode as VoiceboxResearchMode)
      ? payload.optimization_mode
      : 'upstream';
    const commonPayload = {
      profile_id: payload.profile_id, text: payload.text, language: payload.language, seed: payload.seed,
      max_chunk_chars: payload.max_chunk_chars, crossfade_ms: payload.crossfade_ms,
      normalize: payload.normalize, engine,
      ...(engine === 'qwen' || engine === 'qwen_custom_voice' ? { model_size: payload.model_size || '1.7B' } : {}),
      ...(engine === 'qwen_custom_voice' && payload.instruct?.trim() ? { instruct: payload.instruct.trim() } : {}),
    };
    const requestPayload = serverAdapter?.kind === 'enhanced'
      ? { ...commonPayload, ...(engine === 'qwen' ? { optimization_mode: optimizationMode } : {}) }
      : commonPayload;
    return request<Generation>('/generate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(requestPayload),
    });
  },
  generateBatch: async (
    items: Array<{ profile_id: string; text: string; language: string; seed: number; instruct?: string }>,
    options: { batchSize: number; mode: string; source: string; sortByLength?: boolean; engine?: 'qwen' | 'qwen_custom_voice' },
  ) => {
    const engine = options.engine || 'qwen';
    if (activeCapabilities().features.tensor_batch) {
      return request<{ batch_id: string; batch_size: number; generations: Generation[] }>('/generate/qwen-batch', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          items,
          ...(engine !== 'qwen' ? { engine } : {}),
          batch_size: options.batchSize,
          model_size: '1.7B',
          optimization_mode: options.mode,
          normalize: true,
          sort_by_length: options.sortByLength ?? true,
          source: options.source,
        }),
      });
    }
    const generations: Generation[] = [];
    for (const item of items) {
      generations.push(await studioApi.generate({
        ...item,
        optimization_mode: 'upstream',
        max_chunk_chars: 5000,
        crossfade_ms: 0,
        normalize: true,
        engine,
        ...(item.instruct ? { instruct: item.instruct } : {}),
      }));
    }
    return { batch_id: `baseline-${crypto.randomUUID()}`, batch_size: 1, generations };
  },
  cancelBatch: async (batchId: string, generationIds: string[]) => {
    if (!activeCapabilities().features.tensor_batch) {
      await Promise.all(generationIds.map((id) => studioApi.cancelGeneration(id)));
      return { message: 'Baseline generation cancellations requested' };
    }
    return request<{ message: string }>(`/generate/qwen-batch/${batchId}/cancel`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ generation_ids: generationIds }),
    });
  },
  retry: (id: string) => request<Generation>(`/generate/${id}/retry`, { method: 'POST' }),
  regenerate: (id: string) => request<Generation>(`/generate/${id}/regenerate`, { method: 'POST' }),
  cancelGeneration: (id: string) => request<{ message: string }>(`/generate/${id}/cancel`, { method: 'POST' }),
  flag: (id: string) => {
    requireFeature('outputFlagging', 'Research output flagging requires Voicebox enhanced.');
    return request<{ message: string }>(`/generate/${id}/flag`, { method: 'POST' });
  },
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
        default_engine: profile.default_engine || profile.preset_engine || ((profile.voice_type || 'cloned') === 'cloned' ? 'qwen' : undefined),
        personality: profile.personality || null,
      }),
    }),
  updateSampleText: (sampleId: string, referenceText: string) =>
    request<ProfileSample>(`/profiles/samples/${sampleId}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ reference_text: referenceText }),
    }),
  replaceSampleAudio: async (sampleId: string, file: File) => {
    requireFeature('sampleMaintenance', 'Sample audio replacement requires Voicebox enhanced.');
    const body = new FormData();
    body.append('file', file);
    return request<ProfileSample>(`/profiles/samples/${sampleId}/audio`, { method: 'PUT', body });
  },
  convertSampleToMono: (sampleId: string) => {
    requireFeature('sampleMaintenance', 'Sample conversion requires Voicebox enhanced.');
    return request<{ sample: ProfileSample; changed: boolean }>(`/profiles/samples/${sampleId}/mono`, { method: 'POST' });
  },
  deleteSample: (sampleId: string) =>
    request<{ message: string }>(`/profiles/samples/${sampleId}`, { method: 'DELETE' }),
  deleteProfile: (profileId: string) =>
    request<{ message: string }>(`/profiles/${profileId}`, { method: 'DELETE' }),
  deleteGeneration: (generationId: string) =>
    request<{ message: string }>(`/history/${generationId}`, { method: 'DELETE' }),
  profileHistory: (profileId: string, limit = 80) =>
    request<{ items: Generation[]; total: number }>(`/history?profile_id=${encodeURIComponent(profileId)}&limit=${limit}`),
  downloadModel: (modelName: string) =>
    request<{ message: string }>('/models/download', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ model_name: modelName }),
    }),
  /** A designed profile holds one brief and its takes (a draft, not a voice). */
  createDesignDraft: (name: string, language: string, brief: string) =>
    request<Profile>('/profiles', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        name, language, voice_type: 'designed', design_prompt: brief,
        default_engine: DESIGN_ENGINE, description: 'Voice design draft (Studio).',
      }),
    }),
  updateDesignBrief: (profile: Profile, brief: string, language: string) =>
    request<Profile>(`/profiles/${profile.id}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        name: profile.name, language, description: profile.description || null,
        voice_type: 'designed', design_prompt: brief, default_engine: DESIGN_ENGINE,
        personality: profile.personality || null,
      }),
    }),
  /**
   * Queue N VoiceDesign takes. Enhanced servers render them as ONE tensor
   * batch (shared seed, one model pass); baseline servers queue serial
   * /generate calls with distinct seeds. Every take records the exact brief.
   */
  designTakes: async (payload: {
    profileId: string; text: string; language: string; brief: string;
    count: number; seed: number; mode: VoiceboxResearchMode;
  }) => {
    const count = Math.max(1, Math.min(4, Math.round(payload.count)));
    return studioApi.designIdeaTakes({
      profileId: payload.profileId, language: payload.language, seed: payload.seed, mode: payload.mode,
      takes: Array.from({ length: count }, () => ({ instruct: payload.brief, text: payload.text })),
    });
  },
  /**
   * One design round where every take may carry its own description and
   * script (voice ideas). Rendered as one tensor batch when available.
   */
  designIdeaTakes: async (payload: {
    profileId: string; language: string; seed: number; mode: VoiceboxResearchMode;
    takes: Array<{ instruct: string; text: string }>;
  }) => {
    requireFeature('singleGeneration', 'This Voicebox server does not expose the core generation contract.');
    const features = activeCapabilities().features;
    const takes = payload.takes.slice(0, 4);
    const count = takes.length;
    if (!count) throw new Error('Nothing to design.');
    if (features.tensor_batch) {
      const mode = features.research_modes.includes(payload.mode) ? payload.mode : 'upstream';
      return request<{ batch_id: string; batch_size: number; generations: Generation[] }>('/generate/qwen-batch', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          engine: DESIGN_ENGINE,
          batch_size: count <= 1 ? 1 : count <= 2 ? 2 : 4,
          optimization_mode: mode,
          normalize: true,
          sort_by_length: false,
          source: 'studio_voice_design',
          items: takes.map((take) => ({
            profile_id: payload.profileId, text: take.text, language: payload.language,
            seed: payload.seed, instruct: take.instruct,
          })),
        }),
      });
    }
    const generations: Generation[] = [];
    for (const [index, take] of takes.entries()) {
      generations.push(await request<Generation>('/generate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          profile_id: payload.profileId, text: take.text, language: payload.language,
          seed: payload.seed + index, engine: DESIGN_ENGINE, instruct: take.instruct,
          max_chunk_chars: 5000, crossfade_ms: 0, normalize: true,
        }),
      }));
    }
    return { batch_id: null, batch_size: 1, generations };
  },
  /**
   * Directed takes: one voice, one text, several delivery directions, rendered
   * by CustomVoice (cloned profiles become directed clones). One tensor batch
   * when the server supports it.
   */
  directedTakes: async (payload: { profileId: string; language: string; text: string; instructs: string[]; seed: number; modelSize?: QwenModelSize }) => {
    requireFeature('singleGeneration', 'This Voicebox server does not expose the core generation contract.');
    const features = activeCapabilities().features;
    const instructs = payload.instructs.slice(0, 4);
    if (!instructs.length) return { generations: [] as Generation[] };
    if (features.tensor_batch) {
      return request<{ batch_id: string; generations: Generation[] }>('/generate/qwen-batch', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          engine: 'qwen_custom_voice',
          batch_size: instructs.length <= 1 ? 1 : instructs.length <= 2 ? 2 : 4,
          model_size: payload.modelSize || '1.7B',
          optimization_mode: 'upstream',
          normalize: true,
          sort_by_length: false,
          source: 'studio_research',
          items: instructs.map((instruct) => ({
            profile_id: payload.profileId, text: payload.text, language: payload.language, seed: payload.seed, instruct,
          })),
        }),
      });
    }
    const generations: Generation[] = [];
    for (const instruct of instructs) {
      generations.push(await request<Generation>('/generate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          profile_id: payload.profileId, text: payload.text, language: payload.language, seed: payload.seed,
          engine: 'qwen_custom_voice', model_size: payload.modelSize || '1.7B', instruct, max_chunk_chars: 800, crossfade_ms: 50, normalize: true,
        }),
      }));
    }
    return { generations };
  },
  /**
   * "Surprise me": a random persona spark, expanded by the assistant into a
   * description (and optionally a matching script). Persona-only keeps the
   * current script. Without an assistant the spark itself is the description.
   */
  surpriseVoice: async (payload: {
    level: SurpriseLevel; language: string; withScript: boolean; currentScript: string; provider?: AssistProvider;
  }) => {
    const spark = surpriseSpark(payload.level, payload.language);
    const result = await studioApi.voiceIdeas({
      idea: sparkIdea(spark),
      language: payload.language,
      count: 1,
      variation: payload.level === 'absurd' ? 'wild' : 'distinct',
      expressiveness: payload.level === 'grounded' ? 'balanced' : 'bold',
      styles: [],
      target: payload.withScript ? 'both' : 'instruct',
      currentScript: payload.withScript ? '' : payload.currentScript,
    }, payload.provider || 'auto');
    if (result.provider === 'library' || !result.ideas[0]) {
      return { spark, instruct: sparkToInstruct(spark), script: null as string | null, provider: 'spark' as const, model: undefined };
    }
    const idea = result.ideas[0];
    return {
      spark,
      instruct: idea.instruct,
      script: payload.withScript ? idea.script : null,
      provider: result.provider,
      model: result.model,
    };
  },
  /** Three delivery directions that suit a text (assistant + delivery guide). */
  suggestDirections: async (text: string, language: string, voiceHint: string, provider: AssistProvider = 'auto') => {
    const guide = (await studioApi.engineGuide('qwen3-tts-custom-voice-delivery')) || '';
    const prompt = buildDirectionPrompt(text, language, voiceHint, guide);
    const result = await assistRequest<{ text: string; provider: 'chatgpt' | 'local'; model?: string }>('/assist/complete', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ instructions: prompt.system, input: prompt.prompt, provider, max_tokens: 600, purpose: 'delivery-directions' }),
    });
    const directions = parseDirections(result.text);
    if (!directions.length) throw new Error('The assistant did not return usable directions. Try again or pick a preset.');
    return { directions, provider: result.provider, model: result.model };
  },
  /**
   * Voice Lab takes: one tensor batch whose rows may carry a voice recipe
   * (``speaker``). VoiceDesign rows use the recipe as an identity anchor,
   * CustomVoice/Hybrid rows speak with it (ADR-0007).
   */
  labTakes: (payload: { engine: LabEngine; items: LabBatchItem[]; seed: number }) => {
    requireFeature('tensorBatch', 'Voice Lab needs a server with tensor batches.');
    const items = payload.items.slice(0, 4);
    return request<{ batch_id: string; batch_size: number; generations: Generation[] }>('/generate/qwen-batch', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        engine: payload.engine,
        batch_size: items.length <= 1 ? 1 : items.length <= 2 ? 2 : 4,
        model_size: '1.7B',
        optimization_mode: 'upstream',
        normalize: true,
        sort_by_length: false,
        source: 'studio_voice_lab',
        items: items.map((item) => ({ ...item, seed: payload.seed })),
      }),
    });
  },
  speakerSpace: () => request<SpeakerSpaceStatus>('/voices/space'),
  rebuildSpeakerSpace: () => request<SpeakerSpaceStatus & { seconds?: number }>('/voices/space/rebuild', { method: 'POST' }),
  voiceAnalysis: (generationId: string) => request<VoiceAnalysis>(`/voices/analysis/${encodeURIComponent(generationId)}`),
  /** One assistant call with Studio-owned instructions (ChatGPT preferred, local fallback). */
  assistComplete: async (payload: { system: string; input: string; purpose: string; maxTokens?: number; provider?: AssistProvider }) => {
    return assistRequest<{ text: string; provider: 'chatgpt' | 'local'; model?: string }>('/assist/complete', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        instructions: payload.system, input: payload.input, provider: payload.provider || 'auto',
        max_tokens: payload.maxTokens || 1400, local_model_size: '1.7B', purpose: payload.purpose,
      }),
    });
  },
  /** Model knowledge pack (ADR-0006); null when the server has none (stock server). */
  engineGuide: async (guideId: string): Promise<string | null> => {
    const cached = guideCache.get(guideId);
    if (cached !== undefined) return cached;
    let body: string | null = null;
    try {
      body = (await request<{ body: string }>(`/engines/guides/${encodeURIComponent(guideId)}`)).body || null;
    } catch {
      body = null;
    }
    guideCache.set(guideId, body);
    return body;
  },
  /**
   * Paired VoiceDesign description + audition script ideas. ChatGPT (or the
   * local model) writes them with the engine guide as context; the curated
   * library answers when no assistant is available or the output is unusable.
   */
  voiceIdeas: async (request_: VoiceIdeaRequest, provider: AssistProvider = 'auto'): Promise<VoiceIdeasResult> => {
    const guide = (await studioApi.engineGuide('qwen3-tts-voice-design')) || '';
    const prompt = buildVoiceIdeasPrompt(request_, guide);
    let raw: { text: string; provider: 'chatgpt' | 'local'; model?: string } | null = null;
    let failure: string | null = null;
    try {
      raw = await assistRequest('/assist/complete', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          instructions: prompt.system, input: prompt.prompt, provider,
          max_tokens: 1400, local_model_size: '1.7B', purpose: 'voice-ideas',
        }),
      });
    } catch (error) {
      if (provider === 'chatgpt' && !(error instanceof AssistUnavailableError)) throw error;
      failure = error instanceof Error ? error.message : 'The assistant is unavailable.';
    }
    const parsed = raw ? parseVoiceIdeas(raw.text) : [];
    if (parsed.length) {
      return { ideas: finalizeIdeas(parsed, request_), provider: raw!.provider, model: raw!.model };
    }
    libraryRotation += Math.max(1, request_.count);
    return {
      ideas: finalizeIdeas(libraryIdeas(request_, libraryRotation), request_),
      provider: 'library',
      notice: failure || (raw ? 'The assistant answer could not be used; showing curated ideas instead.' : null),
    };
  },
  /** Whisper transcript of a finished generation (used to verify a take before keeping it). */
  transcribeGeneration: async (generationId: string, language: string, model = 'small') => {
    const audio = await fetch(`${API}/audio/${generationId}`);
    if (!audio.ok) throw new Error('The take audio could not be loaded for verification.');
    const body = new FormData();
    body.append('file', new File([await audio.blob()], 'take.wav', { type: 'audio/wav' }));
    body.append('language', language);
    body.append('model', model);
    return request<{ text: string; duration: number }>('/transcribe', { method: 'POST', body });
  },
  /** Keep a take: its exact audio + text become a reusable cloned voice. */
  saveTakeAsVoice: (payload: { generationId: string; name: string; description?: string; language?: string }) => {
    requireFeature('profileFromGeneration', 'Saving a take as a voice requires a server with /profiles/from-generation.');
    return request<Profile>('/profiles/from-generation', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        generation_id: payload.generationId, name: payload.name,
        description: payload.description || null, language: payload.language || null,
      }),
    });
  },
  /** Rewrite a rough idea into a precise brief with the server's LOCAL LLM. */
  /** Studio assistant status (companion only; null under plain Vite). */
  assistStatus: async (): Promise<AssistStatus | null> => {
    try {
      return await assistRequest<AssistStatus>('/assist/status');
    } catch (error) {
      if (error instanceof AssistUnavailableError) return null;
      throw error;
    }
  },
  assistSignIn: () => assistRequest<{ authorize_url: string; opened: boolean }>('/assist/chatgpt/sign-in', { method: 'POST' }),
  assistSignOut: () => assistRequest<AssistStatus>('/assist/chatgpt/sign-out', { method: 'POST' }),
  /**
   * One function, two execution paths: the companion runs ChatGPT (preferred
   * when connected) or the server's local LLM. Without a companion (plain
   * Vite) only the local path exists and is called directly.
   */
  refineBrief: async (brief: string, language: string, provider: AssistProvider = 'auto'): Promise<AssistResult> => {
    const request_ = buildBriefRefinementRequest(brief, language);
    let result: { text: string; provider: 'chatgpt' | 'local'; model?: string };
    try {
      result = await assistRequest('/assist/complete', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          instructions: request_.system, input: request_.prompt, provider,
          max_tokens: request_.max_tokens, local_model_size: request_.model_size, purpose: 'voice-design-brief',
        }),
      });
    } catch (error) {
      if (!(error instanceof AssistUnavailableError) || provider === 'chatgpt') throw error;
      const local = await request<{ text?: string; downloading?: boolean; message?: string }>('/llm/generate', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(request_),
      });
      if (local.downloading || !local.text) throw new Error(local.message || 'The local language model is not ready yet.');
      result = { text: local.text, provider: 'local', model: 'qwen3-1.7B' };
    }
    const text = sanitizeRefinedBrief(result.text);
    if (!text) throw new Error('The assistant returned an empty description.');
    return { text, provider: result.provider, model: result.model };
  },
  podcastJob: async (batchId: string) => {
    requireFeature('podcastDurable', 'Durable Podcast jobs require Voicebox enhanced.');
    return podcastJobFromApi(await request<any>(`/studio/podcast/jobs/${batchId}`));
  },
  renamePodcastJob: async (batchId: string, title: string) => {
    requireFeature('podcastDurable', 'Podcast renaming requires Voicebox enhanced.');
    return podcastJobFromApi(await request<any>(`/studio/podcast/jobs/${batchId}/title`, {
      method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ title }),
    }));
  },
  savePodcastJob: async (draft: PodcastDraft) => {
    requireFeature('podcastDurable', 'Durable Podcast jobs require Voicebox enhanced.');
    if (!draft.batchId) throw new Error('Podcast batch id is missing.');
    const payload = await request<any>(`/studio/podcast/jobs/${draft.batchId}`, {
      method: 'PUT', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        schema_version: 1,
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
  rerenderPodcastRow: (batchId: string, row: { order: number; profileId: string; speaker: string; text: string; language: string; pauseMs: number }) => {
    requireFeature('podcastDurable', 'Replacement takes require Voicebox enhanced.');
    return request<Generation>(`/studio/podcast/jobs/${batchId}/rows/${row.order}/rerender`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ profile_id: row.profileId, speaker: row.speaker, text: row.text, language: row.language, pause_ms: row.pauseMs }),
    });
  },
  openPodcastDirectory: (batchId: string) => {
    requireFeature('podcastDurable', 'Podcast export directories require Voicebox enhanced.');
    return request<{ path: string }>(`/studio/podcast/jobs/${batchId}/open-directory`, { method: 'POST' });
  },
  openGenerationDirectory: (generationId: string) => {
    requireFeature('generationExports', 'Local output folders require Voicebox enhanced.');
    return request<{ path: string }>(`/studio/generations/${generationId}/open-directory`, { method: 'POST' });
  },
  podcastExport: async (draft: Pick<PodcastDraft, 'jobId' | 'batchId' | 'title' | 'preparedRows' | 'mixSettings'>) => {
    requireFeature('podcastDurable', 'Podcast remix and export require Voicebox enhanced.');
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

/**
 * Studio Lab store (companion): Voice Lab sessions, experiments, listening
 * feedback and method evidence. Plain files under data/studio-lab (ADR-0007).
 */
async function labRequest<T>(path: string, options?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/studio-control/lab${path}`, options);
  } catch {
    throw new AssistUnavailableError('The Studio companion is not running (start Studio with python tools/studio/app.py).');
  }
  const raw = await response.text();
  let body: any = null;
  try { body = JSON.parse(raw); } catch { /* not a companion response */ }
  if (!response.ok || !body) {
    const detail = body?.detail || (response.status === 404 && !body ? 'The Studio companion is not running or too old for the Lab.' : raw || response.statusText);
    throw new ApiError(String(detail), response.status);
  }
  return body as T;
}

const jsonInit = (method: string, payload: unknown): RequestInit => ({
  method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload),
});

export const labStore = {
  /** 404 here means the running companion predates the Lab (the page hot-reloads, the companion does not). */
  version: () => labRequest<{ lab_store: number; features: string[]; root: string }>('/version'),
  overview: () => labRequest<{ root: string; experiments: ExperimentSummary[]; sessions: Array<Pick<LabSession, 'id' | 'title' | 'idea' | 'language' | 'updated_at'> & { takes: number; rounds: number; kept: number }> }>('/overview'),
  experiment: (id: string) => labRequest<ExperimentDetail>(`/experiments/${encodeURIComponent(id)}`),
  createExperiment: (manifest: ExperimentManifest) => labRequest<ExperimentDetail>('/experiments', jsonInit('POST', manifest)),
  feedback: (id: string, events: Array<Partial<FeedbackEvent> & { kind: FeedbackEvent['kind']; context?: Record<string, unknown> }>) =>
    labRequest<{ events: FeedbackEvent[] }>(`/experiments/${encodeURIComponent(id)}/feedback`, jsonInit('POST', { events })),
  evidence: () => labRequest<{ methods: Record<string, MethodEvidence> }>('/evidence'),
  sessions: () => labRequest<{ sessions: Array<{ id: string; title: string; idea?: string; updated_at?: string; takes: number; rounds: number; kept: number; draft_profile_id?: string | null }> }>('/sessions'),
  session: (id: string) => labRequest<LabSession>(`/sessions/${encodeURIComponent(id)}`),
  saveSession: (session: LabSession) => labRequest<LabSession>(`/sessions/${encodeURIComponent(session.id)}`, jsonInit('PUT', session)),
  deleteSession: (id: string) => labRequest<{ deleted: string }>(`/sessions/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  reportUrl: (id: string) => `/studio-control/lab/experiments/${encodeURIComponent(id)}/report`,
};

export const audioUrl = (generationId: string) => `${API}/audio/${generationId}`;
export const generationMp3Url = (generationId: string, bitrateKbps = 192) =>
  `${API}/studio/generations/${generationId}/export-mp3?bitrate_kbps=${bitrateKbps}`;
export const sampleAudioUrl = (sampleId: string) => `${API}/profiles/samples/${sampleId}/audio`;
