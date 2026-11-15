export type Profile = {
  id: string;
  name: string;
  language: string;
  voice_type?: string;
  preset_engine?: string | null;
  preset_voice_id?: string | null;
  personality?: string | null;
  sample_count?: number;
  description?: string | null;
  default_engine?: string | null;
  generation_count?: number;
  design_prompt?: string | null;
  origin?: ProfileOrigin | null;
};

/** Provenance of a voice promoted from a generation (e.g. a VoiceDesign take). */
export type ProfileOrigin = {
  schema_version?: number;
  kind: 'voice_design' | 'generation' | string;
  source_generation_id?: string;
  source_profile_id?: string;
  source_profile_name?: string | null;
  engine?: string;
  model_size?: string | null;
  instruct?: string | null;
  seed?: number | null;
  language?: string;
  text?: string;
  duration_seconds?: number | null;
  original_audio?: string;
  sample_id?: string;
  created_at?: string;
};

export type ProfileSample = {
  id: string;
  profile_id: string;
  audio_path: string;
  reference_text: string;
  sample_rate?: number | null;
  channels?: number | null;
  duration_seconds?: number | null;
};

export type Performance = {
  acoustic_frames?: number | null;
  inference_ms_per_frame?: number | null;
  inference_rtf?: number | null;
  total_rtf?: number | null;
  inference_seconds?: number | null;
  total_seconds?: number | null;
  audio_duration_seconds?: number | null;
  batch_inference_ms_per_frame?: number | null;
  batch_inference_seconds?: number | null;
  batch_rows?: number | null;
  batch_requested_size?: number | null;
  batch_group_index?: number | null;
  batch_id?: string | null;
};

export type Generation = {
  id: string;
  profile_id: string;
  profile_name?: string;
  text: string;
  language: string;
  audio_path?: string | null;
  duration?: number | null;
  seed?: number | null;
  instruct?: string | null;
  engine?: string | null;
  model_size?: string | null;
  optimization_mode?: string | null;
  optimization_selected?: string | null;
  runtime_events?: string[];
  performance?: Performance | null;
  /** Speaker conditioning of vector-rendered takes (voice recipe + trace; the raw vector stays server-side). */
  conditioning?: GenerationConditioning | null;
  batch_id?: string | null;
  batch_index?: number | null;
  source?: string;
  status: string;
  error?: string | null;
  created_at: string;
};

export type GenerationConditioning = {
  schema_version?: number;
  kind?: string;
  engine?: string;
  status?: string;
  recipe?: Record<string, unknown>;
  resolved?: { sources?: Array<{ kind: string; ref: string; weight: number; via: string }>; moves?: Record<string, number>; gender_score?: number; sample?: Record<string, unknown> };
  vector?: { dim?: number; norm?: number; sha1?: string };
};

export type VoiceAnalysis = {
  generation_id: string;
  label: string;
  gender?: { score: number; side: 'f' | 'm'; described: 'f' | 'm' | null; confidence: 'low' | 'normal'; flip_suspected: boolean };
  identity?: Array<{ to: string; label: string; similarity: number }>;
  space?: { available: boolean; vectors?: number };
};

export type SpeakerSpaceStatus = {
  available: boolean;
  vectors: number;
  axes: string[];
  counts: Record<string, number>;
  built_at?: string;
  building?: boolean;
  last_error?: string | null;
  min_vectors?: number;
};

export type RuntimeMetrics = {
  backend?: string | null;
  device?: string | null;
  device_name?: string | null;
  model_loaded?: boolean;
  torch_version?: string | null;
  hip_version?: string | null;
  allocated_vram_bytes?: number | null;
  reserved_vram_bytes?: number | null;
  total_vram_bytes?: number | null;
  gpu_utilization_percent?: number | null;
  gpu_utilization_reason?: string | null;
};

