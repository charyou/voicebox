import assert from 'node:assert/strict';
import test from 'node:test';

import {
  CreatorError,
  creatorApi,
  cutFileUrl,
  describeChange,
  emotionFamily,
  estimateMinutes,
  formatClock,
  guessIntent,
  intakeSummary,
  musicUrl,
  listenQueue,
  listenSeconds,
  partProgress,
  pickedTake,
  speakerColours,
  stateLabel,
  takeMethod,
  takeUrl,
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
