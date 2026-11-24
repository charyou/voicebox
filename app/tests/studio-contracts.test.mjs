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

// ── Voice design (2026-11) ────────────────────────────────────────────────
import {
  briefHasPhrase,
  draftName,
  groupDesignRounds,
  referenceFit,
  sanitizeRefinedBrief,
  suggestVoiceName,
  toggleTrait,
  buildBriefRefinementRequest,
  isDesignDraft,
  isDesignedVoice,
} from '../src/studio/voiceDesign.ts';
import { voiceDesignSupported } from '../src/studio/api.ts';

const designDocument = {
  ...enhancedDocument,
  features: { ...enhancedDocument.features, voice_design: true, profile_from_generation: true, research_modes: ['upstream', 'fast'] },
};

test('Voice design capability is truthful: older servers lack it, model registry can reveal it', async () => {
  globalThis.fetch = async (input) => {
    if (String(input).endsWith('/studio/capabilities')) return jsonResponse(enhancedDocument);
    throw new Error(`Unexpected request ${input}`);
  };
  const older = await studioApi.connect();
  assert.equal(studioFeatureAvailability(older).voiceDesign, false);
  assert.equal(studioFeatureAvailability(older).profileFromGeneration, false);
  assert.equal(voiceDesignSupported(older, null), false);
  assert.equal(voiceDesignSupported(older, [{ model_name: 'qwen-voice-design-1.7B', downloaded: false }]), true);
  assert.equal(voiceDesignSupported(null, [{ model_name: 'qwen-voice-design-1.7B' }]), false);
});

test('Enhanced servers render design takes as one tensor batch with one seed and the exact brief', async () => {
  const calls = [];
  globalThis.fetch = async (input, init) => {
    const url = String(input);
    if (url.endsWith('/studio/capabilities')) return jsonResponse(designDocument);
    calls.push({ url, body: init?.body ? JSON.parse(init.body) : null });
    if (url.endsWith('/generate/qwen-batch')) return jsonResponse({ batch_id: 'b', batch_size: 4, generations: [{ id: 'g1' }, { id: 'g2' }, { id: 'g3' }] });
    if (url.endsWith('/profiles/from-generation')) return jsonResponse({ id: 'voice', name: init && JSON.parse(init.body).name });
    if (url.endsWith('/profiles')) return jsonResponse({ id: 'draft', ...JSON.parse(init.body) });
    throw new Error(`Unexpected request ${url}`);
  };
  const capabilities = await studioApi.connect();
  assert.equal(voiceDesignSupported(capabilities, null), true);
  await studioApi.createDesignDraft('Design · warm', 'de', 'Warm narrator');
  assert.equal(calls[0].body.voice_type, 'designed');
  assert.equal(calls[0].body.default_engine, 'qwen_voice_design');
  assert.equal(calls[0].body.design_prompt, 'Warm narrator');

  const result = await studioApi.designTakes({ profileId: 'draft', text: 'Hallo', language: 'de', brief: 'Warm narrator', count: 3, seed: 7, mode: 'graph' });
  const batch = calls[1].body;
  assert.equal(result.generations.length, 3);
  assert.equal(calls[1].url, '/api/generate/qwen-batch');
  assert.equal(batch.engine, 'qwen_voice_design');
  assert.equal(batch.batch_size, 4);
  assert.equal(batch.items.length, 3);
  assert.equal(batch.optimization_mode, 'upstream', 'unadvertised research mode falls back to upstream');
  assert.deepEqual([...new Set(batch.items.map((item) => item.seed))], [7]);
  assert.deepEqual([...new Set(batch.items.map((item) => item.instruct))], ['Warm narrator']);

  await studioApi.saveTakeAsVoice({ generationId: 'g2', name: 'Warm Narrator', language: 'de' });
  assert.deepEqual(calls[2].body, { generation_id: 'g2', name: 'Warm Narrator', description: null, language: 'de' });
});

test('Baseline servers queue serial design takes with distinct seeds', async () => {
  const bodies = [];
  globalThis.fetch = async (input, init) => {
    const url = String(input);
    if (url.endsWith('/studio/capabilities')) return jsonResponse({ detail: 'Not Found' }, 404);
    if (url.endsWith('/health')) return jsonResponse({ status: 'healthy' });
    if (url.endsWith('/openapi.json')) {
      const document = baselineOpenApi();
      document.paths['/profiles/from-generation'] = { post: {} };
      return jsonResponse(document);
    }
    if (url.endsWith('/generate')) {
      bodies.push(JSON.parse(init.body));
      return jsonResponse({ id: `g${bodies.length}`, status: 'generating' });
    }
    throw new Error(`Unexpected request ${url}`);
  };
  const capabilities = await studioApi.connect();
  assert.equal(studioFeatureAvailability(capabilities).profileFromGeneration, true);
  await studioApi.designTakes({ profileId: 'draft', text: 'Hallo', language: 'de', brief: 'Brief', count: 2, seed: 100, mode: 'upstream' });
  assert.deepEqual(bodies.map((body) => body.seed), [100, 101]);
  assert.ok(bodies.every((body) => body.engine === 'qwen_voice_design' && body.instruct === 'Brief'));
  assert.ok(bodies.every((body) => !('optimization_mode' in body)));
});

