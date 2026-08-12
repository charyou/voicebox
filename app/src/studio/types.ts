export type Profile = {
  id: string;
  name: string;
  language: string;
  voice_type?: string;
  sample_count?: number;
  description?: string | null;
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
  engine?: string | null;
  optimization_mode?: string | null;
  optimization_selected?: string | null;
  runtime_events?: string[];
  performance?: Performance | null;
  batch_id?: string | null;
  batch_index?: number | null;
  status: string;
  error?: string | null;
  created_at: string;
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

export type PreparedPodcastRow = ScriptRow & {
  order: number;
  profileId: string;
  generationId?: string;
  status?: string;
  error?: string | null;
};

export type SpeakerMapping = {
  speaker: string;
  profileId: string;
  defaultLanguage: string;
};

export type PodcastDraft = {
  step: number;
  title: string;
  topic: string;
  targetLength: string;
  tone: string;
  promptSpeakers: Array<{ name: string; role: string }>;
  scriptText: string;
  scriptRows: ScriptRow[];
  mappings: SpeakerMapping[];
  batchSize: number;
  mode: 'upstream' | 'graph';
  jobId?: string;
  batchId?: string;
  preparedRows: PreparedPodcastRow[];
};
