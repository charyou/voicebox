import assert from 'node:assert/strict';
import test from 'node:test';

import {
  negotiateVoiceboxCapabilities,
  reconcilePodcastDraftCapabilities,
  studioApi,
  studioFeatureAvailability,
  voiceboxConnectionLabel,
} from '../src/studio/api.ts';
import {
  createImportedScriptContract,
  createWriterHandoff,
  migratePodcastContract,
  validatePodcastContract,
} from '../src/studio/podcastContracts.ts';
import {
  genericMcpConfig,
  voiceboxMcpEndpoint,
  voiceboxMcpPresets,
} from '../src/studio/mcpConfig.ts';
import { buildStudioHistoryJobs, mergeGenerationHistory } from '../src/studio/history.ts';
import { engineLabel, installedQwenSizes, isClonedVoice, voiceEngine, voiceKindLabel } from '../src/studio/voices.ts';

test('MCP presets follow the configured backend URL and isolate client bindings', () => {
  const endpoint = voiceboxMcpEndpoint('http://127.0.0.1:18888/');
  assert.equal(endpoint, 'http://127.0.0.1:18888/mcp');

  const presets = voiceboxMcpPresets(endpoint);
  assert.deepEqual(presets.map((preset) => preset.id), ['claude-code', 'codex', 'opencode']);
  for (const preset of presets) assert.match(preset.config, /http:\/\/127\.0\.0\.1:18888\/mcp/);
  assert.match(presets[0].config, /X-Voicebox-Client-Id: claude-code/);
  assert.match(presets[1].config, /"X-Voicebox-Client-Id" = "codex"/);
  assert.equal(JSON.parse(presets[2].config).mcp.voicebox.headers['X-Voicebox-Client-Id'], 'opencode');
  assert.equal(JSON.parse(genericMcpConfig(endpoint)).mcpServers.voicebox.url, endpoint);
});

const podcastDraft = (overrides = {}) => ({
  step: 1,
  title: 'Cold start',
  topic: 'Capabilities',
  targetLength: '10 minutes',
  tone: 'Precise',
  promptSpeakers: [],
  scriptText: '',
  scriptRows: [],
  mappings: [],
  batchSize: 4,
  mode: 'graph',
  preparedRows: [],
  ...overrides,
});

const jsonResponse = (value, status = 200) => new Response(JSON.stringify(value), {
  status,
  headers: { 'Content-Type': 'application/json' },
});

const baselineOpenApi = (includeGenerate = true) => ({
  paths: {
    ...(includeGenerate ? { '/generate': { post: {} } } : {}),
    '/generate/{generation_id}/cancel': { post: {} },
    '/profiles': { get: {}, post: {} },
    '/profiles/{profile_id}/samples': { get: {}, post: {} },
    '/history': { get: {} },
    '/tasks/active': { get: {} },
  },
});

const enhancedDocument = {
  schema_version: 1,
  api_contract: 'voicebox-http/1',
  server_version: '0.5.0',
  features: {
    single_generation: true,
    generation_cancel: true,
    profile_samples: true,
    runtime_metrics: true,
    tensor_batch: true,
    podcast_jobs: true,
    generation_exports: true,
    research_modes: ['upstream', 'fast', 'graph'],
    sample_maintenance: true,
    research_output_flagging: true,
    true_audio_streaming: false,
  },
};