test('Voice design domain helpers keep briefs, takes and names well-formed', () => {
  assert.equal(toggleTrait('', 'male voice'), 'male voice');
  assert.equal(toggleTrait('male voice', 'calm, unhurried pace'), 'male voice, calm, unhurried pace');
  assert.equal(toggleTrait('Male voice, warm timbre', 'male voice'), 'warm timbre');
  assert.equal(briefHasPhrase('female voice, calm', 'male voice'), false, 'no substring false positive');
  assert.equal(briefHasPhrase('A male voice.', 'male voice'), true);
  assert.equal(toggleTrait('female voice, warm timbre', 'male voice', ['female voice', 'male voice']), 'warm timbre, male voice');
  assert.equal(referenceFit(1.5), 'too-short');
  assert.equal(referenceFit(9), 'good');
  assert.equal(referenceFit(24), 'long');
  assert.equal(referenceFit(31), 'too-long');

  const take = (id, batchId, index, created) => ({
    id, batch_id: batchId, batch_index: index, created_at: created, engine: 'qwen_voice_design',
    instruct: `brief ${batchId}`, text: 'Hallo', language: 'de', status: 'completed', profile_id: 'd',
  });
  const rounds = groupDesignRounds([
    take('a2', 'r1', 1, '2026-11-13T10:00:00Z'), take('a1', 'r1', 0, '2026-11-13T10:00:00Z'),
    take('b1', 'r2', 0, '2026-11-13T11:00:00Z'),
    { ...take('x', 'r3', 0, '2026-11-13T12:00:00Z'), engine: 'qwen' },
  ]);
  assert.deepEqual(rounds.map((round) => round.key), ['r2', 'r1']);
  assert.deepEqual(rounds[1].takes.map((item) => item.id), ['a1', 'a2']);
  assert.equal(rounds[1].brief, 'brief r1');

  assert.equal(suggestVoiceName('warm curious narrator, native German speaker', ['Warm Curious Narrator']), 'Warm Curious Narrator 2');
  assert.equal(suggestVoiceName('native German speaker with standard pronunciation, curious and engaged, male voice, in their forties', []), 'Curious German Male Voice');
  assert.equal(suggestVoiceName('female voice, bright, clear timbre', []), 'Bright Female Voice');
  assert.ok(draftName('A very long brief '.repeat(10), [], new Date(2026, 10, 13, 9, 5)).endsWith('2026-11-13 09:05'));
  assert.equal(sanitizeRefinedBrief('<think>hmm</think>\n"Description: Warm male voice."'), 'Warm male voice.');
  const request = buildBriefRefinementRequest('Opa-Stimme, gemütlich', 'de');
  assert.match(request.system, /native German speaker/);
  assert.equal(request.prompt, 'Opa-Stimme, gemütlich');
  assert.equal(request.model_size, '1.7B');

  const draft = { id: 'd', voice_type: 'designed', design_prompt: 'Warm' };
  const designed = { id: 'v', voice_type: 'cloned', origin: { kind: 'voice_design' } };
  assert.equal(isDesignDraft(draft), true);
  assert.equal(isDesignedVoice(designed), true);
  assert.equal(voiceKindLabel(draft), 'Design draft');
  assert.equal(voiceKindLabel(designed), 'Designed voice');
  assert.equal(voiceEngine(designed), 'qwen');
  assert.equal(engineLabel('qwen_voice_design'), 'Qwen3-TTS VoiceDesign');
});

test('Kept takes are verified against their exact line (real omission from the graph:4 screen)', async () => {
  const { wordErrorRate, transcriptVerdict } = await import('../src/studio/voiceDesign.ts');
  const line = 'Draußen begann es leise zu schneien. Die Kinder drückten ihre Nasen an die Fensterscheibe und zählten die Flocken, bis ihnen die Zahlen ausgingen.';
  assert.equal(wordErrorRate('Hallo Welt.', 'hallo, welt!'), 0);
  assert.equal(transcriptVerdict(wordErrorRate(line, line)), 'match');
  const truncated = 'Außen begann es leise zu schneiden. Die Kinder drücken mir ihre Nasen an die Hälfte.';
  assert.equal(transcriptVerdict(wordErrorRate(line, truncated)), 'mismatch');
  assert.equal(transcriptVerdict(0.2), 'minor');
});

// ── Voice ideas, duration budget, delivery ──────────────────────────────
import {
  AUDITION_MAX_SECONDS,
  buildVoiceIdeasPrompt,
  estimateSeconds,
  finalizeIdeas,
  fitScript,
  libraryIdeas,
  measuredCps,
  paceClass,
  parseVoiceIdeas,
  scriptBudget,
  VOICE_IDEA_LIBRARY,
} from '../src/studio/voiceIdeas.ts';
import { clonedVoiceEngine, DELIVERY_PRESETS, presetForInstruct } from '../src/studio/delivery.ts';

