import assert from 'node:assert/strict';
import test from 'node:test';

import {
  CreatorError,
  creatorApi,
  cutFileUrl,
  describeChange,
  dialogueTiming,
  emotionFamily,
  estimateMinutes,
  foldVersions,
  formatClock,
  groupDiff,
  guessIntent,
  intakeSummary,
  musicUrl,
  listenQueue,
  listenSeconds,
  lengthFit,
  markRange,
  momentAudioUrl,
  missingSounds,
  nextBookStep,
  partProgress,
  passageQuote,
  pickedTake,
  relativeTime,
  restoreMessage,
  shortFileUrl,
  silenceReason,
  soundByScene,
  soundUrl,
  speakerColours,
  stateLabel,
  stepTitle,
  takeMethod,
  takeUrl,
  versionTitle,
} from '../src/studio/creator.ts';

function jsonResponse(payload, status = 200) {
  return new Response(JSON.stringify(payload), { status, headers: { 'Content-Type': 'application/json' } });
}

test('Creator calls go to the companion with the documented paths and bodies', async () => {
  const calls = [];
  const original = globalThis.fetch;
  globalThis.fetch = async (url, init = {}) => {
    calls.push({ url: String(url), method: init.method, body: init.body ? JSON.parse(init.body) : undefined });
    return jsonResponse({ job: { id: 'j1', status: 'running' }, work_id: 'w', part_id: 'p001', part: { id: 'p001' } });
  };
  try {
    await creatorApi.create({ text: 'A text.', auto: true });
    await creatorApi.addPart('my work', { premise: 'An idea', auto: false });
    await creatorApi.revise('w', 'p001', { note: 'slower', segments: ['s0003'], scope: 'selection' });
    await creatorApi.produce('w', 'p001', { segments: ['s0003'], force: true });
    await creatorApi.updateSegments('w', 'p001', ['s0003'], { pick: 'take-1' });
    await creatorApi.keepVoiceCandidate('w', 'the hatter', 'gen/1');
    await creatorApi.exportFiles('w', 'p001', ['mp3', 'manifest'], 320);
    await creatorApi.heard('w', 'p001', { verdicts: [{ segment: 's0003', verdict: 'again' }], apply: true });
  } finally {
    globalThis.fetch = original;
  }
  assert.deepEqual(calls.map((call) => `${call.method} ${call.url}`), [
    'POST /studio-control/creator/create',
    'POST /studio-control/creator/works/my%20work/parts',
    'POST /studio-control/creator/works/w/parts/p001/revise',
    'POST /studio-control/creator/works/w/parts/p001/produce',
    'POST /studio-control/creator/works/w/parts/p001/segments',
    'POST /studio-control/creator/works/w/characters/the%20hatter/candidates/gen%2F1/keep',
    'POST /studio-control/creator/works/w/parts/p001/export',
    'POST /studio-control/creator/works/w/parts/p001/heard',
  ]);
  assert.deepEqual(calls[0].body, { text: 'A text.', auto: true });
  assert.deepEqual(calls[4].body, { ids: ['s0003'], patch: { pick: 'take-1' } });
  assert.deepEqual(calls[6].body, { formats: ['mp3', 'manifest'], mp3_kbps: 320 });
  assert.deepEqual(calls[7].body, { verdicts: [{ segment: 's0003', verdict: 'again' }], apply: true });
  assert.equal(takeUrl('w', 'abc'), '/studio-control/creator/works/w/takes/abc.wav');
  assert.equal(cutFileUrl('w', 'p001', 'c002', 'a b.mp3', true), '/studio-control/creator/works/w/parts/p001/cuts/c002/files/a%20b.mp3?download=1');
});