test('History reconstructs Studio jobs and preserves their durable IDs without a grouped server route', () => {
  const generation = (id, batchId, text, createdAt, source) => ({
    id,
    profile_id: 'voice-1',
    profile_name: 'Host',
    text,
    language: 'en',
    duration: 2,
    batch_id: batchId,
    source,
    status: 'completed',
    created_at: createdAt,
  });
  const rows = [
    generation('podcast-1', 'job-podcast', 'Opening', '2026-08-23T12:00:00Z'),
    generation('podcast-2', 'job-podcast', 'Answer', '2026-08-23T12:01:00Z'),
    generation('batch-1', 'job-batch', 'Batch row', '2026-08-22T12:00:00Z'),
    generation('clip-1', null, 'One clip', '2026-08-21T12:00:00Z'),
  ];
  const metadata = [
    { batch_id: 'job-podcast', source: 'studio_podcast', created_at: rows[0].created_at, total: 2, completed: 2, failed: 0, active: 0 },
    { batch_id: 'job-batch', source: 'studio_batch', created_at: rows[2].created_at, total: 1, completed: 1, failed: 0, active: 0 },
  ];

  const jobs = buildStudioHistoryJobs(rows, metadata);
  assert.deepEqual(jobs.map((job) => [job.kind, job.batch_id || job.primary_generation_id]), [
    ['podcast', 'job-podcast'],
    ['batch', 'job-batch'],
    ['clip', 'clip-1'],
  ]);
  assert.equal(jobs[0].total, 2);
});

test('History keeps replacement takes in their Podcast job and de-duplicates refreshed pages', () => {
  const original = { id: 'old-take', profile_id: 'voice-1', text: 'Old', language: 'en', batch_id: 'job-1', source: 'studio_podcast', status: 'completed', created_at: '2026-08-23T10:00:00Z' };
  const replacement = { id: 'new-take', profile_id: 'voice-1', text: 'New', language: 'en', status: 'completed', created_at: '2026-08-23T11:00:00Z' };
  const detail = {
    job: {
      schemaVersion: 1,
      kind: 'durable-job-snapshot',
      id: 'job-1',
      batchId: 'job-1',
      jobId: 'job-1',
      title: 'Renamed episode',
      batchSize: 1,
      mode: 'upstream',
      mixSettings: {},
      rows: [{ generationId: 'new-take', previousGenerationIds: ['old-take'] }],
      createdAt: original.created_at,
      updatedAt: replacement.created_at,
      inferred: false,
      exports: [],
    },
    generations: [replacement],
    hasExports: false,
    exportDirectory: '',
  };
  const merged = mergeGenerationHistory([original], [original, replacement]);
  const jobs = buildStudioHistoryJobs(merged, [], { 'job-1': detail });

  assert.equal(merged.length, 2);
  assert.equal(jobs.length, 1);
  assert.equal(jobs[0].kind, 'podcast');
  assert.equal(jobs[0].batch_id, 'job-1');
  assert.equal(jobs[0].primary_generation_id, 'new-take');
  assert.equal(jobs[0].title, 'Renamed episode');
  assert.equal(jobs[0].total, 1);
});

test('Podcast capability reconciliation is inert while the backend is still connecting', () => {
  const draft = podcastDraft();
  assert.equal(reconcilePodcastDraftCapabilities(draft, null), draft);
});

test('Podcast capability reconciliation is idempotent and only downgrades proven unsupported options', () => {
  const enhancedDraft = podcastDraft();
  assert.equal(reconcilePodcastDraftCapabilities(enhancedDraft, enhancedDocument), enhancedDraft);

  const baseline = {
    ...enhancedDocument,
    features: {
      ...enhancedDocument.features,
      tensor_batch: false,
      podcast_jobs: false,
      research_modes: ['upstream'],
    },
  };
  const reconciled = reconcilePodcastDraftCapabilities(enhancedDraft, baseline);
  assert.notEqual(reconciled, enhancedDraft);
  assert.equal(reconciled.batchSize, 1);
  assert.equal(reconciled.mode, 'upstream');
  assert.equal(reconcilePodcastDraftCapabilities(reconciled, baseline), reconciled);
});

