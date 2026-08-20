import { z } from 'zod';
import type { PodcastMixSettings, PreparedPodcastRow, ScriptRow } from './types';

export const PODCAST_SCHEMA_VERSION = 1 as const;
export const PODCAST_SCRIPT_OUTPUT_FORMAT = {
  mediaType: 'text/csv',
  columns: ['order', 'speaker', 'text', 'pause_ms', 'language'],
  maxTurnCharacters: 800,
} as const;

const StableId = z.string().regex(/^[A-Za-z0-9][A-Za-z0-9._:-]{0,119}$/, 'Use a stable portable ID.');
const NonEmpty = z.string().trim().min(1);
const EditorialSpeaker = z.object({ id: StableId, name: NonEmpty.max(120), role: NonEmpty.max(500) }).strict();
const ContextReference = z.object({
  id: StableId,
  label: NonEmpty.max(200),
  reference: NonEmpty.max(2000),
  approved: z.literal(true),
}).strict();
const OutputFormat = z.object({
  mediaType: z.literal('text/csv'),
  columns: z.tuple([
    z.literal('order'), z.literal('speaker'), z.literal('text'), z.literal('pause_ms'), z.literal('language'),
  ]),
  maxTurnCharacters: z.literal(800),
}).strict();

export const FormatPresetSchema = z.object({
  schemaVersion: z.literal(PODCAST_SCHEMA_VERSION),
  kind: z.literal('format-preset'),
  id: StableId,
  name: NonEmpty.max(160),
  brief: NonEmpty.max(5000),
  recurringStructure: z.array(NonEmpty.max(1000)).min(1),
  pacingRules: z.array(NonEmpty.max(1000)).min(1),
  outputFormat: OutputFormat,
}).strict();

export const SeriesBibleSchema = z.object({
  schemaVersion: z.literal(PODCAST_SCHEMA_VERSION),
  kind: z.literal('series-bible'),
  id: StableId,
  formatPresetId: StableId.optional(),
  name: NonEmpty.max(160),
  oneSentencePromise: NonEmpty.max(1000),
  worldbuilding: z.array(NonEmpty.max(2000)),
  hosts: z.array(EditorialSpeaker).min(1),
  tone: NonEmpty.max(2000),
  rules: z.array(NonEmpty.max(2000)),
  continuity: z.array(NonEmpty.max(2000)),
}).strict();

export const GuestDossierSchema = z.object({
  schemaVersion: z.literal(PODCAST_SCHEMA_VERSION),
  kind: z.literal('guest-dossier'),
  id: StableId,
  name: NonEmpty.max(120),
  editorialIdentity: NonEmpty.max(2000),
  expertise: z.array(NonEmpty.max(1000)),
  worldview: NonEmpty.max(2000),
  boundaries: z.array(NonEmpty.max(1000)),
  speakingTraits: z.array(NonEmpty.max(1000)),
}).strict();

export const TopicModeSchema = z.enum(['fixed', 'guided', 'exploratory']);
export type TopicMode = z.infer<typeof TopicModeSchema>;

export const EpisodeBriefSchema = z.object({
  schemaVersion: z.literal(PODCAST_SCHEMA_VERSION),
  kind: z.literal('episode-brief'),
  id: StableId,
  seriesBibleId: StableId,
  title: NonEmpty.max(200),
  goal: NonEmpty.max(3000),
  topicMode: TopicModeSchema,
  topicGuidance: NonEmpty.max(5000),
  topicSelection: z.object({
    status: z.enum(['pending', 'selected']),
    selectedTopic: z.string().trim().min(1).max(2000).nullable(),
  }).strict(),
  requiredFacts: z.array(NonEmpty.max(2000)),
  guestDossierIds: z.array(StableId),
  language: NonEmpty.max(12),
  targetLength: NonEmpty.max(120),
  approvedContextReferences: z.array(ContextReference),
  continuityNotes: z.array(NonEmpty.max(2000)),
}).strict().superRefine((brief, context) => {
  const selected = brief.topicSelection.status === 'selected' && Boolean(brief.topicSelection.selectedTopic);
  if (brief.topicMode === 'fixed' && !selected) {
    context.addIssue({ code: z.ZodIssueCode.custom, path: ['topicSelection'], message: 'Fixed topics must already be selected.' });
  }
  if (brief.topicSelection.status === 'pending' && brief.topicSelection.selectedTopic !== null) {
    context.addIssue({ code: z.ZodIssueCode.custom, path: ['topicSelection'], message: 'Pending topic selection cannot contain a selected topic.' });
  }
});

export const WriterHandoffSchema = z.object({
  schemaVersion: z.literal(PODCAST_SCHEMA_VERSION),
  kind: z.literal('writer-handoff'),
  id: StableId,
  seriesBible: SeriesBibleSchema,
  episodeBrief: EpisodeBriefSchema,
  guests: z.array(GuestDossierSchema),
  continuity: z.array(NonEmpty.max(2000)),
  approvedContextReferences: z.array(ContextReference),
  outputFormat: OutputFormat,
}).strict();