test('Creator failures say what to do: no companion, a stale companion, a refused request', async () => {
  const original = globalThis.fetch;
  try {
    globalThis.fetch = async () => new Response('<html>not found</html>', { status: 404 });
    await assert.rejects(creatorApi.overview(), (error) => error instanceof CreatorError && error.code === 'no_companion');

    globalThis.fetch = async () => jsonResponse({ detail: 'Not found' }, 404);
    await assert.rejects(creatorApi.version(), (error) => error.code === 'stale_companion' && /Restart Studio/.test(error.message));

    globalThis.fetch = async () => jsonResponse({ detail: 'Writing from an idea needs the assistant.', code: 'assistant_required' }, 401);
    await assert.rejects(creatorApi.create({ premise: 'x', auto: true }), (error) => error.code === 'assistant_required' && error.status === 401);

    globalThis.fetch = async () => { throw new TypeError('fetch failed'); };
    await assert.rejects(creatorApi.overview(), (error) => error.code === 'unreachable');
  } finally {
    globalThis.fetch = original;
  }
});

test('The composer tells a finished text from an idea', () => {
  assert.equal(guessIntent('A late-night radio host argues with a haunted kettle.'), 'idea');
  assert.equal(guessIntent('Write a short podcast episode about two lighthouse keepers who have never met.'), 'idea');
  assert.equal(guessIntent('Schreib eine Geschichte über einen Fuchs, der Briefe austrägt.'), 'idea');
  assert.equal(guessIntent('HOST: Welcome back.\nMIRA: Is it on?\nHOST: It is.'), 'text');
  assert.equal(guessIntent("'Have some wine,' the March Hare said in an encouraging tone. Alice looked all round the table, but there was nothing on it but tea. 'I don't see any wine,' she remarked."), 'text');
  assert.equal(guessIntent(Array.from({ length: 120 }, () => 'word').join(' ')), 'text');
  assert.equal(guessIntent('Roses are red\nViolets are blue\nSugar is sweet\nAnd so are you'), 'text');
  assert.ok(Math.abs(estimateMinutes(Array.from({ length: 300 }, () => 'word').join(' ')) - 2) < 0.01);
});

test('Speakers keep distinct colours and the narrator stays neutral', () => {
  const colours = speakerColours([{ id: 'narrator', role: 'narrator' }, { id: 'alice', role: 'character' }, { id: 'hatter', role: 'character' }]);
  assert.equal(colours.narrator, '#8d95a3');
  assert.notEqual(colours.alice, colours.hatter);
  assert.equal(emotionFamily('indignant'), 'hot');
  assert.equal(emotionFamily('drowsy'), 'low');
  assert.equal(emotionFamily('dry amusement'), 'bright');
  assert.equal(emotionFamily(undefined), 'calm');
});

test('Passage states read as plain words', () => {
  assert.equal(stateLabel({ state: { state: 'stale', why: 'voice' } }), 'Voice changed');
  assert.equal(stateLabel({ state: { state: 'ok', level: 'warn' } }), 'Take to check');
  assert.equal(stateLabel({ state: { state: 'unvoiced' } }), 'No voice yet');
  assert.deepEqual(partProgress({ spoken: 55, ok: 48, missing: 0, stale: 7, unvoiced: 0, pending: 0, flagged: 0, uncertain: 0 }),
    { toRender: 7, label: '55 passages · 48 ready · 7 to render' });
  assert.equal(partProgress({ spoken: 0, ok: 0, missing: 0, stale: 0, unvoiced: 0, pending: 0, flagged: 0, uncertain: 0 }).label, 'Nothing to voice yet');
  assert.equal(formatClock(171.4), '2:51');
  assert.equal(formatClock(3725), '1:02:05');
  assert.equal(pickedTake({ pick: 'b', takes: [{ id: 'a' }, { id: 'b' }] }).id, 'b');
});