const ideaRequest = (overrides = {}) => ({
  idea: 'old Bavarian storyteller', language: 'de', count: 3, variation: 'distinct', expressiveness: 'balanced',
  styles: ['dialect'], target: 'both', ...overrides,
});

test('Audition budget follows voice pace and never exceeds 30 seconds', () => {
  assert.equal(paceClass('A slow, elderly man in his seventies'), 'slow');
  assert.equal(paceClass('energetic, fast host'), 'fast');
  assert.equal(paceClass('A woman in her thirties'), 'normal');
  assert.equal(paceClass('Ein älterer Mann, gemütlich'), 'slow', 'umlaut words match');
  assert.equal(paceClass('A boldly cold voice'), 'normal', 'no match inside other words');
  const normal = scriptBudget('de', 'A woman in her thirties');
  const slow = scriptBudget('de', 'A slow, elderly man');
  assert.ok(slow.targetChars < normal.targetChars, 'slow voices get shorter scripts');
  for (const budget of [normal, slow]) {
    assert.ok(budget.maxChars / budget.cps <= AUDITION_MAX_SECONDS + 0.01);
    assert.ok(budget.targetChars / budget.cps <= 22.01);
  }
  // Measured pace wins over the keyword estimate.
  const calibrated = scriptBudget('de', 'A slow, elderly man', 22, 16);
  assert.equal(calibrated.cps, 16);
  assert.equal(measuredCps([{ text: 'x'.repeat(150), duration: 10, status: 'completed' }, { text: 'y', duration: null, status: 'failed' }]), 15);
  assert.equal(measuredCps([]), null);
  assert.ok(estimateSeconds('a'.repeat(270), 'de', '') > 19);
});

test('Scripts are trimmed only at sentence ends', () => {
  const script = 'Erster Satz ist hier. Zweiter Satz folgt sogleich! Dritter Satz wird zu lang für das Budget.';
  const fitted = fitScript(script, 50);
  assert.equal(fitted.text, 'Erster Satz ist hier. Zweiter Satz folgt sogleich!');
  assert.equal(fitted.trimmed, true);
  assert.equal(fitScript(script, 500).trimmed, false);
  const impossible = fitScript('Ein einziger sehr langer Satz ohne jedes Ende', 10);
  assert.equal(impossible.fits, false, 'never cut mid-sentence');
});

test('Voice idea prompt carries model knowledge, budget, variation and keeps fixed fields', () => {
  const prompt = buildVoiceIdeasPrompt(ideaRequest({ feedback: 'more gravel', avoid: ['Alter Text'] }), 'GUIDE: write English descriptions.');
  assert.match(prompt.system, /GUIDE: write English descriptions\./);
  assert.match(prompt.system, /Return exactly 3 ideas/);
  assert.match(prompt.system, /in German/);
  assert.match(prompt.system, /clearly different interpretations/);
  assert.match(prompt.prompt, /regional colouring or dialect/);
  assert.match(prompt.prompt, /more gravel/);
  assert.match(prompt.prompt, /Alter Text/);
  const scriptOnly = buildVoiceIdeasPrompt(ideaRequest({ target: 'script', currentInstruct: 'Fixed voice' }), '');
  assert.match(scriptOnly.prompt, /Keep "instruct" exactly/);
});

test('Assistant output is parsed tolerantly and finalized against the request', () => {
  const raw = 'Here you go:\n```json\n{"ideas":[{"title":"A","concept":"c","instruct":"Old man","script":"Satz eins. Satz zwei."},{"title":"broken"}]}\n```';
  const ideas = parseVoiceIdeas(raw);
  assert.equal(ideas.length, 1);
  assert.equal(parseVoiceIdeas('no json at all').length, 0);
  const finalized = finalizeIdeas(ideas, ideaRequest({ target: 'script', currentInstruct: 'Kept voice' }));
  assert.equal(finalized[0].instruct, 'Kept voice');
  assert.ok(finalized[0].estSeconds > 0);
  const keptScript = finalizeIdeas(ideas, ideaRequest({ target: 'instruct', currentScript: 'Fester Text.' }));
  assert.equal(keptScript[0].script, 'Fester Text.');
});

test('Offline idea library is usable, varied and within the audition budget', () => {
  const ideas = libraryIdeas(ideaRequest({ count: 4 }));
  assert.equal(ideas.length, 4);
  assert.equal(ideas[0].style, 'dialect', 'requested directions come first');
  assert.notDeepEqual(libraryIdeas(ideaRequest({ count: 2 }), 2).map((i) => i.title), libraryIdeas(ideaRequest({ count: 2 }), 0).map((i) => i.title));
  for (const entry of VOICE_IDEA_LIBRARY) {
    for (const [language, script] of Object.entries(entry.scripts)) {
      const seconds = estimateSeconds(script, language, entry.instruct);
      assert.ok(seconds >= 12 && seconds <= AUDITION_MAX_SECONDS, `${entry.title}/${language}: ${seconds.toFixed(1)} s`);
    }
  }
  assert.match(libraryIdeas(ideaRequest({ language: 'fr', count: 1, styles: [] }))[0].instruct, /native French speaker/);
});