test('404 capabilities fallback proves a conservative baseline with read-only probes', async () => {
  const generationBodies = [];
  globalThis.fetch = async (input, init) => {
    const url = String(input);
    if (url.endsWith('/studio/capabilities')) return jsonResponse({ detail: 'Not Found' }, 404);
    if (url.endsWith('/health')) return jsonResponse({ status: 'healthy' });
    if (url.endsWith('/openapi.json')) return jsonResponse(baselineOpenApi());
    if (url.endsWith('/generate')) {
      generationBodies.push(JSON.parse(init.body));
      return jsonResponse({ id: `generation-${generationBodies.length}`, profile_id: 'profile-1', text: generationBodies.at(-1).text, language: 'en', status: 'generating', created_at: '2026-08-20T00:00:00Z' });
    }
    throw new Error(`Unexpected request ${url}`);
  };

  const capabilities = await negotiateVoiceboxCapabilities();
  const available = studioFeatureAvailability(capabilities);

  assert.equal(voiceboxConnectionLabel(capabilities), 'Voicebox baseline');
  assert.equal(available.singleGeneration, true);
  assert.equal(available.podcastSerial, true);
  assert.equal(available.runtime, false);
  assert.equal(available.tensorBatch, false);
  assert.equal(available.podcastDurable, false);
  assert.equal(available.generationExports, false);
  assert.deepEqual(available.researchModes, ['upstream']);
  assert.equal(capabilities.features.true_audio_streaming, false);

  const queued = await studioApi.generateBatch(
    [
      { profile_id: 'profile-1', text: 'First', language: 'en', seed: 42 },
      { profile_id: 'profile-1', text: 'Second', language: 'en', seed: 42 },
    ],
    { batchSize: 4, mode: 'graph', source: 'studio_podcast' },
  );
  assert.equal(queued.batch_size, 1);
  assert.deepEqual(generationBodies.map((body) => body.text), ['First', 'Second']);
  assert.ok(generationBodies.every((body) => !('optimization_mode' in body)));
});

test('fallback does not invent generation or Podcast support when core routes are missing', async () => {
  globalThis.fetch = async (input) => {
    const url = String(input);
    if (url.endsWith('/studio/capabilities')) return jsonResponse({}, 404);
    if (url.endsWith('/health')) return jsonResponse({ status: 'healthy' });
    if (url.endsWith('/openapi.json')) return jsonResponse(baselineOpenApi(false));
    throw new Error(`Unexpected request ${url}`);
  };

  const available = studioFeatureAvailability(await negotiateVoiceboxCapabilities());

  assert.equal(available.singleGeneration, false);
  assert.equal(available.podcastSerial, false);
  assert.deepEqual(available.researchModes, []);
});

test('enhanced negotiation preserves the tensor-batch flow without a second client build', async () => {
  const calls = [];
  globalThis.fetch = async (input, init) => {
    const url = String(input);
    calls.push({ url, init });
    if (url.endsWith('/studio/capabilities')) return jsonResponse(enhancedDocument);
    if (url.endsWith('/generate/qwen-batch')) {
      return jsonResponse({
        batch_id: 'batch-1',
        batch_size: 2,
        generations: [{ id: 'generation-1', profile_id: 'profile-1', text: 'Hello', language: 'en', status: 'generating', created_at: '2026-08-20T00:00:00Z' }],
      });
    }
    throw new Error(`Unexpected request ${url}`);
  };

  const capabilities = await studioApi.connect();
  const result = await studioApi.generateBatch(
    [{ profile_id: 'profile-1', text: 'Hello', language: 'en', seed: 42 }],
    { batchSize: 2, mode: 'upstream', source: 'studio_batch' },
  );

  assert.equal(voiceboxConnectionLabel(capabilities), 'Voicebox enhanced');
  assert.equal(studioFeatureAvailability(capabilities).podcastDurable, true);
  assert.equal(studioFeatureAvailability(capabilities).generationExports, true);
  assert.equal(result.batch_id, 'batch-1');
  assert.equal(calls.at(-1).url, '/api/generate/qwen-batch');
  assert.equal(JSON.parse(calls.at(-1).init.body).batch_size, 2);
});