test('A director plan is described the way the review list shows it', () => {
  const names = { hatter: 'Hatter' };
  assert.equal(describeChange({ id: 's1', speaker: 'hatter' }, names), 'speaker → Hatter');
  assert.equal(describeChange({ id: 's1', direction: { emotion: 'disappointed', intensity: 2, instruct: 'Quiet and slow.' } }, names), 'disappointed: Quiet and slow.');
  assert.equal(describeChange({ id: 's1', beats: [{ start: 'I', direction: { emotion: 'icy' } }, { start: 'Open', direction: { emotion: 'anger' } }] }, names), '2 beats: icy → anger');
  assert.equal(describeChange({ id: 's1', retake: true }, names), 'record again');
  assert.equal(describeChange({ id: 's1', direction: { instruct: '' } }, names), 'back to the natural delivery');
  assert.equal(describeChange({ id: 's1', direction: { emotion: 'secretive', instruct: 'Close and quiet.', event: 'whisper' } }, names), 'whispered · secretive: Close and quiet.');
  assert.equal(takeMethod({ engine: 'qwen_hybrid', method: 'performance', donor: { take: 't', kind: 'designed', label: 'x' } }), 'performed · a designed donor, transferred');
  assert.equal(takeMethod({ engine: 'qwen_hybrid', method: 'performance', donor: { take: 't', kind: 'event', label: 'x' } }), 'performed · a heard event, transferred');
  assert.equal(takeMethod({ engine: 'qwen_custom_voice', method: 'directed-fallback' }), 'directed · expressive method unavailable');
  assert.equal(takeMethod({ engine: 'qwen' }), 'faithful');
  // natural timing (ADR-0015, ADR-0017): a run-on take says that it goes on past the text; a held moment and a change
  // of tempo have a label; a work that never chose keeps the classic way, the experimental name means natural
  assert.match(takeMethod({ engine: 'qwen_custom_voice', runon: { words: 7, text_end_s: 2.1 } }), /^in full flow · runs on past the text/);
  assert.equal(describeChange({ id: 's1', entry: 'beat' }, names), 'after a held moment');
  assert.equal(describeChange({ id: 's1', tempo: 'heated' }, names), 'from here on heated: nobody waits for the other');
  assert.equal(describeChange({ id: 's1', tempo: null }, names), 'the tempo of the scene again');
  assert.deepEqual(['natural', 'played', 'classic', undefined].map((dialogue) => dialogueTiming({ settings: { dialogue } })), ['natural', 'natural', 'classic', 'classic']);
  assert.equal(stateLabel({ state: { state: 'stale', why: 'interruption' } }), 'Interruption changed');
});

test('The listening queue holds what the screen cannot decide, in reading order, with the passage before it', () => {
  const take = (id, extra = {}) => ({ id, at: '', status: 'ok', duration: 2, screen: { level: 'ok', reasons: [] }, ...extra });
  const segment = (id, pick, state, takes) => ({ id, pick, takes, state: { state: 'ok', ...state } });
  const part = { segments: [
    segment('s1', 'a', {}, [take('a')]),
    segment('s2', 'b', { level: 'warn' }, [take('b', { screen: { level: 'warn', reasons: [{ level: 'warn', code: 'speaker', message: 'Sounds unlike the voice.' }] } })]),
    { id: 's3', pick: null, takes: [], state: { state: 'silent' } },
    segment('s4', 'c', {}, [take('c', { screen: { level: 'ok', reasons: [{ level: 'ear', code: 'expressive', message: 'A whisper: listen.' }] } })]),
    segment('s5', 'd', { heard: 'good' }, [take('d', { reason: 'retake', heard: { verdict: 'good', at: '' } })]),
    segment('s6', 'e', {}, [take('old'), take('e', { reason: 'revise' })]),
    { id: 's7', pick: 'f', takes: [take('f', { screen: { level: 'warn', reasons: [] } })], state: { state: 'stale', why: 'voice' } },
  ] };
  const check = listenQueue(part, 'check');
  assert.deepEqual(check.map((item) => item.segment.id), ['s2', 's4', 's6']);
  assert.equal(check[0].context.take.id, 'a');
  assert.equal(check[1].context.segment.id, 's2'); // the silent passage between them is skipped
  assert.deepEqual(check[0].why, ['Sounds unlike the voice.']);
  assert.deepEqual(check[2].why, ['A new take after your note.']);
  assert.equal(listenSeconds(check), 6);
  assert.deepEqual(listenQueue(part, 'unheard').map((item) => item.segment.id), ['s1', 's2', 's4', 's6']); // heard and outdated picks are left out
  assert.equal(stateLabel({ state: { state: 'ok', level: 'warn', heard: 'again' } }), 'To record again');
  assert.equal(stateLabel({ state: { state: 'ok', level: 'ok', heard: 'good' } }), 'Heard: good');
});