const ScriptRowSchema = z.object({
  sourceOrder: z.number().int().positive(),
  speaker: NonEmpty.max(120),
  text: NonEmpty.max(5000),
  language: z.string().trim().max(12),
  pauseMs: z.number().int().min(-5000).max(5000),
}).strict();

export const ImportedScriptSchema = z.object({
  schemaVersion: z.literal(PODCAST_SCHEMA_VERSION),
  kind: z.literal('imported-script'),
  id: StableId,
  episodeId: StableId,
  sourceFormat: z.enum(['csv', 'speaker-labelled']),
  rows: z.array(ScriptRowSchema).min(1).max(500),
}).strict().superRefine((script, context) => {
  script.rows.forEach((row, index) => {
    if (row.sourceOrder !== index + 1) {
      context.addIssue({ code: z.ZodIssueCode.custom, path: ['rows', index, 'sourceOrder'], message: 'Script order must be contiguous from 1.' });
    }
  });
});

const ProductionCastEntry = z.object({
  speaker: NonEmpty.max(120),
  profileId: StableId,
  defaultLanguage: NonEmpty.max(12),
}).strict();
const PreparedRowSchema = ScriptRowSchema.extend({
  order: z.number().int().positive(),
  profileId: StableId,
  generationId: StableId.optional(),
  status: z.string().optional(),
  error: z.string().nullable().optional(),
}).passthrough();
const MixSettingsSchema = z.object({
  preset: z.enum(['off', 'normal', 'dynamic', 'advanced']),
  curve: z.enum(['equal_power', 'linear', 's_curve']),
  defaultCrossfadeMs: z.number().int().min(0).max(1000),
  shortLineChars: z.number().int().min(1).max(800),
  shortCrossfadeMs: z.number().int().min(0).max(1000),
  longLineChars: z.number().int().min(1).max(2000),
  longCrossfadeMs: z.number().int().min(0).max(1000),
  cutoffFadeMs: z.number().int().min(2).max(500),
  includeMp3: z.boolean(),
  mp3BitrateKbps: z.union([z.literal(128), z.literal(192), z.literal(256), z.literal(320)]),
}).strict();

export const DurableJobSnapshotSchema = z.object({
  schemaVersion: z.literal(PODCAST_SCHEMA_VERSION),
  kind: z.literal('durable-job-snapshot'),
  id: StableId,
  batchId: StableId,
  importedScriptId: StableId,
  productionCast: z.array(ProductionCastEntry).min(1),
  rows: z.array(PreparedRowSchema).min(1).max(1000),
  batchSize: z.union([z.literal(1), z.literal(2), z.literal(4), z.literal(6), z.literal(8)]),
  mode: z.enum(['upstream', 'graph']),
  mixSettings: MixSettingsSchema,
  createdAt: z.string().datetime(),
  updatedAt: z.string().datetime(),
  exports: z.array(z.object({ id: StableId, createdAt: z.string().datetime(), artifactName: NonEmpty.max(255) }).strict()),
}).strict();

export type FormatPreset = z.infer<typeof FormatPresetSchema>;
export type SeriesBible = z.infer<typeof SeriesBibleSchema>;
export type GuestDossier = z.infer<typeof GuestDossierSchema>;
export type EpisodeBrief = z.infer<typeof EpisodeBriefSchema>;
export type WriterHandoff = z.infer<typeof WriterHandoffSchema>;
export type ImportedScript = z.infer<typeof ImportedScriptSchema>;
export type DurableJobSnapshot = z.infer<typeof DurableJobSnapshotSchema>;

const CONTRACT_SCHEMAS = {
  'format-preset': FormatPresetSchema,
  'series-bible': SeriesBibleSchema,
  'guest-dossier': GuestDossierSchema,
  'episode-brief': EpisodeBriefSchema,
  'writer-handoff': WriterHandoffSchema,
  'imported-script': ImportedScriptSchema,
  'durable-job-snapshot': DurableJobSnapshotSchema,
} as const;
export type PodcastContractKind = keyof typeof CONTRACT_SCHEMAS;

function machinePath(value: string): boolean {
  return /^file:\/\//i.test(value) || /^[A-Za-z]:[\\/]/.test(value) || /^\\\\/.test(value) || /^\/(?:Users|home|var|tmp|opt)\//.test(value);
}

function assertPortable(value: unknown, path = 'contract'): void {
  if (typeof value === 'string' && machinePath(value)) throw new Error(`${path} contains a machine-local path.`);
  if (Array.isArray(value)) value.forEach((item, index) => { assertPortable(item, `${path}[${index}]`); });
  else if (value && typeof value === 'object') {
    for (const [key, item] of Object.entries(value)) {
      if (/^(?:profileId|profile_id|localVoiceboxProfileId)$/.test(key)) continue;
      assertPortable(item, `${path}.${key}`);
    }
  }
}