test('Voice ideas fall back to the library without a companion and use the engine guide with one', async () => {
  globalThis.fetch = async (input) => {
    const url = String(input);
    if (url.includes('/engines/guides/')) return jsonResponse({ body: 'Guide text' });
    if (url.startsWith('/studio-control')) throw new TypeError('connection refused');
    throw new Error(`Unexpected request ${url}`);
  };
  const offline = await studioApi.voiceIdeas(ideaRequest({ count: 2 }));
  assert.equal(offline.provider, 'library');
  assert.equal(offline.ideas.length, 2);

  let sent = null;
  globalThis.fetch = async (input, init) => {
    const url = String(input);
    if (url.startsWith('/studio-control/assist/complete')) {
      sent = JSON.parse(init.body);
      return jsonResponse({ provider: 'chatgpt', model: 'm', text: '{"ideas":[{"title":"T","concept":"c","instruct":"A deep voice","script":"Hallo Welt. Wie geht es dir?"}]}' });
    }
    throw new Error(`Unexpected request ${url}`);
  };
  const online = await studioApi.voiceIdeas(ideaRequest({ count: 1 }));
  assert.equal(online.provider, 'chatgpt');
  assert.equal(online.ideas[0].instruct, 'A deep voice');
  assert.match(sent.instructions, /Guide text/, 'cached engine guide is part of the instructions');
});

test('Delivery presets and directed clones map to the right engine', () => {
  assert.equal(clonedVoiceEngine('directed', true), 'qwen_custom_voice');
  assert.equal(clonedVoiceEngine('directed', false), 'qwen', 'no capability → faithful Base');
  assert.equal(clonedVoiceEngine('faithful', true), 'qwen');
  assert.equal(presetForInstruct(DELIVERY_PRESETS[2].instruct)?.id, DELIVERY_PRESETS[2].id);
  assert.equal(presetForInstruct('  '), DELIVERY_PRESETS[0]);
  assert.ok(DELIVERY_PRESETS.every((preset) => preset.instruct.length <= 500));
});

import { buildDirectionPrompt, parseDirections } from '../src/studio/delivery.ts';

test('Direction suggestions carry the delivery guide and parse safely', async () => {
  const prompt = buildDirectionPrompt('Das kann doch nicht wahr sein!', 'de', 'Deep female voice', 'GUIDE-DELIVERY');
  assert.match(prompt.system, /GUIDE-DELIVERY/);
  assert.match(prompt.system, /exactly 3/);
  assert.match(prompt.prompt, /Deep female voice/);
  const parsed = parseDirections('```json\n{"directions":[{"label":"Ungläubig","instruct":"Speak in disbelief, rising pitch.","why":"Ausruf"},{"label":"x","instruct":""}]}\n```');
  assert.equal(parsed.length, 1);
  assert.equal(parsed[0].instruct, 'Speak in disbelief, rising pitch.');
  assert.deepEqual(parseDirections('nothing'), []);

  globalThis.fetch = async (input, init) => {
    const url = String(input);
    if (url.includes('/engines/guides/qwen3-tts-custom-voice-delivery')) return jsonResponse({ body: 'Delivery guide' });
    if (url.startsWith('/studio-control/assist/complete')) {
      assert.match(JSON.parse(init.body).instructions, /Delivery guide/);
      return jsonResponse({ provider: 'chatgpt', text: '{"directions":[{"label":"Leise","instruct":"Whisper it."}]}' });
    }
    throw new Error(`Unexpected request ${url}`);
  };
  const result = await studioApi.suggestDirections('Hallo', 'de', '');
  assert.equal(result.directions[0].instruct, 'Whisper it.');
});

import { seededRandom, sparkIdea, sparkToInstruct, surpriseSpark } from '../src/studio/surprise.ts';

test('Surprise sparks are reproducible, varied and follow the design guide', () => {
  assert.equal(surpriseSpark('playful', 'de', 42).spark, surpriseSpark('playful', 'de', 42).spark);
  const sparks = Array.from({ length: 60 }, (_, seed) => surpriseSpark('grounded', 'de', seed).spark);
  assert.ok(new Set(sparks).size >= 55, 'neighbouring seeds give different personas');
  const men = sparks.filter((spark) => spark.includes(' a man ')).length;
  assert.ok(men > 15 && men < 45, `gender balance ${men}/60`);
  for (const spark of sparks) {
    assert.match(spark, /native German speaker/);
    assert.doesNotMatch(spark, /in their|with a an|with a a /, 'grammatical persona text');
  }
  const absurd = surpriseSpark('absurd', 'en', 7);
  assert.match(absurd.spark, /native English speaker/);
  assert.match(sparkIdea(absurd), /deliberately absurd/);
  assert.match(sparkToInstruct(absurd), /intelligible/);
  const rng = seededRandom(5);
  assert.ok(rng() >= 0 && rng() < 1);
});