test('Telling, timing, intake and music read the way the companion writes them', async () => {
  assert.equal(describeChange({ id: 's1', entry: 'interrupt' }, {}), 'cuts the line before off');
  assert.equal(describeChange({ id: 's1', entry: null }, {}), 'an ordinary turn');
  assert.equal(intakeSummary({ summary: { join_hyphenated: 12, drop_lines: 3 } }), '12 split words joined · 3 lines removed');
  assert.equal(musicUrl('w 1', 'm01'), '/studio-control/creator/works/w%201/music/m01/audio');
  const calls = [];
  const original = globalThis.fetch;
  globalThis.fetch = async (url, init = {}) => {
    calls.push({ url: String(url), method: init.method, body: init.body });
    return new Response(JSON.stringify({ track: { id: 'm01' }, work: {} }), { status: 200, headers: { 'Content-Type': 'application/json' } });
  };
  try {
    const file = new File([new Uint8Array([1, 2, 3])], 'Theme.mp3', { type: 'audio/mpeg' });
    await creatorApi.importMusic('w', file, { theme: 't01', part: 'p001' });
    await creatorApi.updateScore('w', 'p001', { section: 'a01', patch: { music: false } });
    await creatorApi.scoreIdea('w', 'p001', 'piano only');
    await creatorApi.tidy('w', 'p001', { keep: ['hyphen:abc'] });
  } finally {
    globalThis.fetch = original;
  }
  assert.equal(calls[0].method, 'PUT');
  assert.equal(calls[0].url, '/studio-control/creator/works/w/music?name=Theme.mp3&theme=t01&part=p001');
  assert.ok(calls[0].body instanceof File); // the file is the raw body, not JSON
  assert.equal(calls[1].url, '/studio-control/creator/works/w/parts/p001/score');
  assert.equal(calls[2].url, '/studio-control/creator/works/w/parts/p001/score/idea');
  assert.deepEqual(JSON.parse(calls[3].body), { keep: ['hyphen:abc'] });
});

test('Versions, undo, duplicates and deletion use the documented routes (ADR-0014)', async () => {
  const calls = [];
  const original = globalThis.fetch;
  globalThis.fetch = async (url, init = {}) => {
    calls.push({ url: String(url), method: init.method, body: init.body ? JSON.parse(init.body) : undefined });
    return new Response(JSON.stringify({ versions: [], steps: [], undo: null, redo: null }), { status: 200, headers: { 'Content-Type': 'application/json' } });
  };
  try {
    await creatorApi.history('w');
    await creatorApi.saveVersion('w', { name: 'Good', pinned: true });
    await creatorApi.updateVersion('w', 'v0001', { pinned: false });
    await creatorApi.deleteVersion('w', 'v0001');
    await creatorApi.versionDiff('w', 'v0002');
    await creatorApi.restore('w', { version: 'v0002', aspects: ['voice:alice'] });
    await creatorApi.undo('w');
    await creatorApi.redo('w');
    await creatorApi.earlierVoices('w');
    await creatorApi.inventory('w', 'p002');
    await creatorApi.duplicateWork('w', { title: 'Copy', parts: ['p001'] });
    await creatorApi.purgeWork('w', 'keep');
    await creatorApi.purgePart('w', 'p002', { exports: 'delete', versions: true });
    await creatorApi.deleteExport('w', 'p001', 'c004', 'a b.mp3');
  } finally {
    globalThis.fetch = original;
  }
  const base = '/studio-control/creator/works/w';
  assert.deepEqual(calls.map((call) => `${call.method ?? 'GET'} ${call.url.replace(base, '~')}`), [
    'GET ~/history',
    'POST ~/history/versions',
    'PATCH ~/history/versions/v0001',
    'DELETE ~/history/versions/v0001',
    'GET ~/history/versions/v0002/diff',
    'POST ~/history/restore',
    'POST ~/history/undo',
    'POST ~/history/redo',
    'GET ~/history/voices',
    'GET ~/inventory?part=p002',
    'POST ~/duplicate',
    'DELETE ~?purge=1&exports=keep',
    'DELETE ~/parts/p002?purge=1&exports=delete&versions=1',
    'DELETE ~/parts/p001/cuts/c004/files/a%20b.mp3',
  ]);
  assert.deepEqual(calls[1].body, { name: 'Good', pinned: true });
  assert.deepEqual(calls[5].body, { version: 'v0002', aspects: ['voice:alice'] });
  assert.deepEqual(calls[10].body, { title: 'Copy', parts: ['p001'] });
});