test('Studio distinguishes reference clones, Qwen presets and unavailable designed profiles', () => {
  const clone = { id: 'clone', voice_type: 'cloned', name: 'Narrator' };
  const aiden = { id: 'aiden', voice_type: 'preset', preset_engine: 'qwen_custom_voice', preset_voice_id: 'Aiden' };
  const designed = { id: 'design', voice_type: 'designed', design_prompt: 'Warm narrator' };
  assert.equal(isClonedVoice(clone), true);
  assert.equal(voiceEngine(clone), 'qwen');
  assert.equal(voiceEngine(aiden), 'qwen_custom_voice');
  assert.equal(voiceKindLabel(aiden), 'Qwen preset');
  assert.equal(engineLabel('qwen_custom_voice'), 'Qwen3-TTS CustomVoice');
  assert.equal(voiceEngine(designed), null);
  assert.deepEqual(installedQwenSizes('qwen_custom_voice', [
    { model_name: 'qwen-custom-voice-1.7B', downloaded: true },
    { model_name: 'qwen-custom-voice-0.6B', downloaded: false },
  ]), ['1.7B']);
});

test('Studio sends preset engine and style without Qwen Base research controls', async () => {
  const bodies = [];
  globalThis.fetch = async (input, init) => {
    const url = String(input);
    if (url.endsWith('/studio/capabilities')) return jsonResponse(enhancedDocument);
    if (url.endsWith('/models/status')) return jsonResponse({ models: [{ model_name: 'qwen-custom-voice-1.7B', downloaded: true, loaded: true, downloading: false }] });
    if (url.endsWith('/generate')) {
      bodies.push(JSON.parse(init.body));
      return jsonResponse({ id: `generation-${bodies.length}`, status: 'generating' });
    }
    throw new Error(`Unexpected request ${url}`);
  };
  await studioApi.connect();
  assert.equal((await studioApi.modelStatus()).models[0].loaded, true);
  const base = { profile_id: 'aiden', text: 'Hello', language: 'en', seed: 42, optimization_mode: 'graph', max_chunk_chars: 800, crossfade_ms: 50, normalize: true };
  await studioApi.generate({ ...base, engine: 'qwen_custom_voice', model_size: '1.7B', instruct: 'Calm and warm' });
  assert.equal(bodies[0].engine, 'qwen_custom_voice');
  assert.equal(bodies[0].model_size, '1.7B');
  assert.equal(bodies[0].instruct, 'Calm and warm');
  assert.equal('optimization_mode' in bodies[0], false);
  await studioApi.generate({ ...base, engine: 'qwen', model_size: '0.6B' });
  assert.equal(bodies[1].optimization_mode, 'graph');
  assert.equal(bodies[1].model_size, '0.6B');
  await studioApi.generate({ ...base, engine: 'kokoro' });
  assert.equal(bodies[2].engine, 'kokoro');
  assert.equal('model_size' in bodies[2], false);
  assert.equal('optimization_mode' in bodies[2], false);
});

test('Editing preset metadata preserves its engine and personality', async () => {
  let body;
  globalThis.fetch = async (input, init) => {
    assert.equal(String(input), '/api/profiles/aiden');
    body = JSON.parse(init.body);
    return jsonResponse({ id: 'aiden', ...body });
  };
  await studioApi.updateProfile({
    id: 'aiden', name: 'Film EN - Aiden', language: 'en', voice_type: 'preset',
    preset_engine: 'qwen_custom_voice', preset_voice_id: 'Aiden',
    default_engine: 'qwen_custom_voice', personality: 'A measured narrator',
  }, { name: 'Film EN - Aiden', language: 'en', description: 'Film narration' });
  assert.equal(body.voice_type, 'preset');
  assert.equal(body.default_engine, 'qwen_custom_voice');
  assert.equal(body.personality, 'A measured narrator');
});