export type ModelStatus = {
  model_name: string;
  display_name: string;
  hf_repo_id?: string | null;
  downloaded: boolean;
  downloading: boolean;
  loaded: boolean;
  size_mb?: number | null;
};

export type Stats = {
  total_generations: number;
  total_duration_seconds: number;
  generations_by_profile: Record<string, number>;
};

export type ActiveTasks = {
  downloads: Array<{ model_name: string; status: string; progress?: number | null }>;
  generations: Array<{
    task_id: string;
    profile_id: string;
    text_preview: string;
    started_at: string;
  }>;
};

export type BatchSummary = {
  batch_id: string;
  source: string;
  created_at: string;
  total: number;
  completed: number;
  failed: number;
  active: number;
  preview?: string | null;
  total_audio_duration_seconds?: number;
  inference_seconds?: number;
  inference_rtf?: number | null;
  optimization_modes?: string[];
  profile_ids?: string[];
};

export type HistoryJobKind = 'podcast' | 'batch' | 'clip';
export type HistoryJobStatus = 'active' | 'attention' | 'complete';

export type HistoryJobSummary = {
  id: string;
  kind: HistoryJobKind;
  batch_id?: string | null;
  primary_generation_id: string;
  title: string;
  preview: string;
  source: string;
  profile_names: string[];
  created_at: string;
  updated_at: string;
  total: number;
  completed: number;
  failed: number;
  active: number;
  status: HistoryJobStatus;
  duration_seconds: number;
  inference_seconds: number;
  inference_rtf?: number | null;
};

export type BackendControlState = {
  healthy: boolean;
  managed: boolean;
  process_running: boolean;
  description?: string | null;
  message: string;
  log_path?: string | null;
};

export type ScriptRow = {
  sourceOrder: number;
  speaker: string;
  text: string;
  language: string;
  pauseMs: number;
};

export type PodcastMixSettings = {
  preset: 'off' | 'normal' | 'dynamic' | 'advanced';
  curve: 'equal_power' | 'linear' | 's_curve';
  defaultCrossfadeMs: number;
  shortLineChars: number;
  shortCrossfadeMs: number;
  longLineChars: number;
  longCrossfadeMs: number;
  cutoffFadeMs: number;
  includeMp3: boolean;
  mp3BitrateKbps: 128 | 192 | 256 | 320;
};

export type PreparedPodcastRow = ScriptRow & {
  order: number;
  profileId: string;
  generationId?: string;
  status?: string;
  error?: string | null;
  performance?: Performance | null;
  duration?: number | null;
};

export type SpeakerMapping = {
  speaker: string;
  profileId: string;
  defaultLanguage: string;
};

export type PodcastDraft = {
  step: number;
  episodeId?: string;
  importedScriptId?: string;
  title: string;
  topic: string;
  targetLength: string;
  tone: string;
  formatPreset?: string;
  formatBrief?: string;
  seriesId?: string;
  seriesName?: string;
  promptSpeakers: Array<{ name: string; role: string }>;
  scriptText: string;
  scriptRows: ScriptRow[];
  mappings: SpeakerMapping[];
  batchSize: number;
  mode: 'upstream' | 'graph';
  mixSettings?: PodcastMixSettings;
  jobId?: string;
  batchId?: string;
  preparedRows: PreparedPodcastRow[];
};

export type PodcastJob = {
  schemaVersion: 1;
  kind: 'durable-job-snapshot';
  id: string;
  batchId: string;
  jobId: string;
  title: string;
  batchSize: number;
  mode: 'upstream' | 'graph';
  mixSettings: PodcastMixSettings;
  rows: Array<PreparedPodcastRow & { previousGenerationIds: string[] }>;
  createdAt: string;
  updatedAt: string;
  inferred: boolean;
  exports: Array<{ createdAt: string; revision: string; artifactName: string }>;
};

export type PodcastJobDetail = {
  job: PodcastJob;
  generations: Generation[];
  hasExports: boolean;
  exportDirectory: string;
};