test('The versions panel folds quiet safety points and words what a restore did', () => {
  const version = (id, extra = {}) => ({ id, at: '2026-11-27T10:00:00Z', kind: 'auto', label: 'Before editing', name: '', pinned: false, part: null, reason: '',
    cuts: {}, mixes: [], current: false, parts: ['p001'], ...extra });
  const rows = foldVersions([version('v6'), version('v5'), version('v4'), version('v3', { kind: 'saved', name: 'Good' }), version('v2'), version('v1', { pinned: true })]);
  assert.deepEqual(rows.map((row) => (row.kind === 'one' ? row.version.id : row.versions.map((v) => v.id).join('+'))), ['v6', 'v5+v4', 'v3', 'v2', 'v1']);
  assert.equal(versionTitle(version('v3', { name: 'Good' })), 'Good');
  assert.equal(versionTitle(version('v2')), 'Before editing');

  const grouped = groupDiff([
    { key: 'segment:p001:s0004', kind: 'segment', part: 'p001', part_title: 'One', title: '“…”: take', then: '', now: '', fields: ['take'] },
    { key: 'music:p001', kind: 'music', part: 'p001', part_title: 'One', title: 'Music', then: '', now: '' },
    { key: 'character:mira', kind: 'character', part: null, part_title: null, title: 'Mira: description', then: '', now: '' },
    { key: 'voice:mira', kind: 'voice', part: null, part_title: null, title: 'Voice of Mira', then: 'A', now: 'B' },
    { key: 'work', kind: 'work', part: null, part_title: null, title: 'Work: world', then: '', now: '' },
  ]);
  assert.deepEqual(grouped.cast.map((item) => item.key), ['voice:mira', 'character:mira']);
  assert.deepEqual(grouped.work.map((item) => item.key), ['work']);
  assert.deepEqual(grouped.parts.map((group) => [group.title, group.items.length, group.segments.length]), [['One', 1, 1]]);

  const report = { applied: ['voice:mira'], skipped: [], recreated: [], parts: ['p001'], reused: 12, outdated: 3, mixes: { p001: 'outdated' } };
  assert.equal(restoreMessage(report, 'Mira speaks with A again'),
    'Mira speaks with A again. 12 passages took their earlier take back. 3 passages need a new take: Produce renders only those.');
  assert.equal(restoreMessage({ ...report, reused: 0, outdated: 0, mixes: { p001: 'c020' } }, 'Restore “Good”'), 'Restore “Good”. The mix from then plays again.');
  assert.equal(restoreMessage({ ...report, applied: [] }, 'x'), 'Nothing to restore: that is already your working state.');
  assert.equal(stepTitle({ id: 'e1', label: 'Music level', count: 4 }, 'Undo'), 'Undo: Music level (4 changes)');
  assert.equal(stepTitle(null, 'Redo'), 'Nothing to redo');
  const now = Date.parse('2026-11-27T12:00:00Z');
  assert.equal(relativeTime('2026-11-27T11:59:40Z', now), 'just now');
  assert.equal(relativeTime('2026-11-27T11:48:00Z', now), '12 min ago');
  assert.equal(relativeTime('2026-11-27T09:00:00Z', now), '3 h ago');
});