function assertEditoriallyPortable(value: unknown, path = 'handoff'): void {
  if (!value || typeof value !== 'object') return;
  for (const [key, item] of Object.entries(value)) {
    if (/^(?:profileId|profile_id|localVoiceboxProfileId)$/.test(key)) throw new Error(`${path} contains a local Voicebox profile ID.`);
    if (Array.isArray(item)) item.forEach((child, index) => { assertEditoriallyPortable(child, `${path}.${key}[${index}]`); });
    else assertEditoriallyPortable(item, `${path}.${key}`);
  }
}

export function validatePodcastContract(kind: PodcastContractKind, value: unknown): unknown {
  const parsed = CONTRACT_SCHEMAS[kind].parse(value);
  assertPortable(parsed);
  if (kind !== 'durable-job-snapshot') assertEditoriallyPortable(parsed);
  return parsed;
}

export function migratePodcastContract(kind: PodcastContractKind, value: unknown): unknown {
  if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error(`Cannot migrate ${kind}: expected an object.`);
  const candidate = { ...(value as Record<string, unknown>) };
  const version = candidate.schemaVersion ?? candidate.schema_version ?? 0;
  if (version !== 0 && version !== PODCAST_SCHEMA_VERSION) throw new Error(`Unsupported ${kind} schema version ${String(version)}.`);
  delete candidate.schema_version;
  if (kind === 'format-preset' && version === 0) {
    candidate.recurringStructure ??= [candidate.brief];
    candidate.pacingRules ??= ['Vary turn length and preserve explicit handoffs.'];
    candidate.outputFormat ??= PODCAST_SCRIPT_OUTPUT_FORMAT;
  }
  return validatePodcastContract(kind, { ...candidate, schemaVersion: PODCAST_SCHEMA_VERSION, kind });
}

export function requireSelectedTopic(episode: EpisodeBrief): void {
  const selected = episode.topicSelection.status === 'selected' && Boolean(episode.topicSelection.selectedTopic?.trim());
  if ((episode.topicMode === 'guided' || episode.topicMode === 'exploratory') && !selected) {
    throw new Error(`${episode.topicMode} topic mode requires an explicit topic-selection checkpoint before script generation.`);
  }
  if (!selected) throw new Error('A selected topic is required before script generation.');
}

export function createWriterHandoff(input: {
  id: string;
  seriesBible: SeriesBible;
  episodeBrief: EpisodeBrief;
  guests: GuestDossier[];
}): WriterHandoff {
  requireSelectedTopic(input.episodeBrief);
  const guests = new Map(input.guests.map((guest) => [guest.id, guest]));
  for (const guestId of input.episodeBrief.guestDossierIds) {
    if (!guests.has(guestId)) throw new Error(`Guest dossier ${guestId} is missing from the writer handoff.`);
  }
  if (input.episodeBrief.seriesBibleId !== input.seriesBible.id) throw new Error('Episode and series IDs do not match.');
  return validatePodcastContract('writer-handoff', {
    schemaVersion: PODCAST_SCHEMA_VERSION,
    kind: 'writer-handoff',
    id: input.id,
    seriesBible: input.seriesBible,
    episodeBrief: input.episodeBrief,
    guests: input.episodeBrief.guestDossierIds.map((id) => guests.get(id)),
    continuity: [...input.seriesBible.continuity, ...input.episodeBrief.continuityNotes],
    approvedContextReferences: input.episodeBrief.approvedContextReferences,
    outputFormat: PODCAST_SCRIPT_OUTPUT_FORMAT,
  }) as WriterHandoff;
}

export function createImportedScriptContract(input: {
  id: string;
  episodeId: string;
  sourceFormat: 'csv' | 'speaker-labelled';
  rows: ScriptRow[];
}): ImportedScript {
  return validatePodcastContract('imported-script', {
    schemaVersion: PODCAST_SCHEMA_VERSION,
    kind: 'imported-script',
    ...input,
  }) as ImportedScript;
}

export function createDurableJobSnapshot(input: {
  id: string;
  batchId: string;
  importedScriptId: string;
  productionCast: Array<{ speaker: string; profileId: string; defaultLanguage: string }>;
  rows: PreparedPodcastRow[];
  batchSize: 1 | 2 | 4 | 6 | 8;
  mode: 'upstream' | 'graph';
  mixSettings: PodcastMixSettings;
  createdAt: string;
  updatedAt: string;
}): DurableJobSnapshot {
  return validatePodcastContract('durable-job-snapshot', {
    schemaVersion: PODCAST_SCHEMA_VERSION,
    kind: 'durable-job-snapshot',
    ...input,
    exports: [],
  }) as DurableJobSnapshot;
}