const series = migratePodcastContract('series-bible', {
  id: 'series-ada',
  name: 'Ada on Systems',
  oneSentencePromise: 'Rigorous conversations about systems and their consequences.',
  worldbuilding: ['The show treats technical choices as human choices.'],
  hosts: [{ id: 'host-ada', name: 'Ada', role: 'Recurring host and continuity anchor' }],
  tone: 'Curious, precise, and candid.',
  rules: ['Distinguish evidence from inference.'],
  continuity: ['Season one follows the cost of hidden complexity.'],
});
const guest = migratePodcastContract('guest-dossier', {
  id: 'guest-grace',
  name: 'Grace',
  editorialIdentity: 'A pragmatic compiler engineer.',
  expertise: ['Language tooling'],
  worldview: 'Readable systems survive longer.',
  boundaries: ['Do not invent employers or credentials.'],
  speakingTraits: ['Short examples before abstractions.'],
});
const guidedEpisode = (status, selectedTopic) => migratePodcastContract('episode-brief', {
  id: 'episode-compiler-costs',
  seriesBibleId: 'series-ada',
  title: 'The Cost of Convenience',
  goal: 'Explain how convenience layers move complexity.',
  topicMode: 'guided',
  topicGuidance: 'Choose one concrete compiler or runtime trade-off.',
  topicSelection: { status, selectedTopic },
  requiredFacts: ['Claims must stay inside approved context.'],
  guestDossierIds: ['guest-grace'],
  language: 'en',
  targetLength: '12 minutes',
  approvedContextReferences: [{ id: 'context-notes', label: 'Approved research notes', reference: 'https://example.invalid/notes', approved: true }],
  continuityNotes: ['Return to the season theme without repeating episode one.'],
});

test('guided and exploratory topics require an explicit checkpoint before a writer handoff', () => {
  assert.throws(
    () => createWriterHandoff({ id: 'handoff-pending', seriesBible: series, episodeBrief: guidedEpisode('pending', null), guests: [guest] }),
    /topic-selection checkpoint/,
  );
  const exploratory = { ...guidedEpisode('pending', null), id: 'episode-exploration', topicMode: 'exploratory' };
  assert.throws(
    () => createWriterHandoff({ id: 'handoff-exploratory', seriesBible: series, episodeBrief: exploratory, guests: [guest] }),
    /topic-selection checkpoint/,
  );
});

test('writer handoff contains Series, Episode and Guest context without local profile IDs', () => {
  const handoff = createWriterHandoff({
    id: 'handoff-selected',
    seriesBible: series,
    episodeBrief: guidedEpisode('selected', 'When compiler convenience becomes runtime debt'),
    guests: [guest],
  });
  const serialized = JSON.stringify(handoff);

  assert.equal(handoff.seriesBible.id, 'series-ada');
  assert.equal(handoff.episodeBrief.topicSelection.status, 'selected');
  assert.equal(handoff.guests[0].id, 'guest-grace');
  assert.deepEqual(handoff.outputFormat.columns, ['order', 'speaker', 'text', 'pause_ms', 'language']);
  assert.doesNotMatch(serialized, /profile_?id|profileId|[A-Za-z]:\\/i);
});

test('imported scripts reuse parsed row shape and reject production-cast fields', () => {
  const script = createImportedScriptContract({
    id: 'script-1',
    episodeId: 'episode-compiler-costs',
    sourceFormat: 'csv',
    rows: [{ sourceOrder: 1, speaker: 'Ada', text: 'Welcome.', language: 'en', pauseMs: 250 }],
  });
  assert.equal(script.rows[0].sourceOrder, 1);
  assert.throws(
    () => validatePodcastContract('imported-script', { ...script, profileId: 'local-profile' }),
    /unrecognized key/i,
  );
});

test('legacy format presets migrate to the versioned portable contract', () => {
  const preset = migratePodcastContract('format-preset', { id: 'interview', name: 'Interview', brief: 'A focused interview.' });
  assert.equal(preset.schemaVersion, 1);
  assert.equal(preset.kind, 'format-preset');
  assert.equal(preset.outputFormat.mediaType, 'text/csv');
  assert.throws(() => migratePodcastContract('format-preset', { ...preset, schemaVersion: 99 }), /Unsupported/);
});