test('Sound direction: the documented routes, what is silent and why, and the scene view (ADR-0016)', async () => {
  const calls = [];
  const original = globalThis.fetch;
  globalThis.fetch = async (url, init = {}) => {
    calls.push({ url: String(url), method: init.method ?? 'GET', body: typeof init.body === 'string' ? JSON.parse(init.body) : undefined });
    return new Response(JSON.stringify({ job: { id: 'j1', status: 'running' }, created: [] }), { status: 200, headers: { 'Content-Type': 'application/json' } });
  };
  try {
    await creatorApi.soundIdea('w', 'p001', { note: 'only the quiet room' });
    await creatorApi.updateSoundscape('w', 'p001', { event: 'e01', patch: { on: false } });
    await creatorApi.updateSound('w', 'fx01', { query: 'wooden door creak' });
    await creatorApi.findSounds('w', { sound: 'fx01', part: 'p001' });
    await creatorApi.useSound('w', 'fx01', { alternative: 0 });
    await creatorApi.deleteSound('w', 'fx01');
    await creatorApi.soundLibrary();
    await creatorApi.updateWork('w', { settings: { sound: 'auto' } });
  } finally {
    globalThis.fetch = original;
  }
  assert.deepEqual(calls.map((call) => `${call.method} ${call.url.split('/creator')[1]}`), [
    'POST /works/w/parts/p001/sound/idea', 'POST /works/w/parts/p001/sound', 'PATCH /works/w/sounds/fx01', 'POST /works/w/sounds/find',
    'POST /works/w/sounds/fx01/use', 'DELETE /works/w/sounds/fx01', 'GET /sounds', 'PATCH /works/w',
  ]);
  assert.deepEqual(calls[0].body, { note: 'only the quiet room' });
  assert.deepEqual(calls[7].body, { settings: { sound: 'auto' } });
  assert.ok(soundUrl('abc123').endsWith('/creator/sounds/abc123/audio'));
  assert.ok(cutFileUrl('w', 'p001', 'c003', 'without-sound.wav').endsWith('/cuts/c003/files/without-sound.wav'));

  // why an item is silent, in the author's words
  assert.equal(silenceReason({ why_not: 'stance', tier: 2 }), 'heard from “Atmospheric”');
  assert.equal(silenceReason({ why_not: 'stance', tier: 3 }), 'heard from “Cinematic”');
  assert.equal(silenceReason({ why_not: 'waiting' }), 'waiting for a recording');
  assert.equal(silenceReason({ why_not: 'passage' }), 'its passage is muted');
  assert.equal(silenceReason({ why_not: null }), '');

  // what the scene view shows: music sections, places and sounds by the scene of their passage, in the order of the text
  const part = {
    scenes: [{ id: 'sc01', title: 'Café', mood: '', direction: '' }, { id: 'sc02', title: 'Kitchen', mood: '', direction: '' }],
    segments: [{ id: 's0001', scene: 'sc01' }, { id: 's0002', scene: 'sc01' }, { id: 's0003', scene: 'sc02' }, { id: 's0004', scene: 'sc02' }],
    score: { sections: [{ id: 'a01', from: 's0001', music: true }, { id: 'a02', from: 's0003', music: false }] },
  };
  const scape = {
    ambiences: [{ id: 'm01', from: 's0001', sound: 'fx01', plays: true }, { id: 'm02', from: 's0003', sound: 'fx02', plays: false, why_not: 'waiting' }],
    events: [{ id: 'e02', at: 's0004', sound: 'fx04', plays: false, why_not: 'stance', tier: 3 }, { id: 'e01', at: 's0003', sound: 'fx03', plays: true, tier: 1 }],
  };
  const groups = soundByScene(part, scape);
  assert.deepEqual(groups.map((group) => [group.scene.id, group.sections.map((s) => s.id), group.ambiences.map((a) => a.id), group.events.map((e) => e.id)]),
    [['sc01', ['a01'], ['m01'], []], ['sc02', ['a02'], ['m02'], ['e01', 'e02']]]);
  assert.deepEqual(soundByScene(part, undefined).map((group) => group.events.length), [0, 0]);
  // only a sound the part would play now and that has no recording is asked for
  const work = { sounds: [{ id: 'fx01', name: 'Café' }, { id: 'fx02', name: 'Kitchen' }, { id: 'fx04', name: 'Letter' }] };
  assert.deepEqual(missingSounds(work, scape).map((entry) => entry.name), ['Kitchen']);
  assert.deepEqual(missingSounds(work, undefined), []);
});