test('Surprise me keeps the script by default and works without an assistant', async () => {
  globalThis.fetch = async (input) => {
    const url = String(input);
    if (url.includes('/engines/guides/')) return jsonResponse({ body: '' });
    if (url.startsWith('/studio-control')) throw new TypeError('connection refused');
    throw new Error(`Unexpected request ${url}`);
  };
  const offline = await studioApi.surpriseVoice({ level: 'absurd', language: 'de', withScript: false, currentScript: 'Mein Text.' });
  assert.equal(offline.provider, 'spark');
  assert.equal(offline.script, null, 'persona only');
  assert.ok(offline.instruct.startsWith(offline.spark.spark));

  let sent = null;
  globalThis.fetch = async (input, init) => {
    const url = String(input);
    if (url.startsWith('/studio-control/assist/complete')) {
      sent = JSON.parse(init.body);
      return jsonResponse({ provider: 'chatgpt', model: 'm', text: '{"ideas":[{"title":"T","concept":"c","instruct":"Expanded persona","script":"Mein Text."}]}' });
    }
    throw new Error(`Unexpected request ${url}`);
  };
  const online = await studioApi.surpriseVoice({ level: 'grounded', language: 'de', withScript: false, currentScript: 'Mein Text.' });
  assert.equal(online.instruct, 'Expanded persona');
  assert.match(sent.input, /Surprise persona/);
  assert.match(sent.input, /Keep "script" exactly/, 'persona-only asks the model to keep the script');
});

// ── Voice Lab (Designer Beta) and Listening Lab (ADR-0007) ──────────────────
import {
  buildCastingPrompt,
  buildDirectorPrompt,
  buildMoveRequests,
  emptySession,
  LAB_METHODS,
  lineage,
  localPlan,
  methodAvailable,
  parseCasting,
  parseDirectorPlan,
  recipeSummary,
  takeCode,
} from '../src/studio/voiceLab.ts';
import { abSides, nextOpenTrial, shortlistExperiment, statusLabel, trialAnswers, trialNotes } from '../src/studio/research.ts';

const labCaps = { recipes: true, hybrid: false, designer: true };
const labTake = (id, overrides = {}) => ({
  generation_id: id, method: 'describe', label: id, engine: 'qwen_voice_design', text: 'Servus.', instruct: 'An older Bavarian narrator', parent_ids: [], ...overrides,
});

test('Voice Lab maturity labels follow the research record', () => {
  assert.equal(LAB_METHODS.describe.maturity, 'stable');
  assert.equal(LAB_METHODS.direct.maturity, 'beta', 'directed clones: measured identity, owner positive');
  for (const id of ['anchored', 'nudge', 'blend', 'discover', 'hybrid-design', 'hybrid-direct']) {
    assert.equal(LAB_METHODS[id].maturity, 'experimental', `${id} stays visibly experimental until listening supports it`);
  }
  assert.equal(methodAvailable(LAB_METHODS['hybrid-design'], labCaps, false).ok, false, 'hybrid needs the engine');
  assert.equal(methodAvailable(LAB_METHODS.nudge, { ...labCaps, recipes: false }, true).ok, false);
  assert.equal(methodAvailable(LAB_METHODS.direct, labCaps, false).reason, 'Select a take first.');
});

test('moves become one tensor batch per engine with recipes and lineage', () => {
  const parent = labTake('g-parent');
  const other = labTake('g-other');
  const requests = buildMoveRequests([
    { method: 'anchored', label: 'Younger', brief: 'The same voice, but younger.', enabled: true },
    { method: 'nudge', label: 'Age -1', moves: { age: -1 }, enabled: true },
    { method: 'direct', label: 'Dry', delivery: 'Speak in a dry, ironic tone.', enabled: true },
    { method: 'blend', label: 'Mix', blendWith: 'g-other', blendWeight: 0.3, enabled: true },
    { method: 'redescribe', label: 'Off', brief: 'x', enabled: false },
  ], { draftProfileId: 'draft', script: 'Servus miteinander.', language: 'de', parent, parentBrief: parent.instruct },
  (id) => (id === 'g-other' ? other : null));
  assert.deepEqual(requests.map((request) => [request.engine, request.items.length]), [['qwen_voice_design', 1], ['qwen_custom_voice', 3]]);
  const [design, custom] = requests;
  assert.deepEqual(design.items[0].speaker.sources, [{ generation_id: 'g-parent' }], 'anchored = VoiceDesign + parent vector');
  assert.equal(design.meta[0].identity_of, 'g-parent');
  assert.deepEqual(custom.items[0].speaker, { sources: [{ generation_id: 'g-parent' }], moves: { age: -1 }, label: 'Age -1' });
  assert.equal(custom.items[1].instruct, 'Speak in a dry, ironic tone.');
  assert.deepEqual(custom.items[2].speaker.sources, [{ generation_id: 'g-parent', weight: 0.7 }, { generation_id: 'g-other', weight: 0.3 }]);
  assert.deepEqual(custom.meta[2].parent_ids, ['g-parent', 'g-other']);
  assert.equal(custom.meta[2].identity_of, null, 'a blend is a new voice');
  assert.ok(custom.items.every((item) => item.text === 'Servus miteinander.' && item.profile_id === 'draft'));
  const none = buildMoveRequests([{ method: 'direct', label: 'x', delivery: 'y', enabled: true }],
    { draftProfileId: 'd', script: 'x', language: 'de', parent: null, parentBrief: '' }, () => null);
  assert.deepEqual(none, [], 'parent-bound methods need a selected take');
});