test('Books: import, the book view, entries, reading, prepare, preview, approvals and rules have their routes (ADR-0018)', async () => {
  const calls = [];
  const original = globalThis.fetch;
  globalThis.fetch = async (url, init = {}) => {
    calls.push({ url: String(url), method: init.method, body: init.body && typeof init.body === 'string' ? JSON.parse(init.body) : init.body });
    return jsonResponse({ job: { id: 'j1', status: 'running' }, work_id: 'w', book: { chapters: [] }, work: { id: 'w' } });
  };
  try {
    await creatorApi.importBook(new File(['PK'], 'A Christmas Carol.epub', { type: 'application/epub+zip' }), { form: 'novel' });
    await creatorApi.book('w');
    await creatorApi.updateEntry('w', 'e002', { include: true });
    await creatorApi.fixInitials('w', { 'cap.gif': 'S' });
    await creatorApi.readBook('w');
    await creatorApi.prepare('w', 'p001', { preview: true });
    await creatorApi.preview('w', 'p001', ['s0004', 's0005']);
    await creatorApi.approveCast('w', 'p001');
    await creatorApi.approvePart('w', 'p001');
    await creatorApi.addRule('w', 'Single quoted words are narration.');
    await creatorApi.applyRules('w');
    await creatorApi.soundIdea('w', 'p001', { note: 'rain', mode: 'scenes', scenes: ['sc02'] });
  } finally {
    globalThis.fetch = original;
  }
  assert.deepEqual(calls.map((call) => `${call.method ?? 'GET'} ${call.url}`), [
    'PUT /studio-control/creator/books?name=A+Christmas+Carol.epub&form=novel',
    'GET /studio-control/creator/works/w/book',
    'PATCH /studio-control/creator/works/w/book/entries/e002',
    'POST /studio-control/creator/works/w/book/initials',
    'POST /studio-control/creator/works/w/book/read',
    'POST /studio-control/creator/works/w/parts/p001/prepare',
    'POST /studio-control/creator/works/w/parts/p001/preview',
    'POST /studio-control/creator/works/w/cast/approve',
    'POST /studio-control/creator/works/w/parts/p001/approve',
    'POST /studio-control/creator/works/w/rules',
    'POST /studio-control/creator/works/w/rules/apply',
    'POST /studio-control/creator/works/w/parts/p001/sound/idea',
  ]);
  assert.deepEqual(calls[3].body, { initials: { 'cap.gif': 'S' } });
  assert.deepEqual(calls[6].body, { segments: ['s0004', 's0005'] });
  assert.deepEqual(calls[7].body, { part: 'p001' });
  assert.deepEqual(calls[11].body, { note: 'rain', mode: 'scenes', scenes: ['sc02'] });
});

test('A book always has one next step: read, prepare, listen, approve - a collection lets you choose', () => {
  const chapter = (part, stage) => ({ part, stage, title: part, entry: part, group: '', summary: '', minutes: 1, unvoiced: [], proposed: [], speakers: 0, running: [], words: 100 });
  const view = (form, chapters, reading = null) => ({ work: {}, jobs: [], book: { form, chapters, reading, people: [], rules: [], entries: [], items: [] } });
  assert.equal(nextBookStep(view('novel', [chapter('p1', 'imported'), chapter('p2', 'imported')])).kind, 'read');
  assert.equal(nextBookStep(view('novel', [chapter('p1', 'imported')], { at: 'x' })).kind, 'prepare');
  const listen = nextBookStep(view('novel', [chapter('p1', 'previewed'), chapter('p2', 'imported')], { at: 'x' }));
  assert.equal(listen.kind, 'review');
  assert.equal(listen.chapter.part, 'p1');
  assert.equal(nextBookStep(view('novel', [chapter('p1', 'approved'), chapter('p2', 'produced')], { at: 'x' })).kind, 'approve');
  assert.equal(nextBookStep(view('novel', [chapter('p1', 'approved')], { at: 'x' })).kind, 'done');
  assert.equal(nextBookStep(view('collection', [chapter('t1', 'imported'), chapter('t2', 'imported')])).kind, 'choose');
  assert.equal(nextBookStep(view('collection', [chapter('t1', 'imported'), chapter('t2', 'prepared')])).chapter.part, 't2');
});

test('Moments and shorts: the documented routes, marking what was just heard, the length a short aims at (ADR-0019)', async () => {
  const calls = [];
  const original = globalThis.fetch;
  globalThis.fetch = async (url, init = {}) => {
    calls.push({ url: String(url), method: init.method, body: init.body ? JSON.parse(init.body) : undefined });
    return jsonResponse({ moment: { id: 'm001' }, marks: [], job: { id: 'j1' }, short: { id: 'sh001' } });
  };
  try {
    await creatorApi.moments('w', 'p001');
    await creatorApi.momentMarks('w', 'p001');
    await creatorApi.addMoment('w', { part: 'p001', segments: ['s0003'], extend: 'm001', heard_in: { cut: 'c004', at: 12.3 } });
    await creatorApi.updateMoment('w', 'm001', { grow: { side: 'after', by: 1 } });
    await creatorApi.findMoments('w', { parts: ['p001'], request: 'the funniest', length: { min: 30, max: 60 } });
    await creatorApi.createShort('w', { idea: 'i001' });
    await creatorApi.updateShort('w', 'sh001', { clip: 'k1', patch: { start_word: 2 } });
    await creatorApi.undoShort('w', 'sh001');
    await creatorApi.refreshShort('w', 'sh001');
    await creatorApi.exportShort('w', 'sh001', ['mp3']);
    await creatorApi.shortVideo('w', 'sh001', 'short');
    await creatorApi.clipWords('w', 'sh001', 'k1');
  } finally {
    globalThis.fetch = original;
  }
  assert.deepEqual(calls.map((call) => `${call.method ?? 'GET'} ${call.url}`), [
    'GET /studio-control/creator/works/w/moments?part=p001',
    'GET /studio-control/creator/works/w/moments?marks=p001',
    'POST /studio-control/creator/works/w/moments',
    'PATCH /studio-control/creator/works/w/moments/m001',
    'POST /studio-control/creator/works/w/moments/find',
    'POST /studio-control/creator/works/w/shorts',
    'PATCH /studio-control/creator/works/w/shorts/sh001',
    'POST /studio-control/creator/works/w/shorts/sh001/undo',
    'POST /studio-control/creator/works/w/shorts/sh001/refresh',
    'POST /studio-control/creator/works/w/shorts/sh001/export',
    'POST /studio-control/creator/works/w/shorts/sh001/video',
    'GET /studio-control/creator/works/w/shorts/sh001/clips/k1/words',
  ]);
  assert.deepEqual(calls[2].body, { part: 'p001', segments: ['s0003'], extend: 'm001', heard_in: { cut: 'c004', at: 12.3 } });
  assert.deepEqual(calls[6].body, { clip: 'k1', patch: { start_word: 2 } });
  assert.equal(shortFileUrl('w', 'sh001', 'c002', 'a b.mp3', true), '/studio-control/creator/works/w/shorts/sh001/cuts/c002/files/a%20b.mp3?download=1');
  assert.equal(momentAudioUrl('w', 'm001'), '/studio-control/creator/works/w/moments/m001/audio');
  // M marks the line heard now - and the one before it when the current one has only just begun
  const order = [{ segment: 's1', start: 0 }, { segment: 's2', start: 4 }, { segment: 's3', start: 9 }];
  assert.deepEqual(markRange(order, 6.5), ['s2']);
  assert.deepEqual(markRange(order, 9.6), ['s2', 's3']);
  assert.deepEqual(markRange(order, 0.2), ['s1']);
  assert.equal(lengthFit(47, { min: 30, max: 60 }), 'fits');
  assert.equal(lengthFit(75, { min: 30, max: 60 }), 'long');
  assert.equal(lengthFit(20, { min: 30, max: 60 }), 'short');
  assert.equal(lengthFit(20, null), null);
  assert.equal(passageQuote('One  two\nthree four five', 12), 'One two…');
});