test('the director plan is validated against available methods', () => {
  const text = JSON.stringify({
    understanding: 'Etwas juenger, gleiche Person.',
    moves: [
      { method: 'anchored', label: 'Juenger', brief: 'The same voice, but younger.', why: 'Haelt die Identitaet.' },
      { method: 'nudge', label: 'Alter -1', age: -1.4 },
      { method: 'hybrid-direct', label: 'Hybrid', delivery: 'x' },
      { method: 'direct', label: 'missing delivery' },
      { method: 'teleport', label: 'nope' },
    ],
    script: 'Servus, heid erklaer i eich, wia a Schwarzes Loch funktioniert.',
  });
  const plan = parseDirectorPlan('Sure!\n```json\n' + text + '\n```', labCaps, true);
  assert.deepEqual(plan.moves.map((move) => move.method), ['anchored', 'nudge']);
  assert.equal(plan.moves[1].moves.age, -1.4);
  assert.match(plan.script, /Schwarzes Loch/);
  const prompt = buildDirectorPrompt({ idea: 'Bavarian narrator', language: 'de', wish: 'juenger', script: 'Servus.', parent: labTake('p'), caps: labCaps, evidence: { anchored: { judgments: 3, positive: 2, negative: 1 } } });
  assert.match(prompt.system, /anchored \[experimental, keeps identity\]/);
  assert.doesNotMatch(prompt.system, /hybrid-direct \[/, 'unavailable methods are not offered');
  assert.match(prompt.prompt, /anchored: 3 listening judgements, 2 positive/);
});

test('the offline planner maps common wishes without an assistant', () => {
  const parent = labTake('p');
  const younger = localPlan('etwas jünger bitte', parent, labCaps);
  assert.deepEqual(younger.moves.map((move) => move.method), ['nudge', 'anchored']);
  assert.equal(younger.moves[0].moves.age, -1);
  const dry = localPlan('trockener, ironischer', parent, labCaps);
  assert.equal(dry.moves[0].method, 'direct');
  const generic = localPlan('mehr wie ein Pirat', parent, { ...labCaps, recipes: false });
  assert.deepEqual(generic.moves.map((move) => move.method), ['redescribe']);
});

test('casting keeps one shared audition script', () => {
  const request = { idea: 'Bayerischer Wissenschaftserzaehler', language: 'de', count: 3, variation: 'distinct' };
  assert.match(buildCastingPrompt(request).system, /Return exactly 3 candidates/);
  const cast = parseCasting(JSON.stringify({ title: 'Der Sternenschreiner', script: 'Servus.', candidates: [
    { label: 'A', brief: 'A man in his late sixties, native German speaker with a Bavarian accent.' },
    { label: 'B', brief: 'too short' },
  ] }), request);
  assert.equal(cast.candidates.length, 1);
  assert.equal(cast.script, 'Servus.');
  assert.equal(parseCasting('{"candidates":[]}', request), null);
});

test('session codes, lineage and recipe summaries', () => {
  const session = emptySession('Idee', 'de', 'Servus.');
  session.rounds = [
    { id: 'r2', at: '', kind: 'mixed', takes: [labTake('c', { method: 'nudge', parent_ids: ['a'], recipe: { sources: [{ generation_id: 'a' }], moves: { age: -1 } } })] },
    { id: 'r1', at: '', kind: 'cast', takes: [labTake('a'), labTake('b')] },
  ];
  assert.equal(takeCode(session, 'b'), 'A2');
  assert.equal(takeCode(session, 'c'), 'B1');
  assert.deepEqual(lineage(session, 'c').map((take) => take.generation_id), ['a', 'c']);
  assert.equal(recipeSummary(session.rounds[0].takes[0].recipe, (id) => takeCode(session, id)), 'A1 · age -1');
  assert.equal(recipeSummary({ sample: { seed: 7, spread: 1.5, gender: 'f' } }, () => '?'), 'new voice · seed 7 · 1.5σ · female side');
});

test('listening helpers: blind sides, latest answers, next open trial, status', () => {
  const detail = {
    manifest: { schema_version: 1, id: 'e', title: 'E', arms: [], takes: [], trials: [
      { id: 't1', kind: 'ab', a: 'x', b: 'y', criterion: 'identity' },
      { id: 't2', kind: 'rate', take: 'x', criteria: ['naturalness', 'usability'] },
    ] },
    feedback: [
      { id: '1', at: '1', experiment_id: 'e', kind: 'choice', trial_id: 't1', criterion: 'identity', value: 'x' },
      { id: '2', at: '2', experiment_id: 'e', kind: 'choice', trial_id: 't1', criterion: 'identity', value: 'same' },
      { id: '3', at: '3', experiment_id: 'e', kind: 'rating', trial_id: 't2', criterion: 'naturalness', value: 4 },
    ],
    results: { progress: { answered: 1, total: 2 }, trials: [], arms: [], verdict: null, comments: [] },
    swap: { t1: true }, criteria: {}, editable: false,
  };
  assert.deepEqual(abSides(detail, detail.manifest.trials[0]), ['y', 'x'], 'the store decides the hidden swap');
  assert.equal(trialAnswers(detail, 't1').identity.value, 'same', 'latest answer wins');
  assert.equal(nextOpenTrial(detail), 1, 't2 still lacks usability');
  assert.deepEqual(statusLabel({ status: 'x', progress: { answered: 0, total: 3 }, verdict: null }), { label: 'Needs listening', tone: 'warning' });
  assert.equal(statusLabel({ status: 'x', progress: { answered: 3, total: 3 }, verdict: 'promising' }).tone, 'success');
});

test('a Voice Lab shortlist becomes a blind pairwise experiment', () => {
  const session = emptySession('Bayerischer Erzaehler', 'de', 'Servus.');
  session.rounds = [{ id: 'r', at: '', kind: 'cast', takes: [labTake('aaa'), labTake('bbb', { method: 'anchored' }), labTake('ccc', { method: 'nudge' })] }];
  const manifest = shortlistExperiment(session, ['aaa', 'bbb', 'ccc', 'missing'], (id) => takeCode(session, id));
  assert.equal(manifest.takes.length, 3);
  assert.equal(manifest.trials.filter((trial) => trial.kind === 'ab').length, 3, 'all pairs');
  assert.ok(manifest.trials.filter((trial) => trial.kind === 'ab').every((trial) => trial.blind));
  assert.deepEqual(manifest.arms.map((arm) => arm.method), ['describe', 'anchored', 'nudge'], 'method evidence flows back to the Lab');
  assert.match(manifest.id, /^lab-compare-/);
});

test('capabilities expose the Voice Lab foundations only when advertised', () => {
  const caps = studioFeatureAvailability({ schema_version: 1, api_contract: 'voicebox-http/1', server_version: 'x', features: {
    single_generation: true, generation_cancel: true, profile_samples: true, runtime_metrics: true, tensor_batch: true, podcast_jobs: true,
    generation_exports: true, research_modes: ['upstream'], sample_maintenance: true, research_output_flagging: true, true_audio_streaming: false,
    voice_design: true, profile_from_generation: true, expressive_clone: true, speaker_recipes: true, voice_analysis: true, hybrid_engine: false,
  } });
  assert.equal(caps.speakerRecipes, true);
  assert.equal(caps.hybridEngine, false);
  assert.equal(studioFeatureAvailability(null).voiceAnalysis, false);
});

// ── Voice Lab v2: entries, flags, recovery (owner feedback 2026-11-15) ───────
import { pairsOf, regionFromIdea, sessionFromHistory, isLabDraft, METHOD_GROUPS } from '../src/studio/voiceLab.ts';

test('Discover reads gender and age from the idea instead of ignoring it', () => {
  assert.deepEqual(regionFromIdea('Ein alter wissenschaftlicher Bayerischer Staatsbürger, ziemlich nerdy, 70'), { gender: 'm', ageStep: 1, age: 70 });
  assert.equal(regionFromIdea('Ein Bayerischer Gastwirt in seinen 60ern').ageStep, 0.5);
  assert.equal(regionFromIdea('a young cheerful woman').gender, 'f');
  assert.equal(regionFromIdea('a young cheerful woman').ageStep, -1);
  assert.deepEqual(regionFromIdea('eine Stimme wie Samt'), { gender: undefined, ageStep: 0, age: undefined });
});

test('relatives, saved-voice roots, change-only anchors and lab-flag pairs', () => {
  const parent = labTake('p', { instruct: 'An older Bavarian narrator.' });
  const ctx = { draftProfileId: 'd', script: 'Servus.', language: 'de', parent, parentBrief: parent.instruct };
  const [custom] = buildMoveRequests([{ method: 'siblings', label: 'Relative', sample: { seed: 3, spread: 0.4 }, enabled: true }], ctx, () => null);
  assert.deepEqual(custom.items[0].speaker.sample, { seed: 3, spread: 0.4, around: { generation_id: 'p' } });
  assert.equal(custom.meta[0].identity_of, null, 'a relative is a new person');
  const [anchor] = buildMoveRequests([{ method: 'anchored', label: 'x', change: 'but ten years younger', enabled: true }], ctx, () => null);
  assert.equal(anchor.items[0].instruct, 'The same voice, but ten years younger. An older Bavarian narrator.');
  const [root] = buildMoveRequests([{ method: 'direct', label: 'As saved', fromProfile: 'voice-1', enabled: true }],
    { ...ctx, parent: null, parentBrief: '' }, () => null);
  assert.deepEqual(root.items[0].speaker.sources, [{ profile_id: 'voice-1' }]);
  const flagged = buildMoveRequests([
    { method: 'describe', label: 'A EN', brief: 'A man in his seventies, Bavarian.', variant: 'brief-en', pairKey: 'c0', enabled: true },
    { method: 'describe', label: 'A ZH', brief: '一位七十多岁的巴伐利亚男子。', variant: 'brief-zh', pairKey: 'c0', enabled: true },
  ], { ...ctx, parent: null }, () => null);
  const takes = flagged[0].meta.map((meta, index) => ({ ...meta, generation_id: `g${index}` }));
  assert.deepEqual(takes.map((take) => take.variant), ['brief-en', 'brief-zh']);
  assert.deepEqual(pairsOf(takes, 'language'), [{ a: 'g0', b: 'g1', factor: 'language' }]);
  assert.ok(METHOD_GROUPS.flatMap((group) => group.items).some((item) => item.method === 'siblings'));
});

test('casting can write Chinese twins of every brief', () => {
  const request = { idea: 'Bayerischer Erzähler', language: 'de', count: 2, variation: 'distinct', chinese: true };
  assert.match(buildCastingPrompt(request).system, /brief_zh/);
  const cast = parseCasting(JSON.stringify({ title: 'T', script: 'Servus.', candidates: [
    { label: 'A', brief: 'A man in his seventies from Upper Bavaria, warm and dry.', brief_zh: '一位来自上巴伐利亚的七十多岁男子，声音温暖而冷幽默。' },
  ] }), request);
  assert.match(cast.candidates[0].briefZh, /巴伐利亚/);
});

test('a lost session is rebuilt from History with lineage from stored recipes', () => {
  const profile = { id: '706c97da-0000-0000-0000-000000000000', name: 'Voice Lab · Ein alter Staatsbürger · 7933', language: 'de', design_prompt: 'Ein alter Staatsbürger, 70', voice_type: 'designed' };
  assert.equal(isLabDraft(profile), true);
  const session = sessionFromHistory(profile, [
    { id: 'a', text: 'Servus.', instruct: 'A man, 70.', engine: 'qwen_voice_design', status: 'completed', batch_id: 'b1', created_at: '2026-11-15T21:44:00' },
    { id: 'b', text: 'Servus.', instruct: 'A man, 72.', engine: 'qwen_voice_design', status: 'completed', batch_id: 'b1', created_at: '2026-11-15T21:44:01' },
    { id: 'c', text: 'Servus.', instruct: null, engine: 'qwen_custom_voice', status: 'completed', batch_id: 'b2', created_at: '2026-11-15T21:50:00',
      conditioning: { recipe: { sources: [{ generation_id: 'a' }], moves: { age: -1 } }, resolved: { sources: [{ kind: 'generation', ref: 'a' }] } } },
    { id: 'x', text: 'nope', engine: 'qwen_voice_design', status: 'failed', batch_id: 'b3', created_at: '2026-11-15T22:00:00' },
  ]);
  assert.equal(session.title, 'Ein alter Staatsbürger');
  assert.equal(session.draft_profile_id, profile.id);
  assert.equal(session.rounds.length, 2, 'failed takes are skipped');
  assert.equal(session.rounds[1].kind, 'cast');
  const nudge = session.rounds[0].takes[0];
  assert.equal(nudge.method, 'nudge');
  assert.deepEqual(nudge.parent_ids, ['a']);
  assert.equal(nudge.identity_of, 'a');
  assert.equal(session.script, 'Servus.');
});

test('trial notes are every saved comment of the trial, standalone or carried by an answer', () => {
  const detail = { feedback: [
    { id: '1', at: 't1', kind: 'rating', trial_id: 'a', criterion: 'identity', value: 4, comment: 'kein Flüstern' },
    { id: '2', at: 't2', kind: 'comment', trial_id: 'a', comment: 'metallisch ab Sekunde 8' },
    { id: '3', at: 't3', kind: 'rating', trial_id: 'a', criterion: 'identity', value: 5 },
    { id: '4', at: 't4', kind: 'comment', trial_id: 'b', comment: 'andere' },
    { id: '5', at: 't5', kind: 'comment', trial_id: 'a', comment: '   ' },
  ] };
  assert.deepEqual(trialNotes(detail, 'a').map((event) => event.id), ['1', '2'], 'a changed answer keeps earlier notes');
});
