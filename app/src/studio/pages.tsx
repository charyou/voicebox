import {
  AlertTriangle,
  ArrowDownToLine,
  ArrowRight,
  AudioWaveform,
  Check,
  CircleGauge,
  Clipboard,
  Clock3,
  Copy,
  Download,
  FileUp,
  Flag,
  Gauge,
  LoaderCircle,
  Mic2,
  Play,
  Plus,
  RefreshCw,
  RotateCcw,
  ShieldCheck,
  Trash2,
  TriangleAlert,
  Upload,
  WandSparkles,
  X,
  Zap,
} from 'lucide-react';
import { useCallback, useEffect, useMemo, useState } from 'react';
import { audioUrl, studioApi } from './api';
import { Button, Disclosure, Field, Notice, Pill, SectionTitle } from './components';
import { buildPodcastPrompt, parsePodcastScript, splitTurn } from './podcast';
import type {
  BatchSummary,
  Generation,
  PodcastDraft,
  PreparedPodcastRow,
  Profile,
  RuntimeMetrics,
  SpeakerMapping,
} from './types';

type PageProps = {
  profiles: Profile[];
  history: Generation[];
  runtime: RuntimeMetrics | null;
  recentBatches: BatchSummary[];
  notify: (message: string) => void;
  refresh: () => Promise<void>;
};

const LANGUAGES = ['de', 'en', 'fr', 'es', 'it', 'pt', 'zh', 'ja', 'ko', 'ru'];
const EMPTY_PODCAST: PodcastDraft = {
  step: 1,
  title: '',
  topic: '',
  targetLength: '10–15 minutes',
  tone: 'Natural expert conversation, clear structure, short cold open, practical conclusion.',
  promptSpeakers: [
    { name: 'Host', role: 'Guides the episode and its transitions' },
    { name: 'Guest', role: 'Subject-matter expert' },
  ],
  scriptText: '',
  scriptRows: [],
  mappings: [],
  batchSize: 4,
  mode: 'upstream',
  preparedRows: [],
};

function usePersistentState<T>(key: string, initial: T): [T, (value: T | ((current: T) => T)) => void] {
  const [value, setValue] = useState<T>(() => {
    try {
      const stored = localStorage.getItem(key);
      return stored ? (JSON.parse(stored) as T) : initial;
    } catch {
      return initial;
    }
  });
  const update = useCallback((next: T | ((current: T) => T)) => {
    setValue((current) => {
      const resolved = typeof next === 'function' ? (next as (current: T) => T)(current) : next;
      localStorage.setItem(key, JSON.stringify(resolved));
      return resolved;
    });
  }, [key]);
  return [value, update];
}

function formatNumber(value?: number | null, digits = 1): string {
  return value == null ? '—' : value.toFixed(digits);
}

function statusTone(status: string): string {
  if (status === 'completed') return 'success';
  if (status === 'failed') return 'danger';
  return 'active';
}

function ProfileSelect({ profiles, value, onChange, label = 'Voice profile' }: {
  profiles: Profile[];
  value: string;
  onChange: (value: string) => void;
  label?: string;
}) {
  return (
    <Field label={label}>
      <select value={value} onChange={(event) => onChange(event.target.value)}>
        <option value="">Choose a cloned voice</option>
        {profiles.map((profile) => <option key={profile.id} value={profile.id}>{profile.name}</option>)}
      </select>
    </Field>
  );
}

function LanguageSelect({ value, onChange, label = 'Language' }: {
  value: string;
  onChange: (value: string) => void;
  label?: string;
}) {
  return (
    <Field label={label}>
      <select value={value} onChange={(event) => onChange(event.target.value)}>
        {LANGUAGES.map((language) => <option key={language}>{language}</option>)}
      </select>
    </Field>
  );
}

function GenerationCard({ generation, compact = false, notify, onRefresh }: {
  generation: Generation;
  compact?: boolean;
  notify: (message: string) => void;
  onRefresh: () => Promise<void>;
}) {
  const performance = generation.performance;
  const retry = async () => {
    try {
      await studioApi.retry(generation.id);
      notify('Generation queued again.');
      await onRefresh();
    } catch (error) {
      notify(error instanceof Error ? error.message : 'Retry failed.');
    }
  };
  const flag = async () => {
    try {
      await studioApi.flag(generation.id);
      notify('Output added to the shared reproducibility log.');
    } catch (error) {
      notify(error instanceof Error ? error.message : 'Could not flag output.');
    }
  };
  return (
    <article className={`generation-card ${compact ? 'compact' : ''}`}>
      <div className="generation-head">
        <div className="voice-avatar">{(generation.profile_name || '?').slice(0, 1).toUpperCase()}</div>
        <div>
          <strong>{generation.profile_name || 'Voice'}</strong>
          <span>{new Date(generation.created_at).toLocaleString()} · {generation.language}</span>
        </div>
        <Pill tone={statusTone(generation.status)}>{generation.status.replace('_', ' ')}</Pill>
      </div>
      <p>{generation.text}</p>
      {generation.status === 'completed' && (
        <audio controls preload="none" src={audioUrl(generation.id)} />
      )}
      {generation.error && <div className="inline-error"><AlertTriangle size={15} /> {generation.error}</div>}
      <div className="generation-meta">
        <span><Clock3 size={14} /> {formatNumber(generation.duration)} s audio</span>
        <span><Gauge size={14} /> {formatNumber(performance?.inference_ms_per_frame)} ms/frame</span>
        <span>RTF {formatNumber(performance?.inference_rtf, 2)}</span>
        <span>{generation.optimization_mode || 'upstream'} → {generation.optimization_selected || 'pending'}</span>
      </div>
      <div className="card-actions">
        {generation.status === 'failed' && <Button variant="ghost" onClick={retry}><RotateCcw size={15} /> Retry</Button>}
        {generation.status === 'completed' && <Button variant="ghost" onClick={flag}><Flag size={15} /> Flag</Button>}
        {generation.status === 'completed' && (
          <a className="studio-button ghost" href={audioUrl(generation.id)} download><Download size={15} /> WAV</a>
        )}
      </div>
      {!!generation.runtime_events?.length && (
        <Disclosure title="Runtime events" summary={`${generation.runtime_events.length} diagnostic event(s)`}>
          <ul className="event-list">{generation.runtime_events.map((event) => <li key={event}>{event}</li>)}</ul>
        </Disclosure>
      )}
    </article>
  );
}

export function CreatePage({ profiles, history, notify, refresh }: PageProps) {
  const [profileId, setProfileId] = useState(profiles[0]?.id || '');
  const [text, setText] = usePersistentState('voicebox-studio-create-text', '');
  const [language, setLanguage] = useState('de');
  const [mode, setMode] = useState('upstream');
  const [seed, setSeed] = useState(42);
  const [chunking, setChunking] = useState(true);
  const [chunkChars, setChunkChars] = useState(800);
  const [crossfade, setCrossfade] = useState(50);
  const [normalize, setNormalize] = useState(true);
  const [pending, setPending] = useState(false);
  const [submittedId, setSubmittedId] = useState<string | null>(null);

  useEffect(() => {
    if (!profileId && profiles[0]) setProfileId(profiles[0].id);
  }, [profileId, profiles]);
  const submitted = history.find((generation) => generation.id === submittedId);
  const submit = async () => {
    if (!profileId || !text.trim()) return notify('Choose a voice and enter text first.');
    setPending(true);
    try {
      const generation = await studioApi.generate({
        profile_id: profileId,
        text: text.trim(),
        language,
        seed,
        optimization_mode: mode,
        max_chunk_chars: chunking ? chunkChars : 5000,
        crossfade_ms: chunking ? crossfade : 0,
        normalize,
      });
      setSubmittedId(generation.id);
      notify('Generation queued in the shared backend.');
      await refresh();
    } catch (error) {
      notify(error instanceof Error ? error.message : 'Generation failed to queue.');
    } finally {
      setPending(false);
    }
  };
  return (
    <div className="page-grid create-grid">
      <section>
        <SectionTitle
          eyebrow="Create"
          title="Turn text into a voice"
          description="A focused path for everyday synthesis. Safe settings stay out of your way; research controls are available when you need them."
        />
        <div className="studio-card composer-card">
          <div className="composer-topline">
            <ProfileSelect profiles={profiles} value={profileId} onChange={setProfileId} />
            <LanguageSelect value={language} onChange={setLanguage} />
          </div>
          <Field label="Script" hint={`${text.length.toLocaleString()} characters`}>
            <textarea
              className="hero-textarea"
              value={text}
              onChange={(event) => setText(event.target.value)}
              placeholder="Write or paste the words you want this voice to say…"
            />
          </Field>
          <div className="composer-footer">
            <div className="quality-lock"><ShieldCheck size={16} /><span><strong>Safe reference</strong>Upstream quality path</span></div>
            <Button variant="primary" onClick={submit} disabled={pending || !profiles.length}>
              {pending ? <LoaderCircle className="spin" size={17} /> : <Play size={17} fill="currentColor" />}
              Generate audio
            </Button>
          </div>
        </div>
        <Disclosure title="Advanced controls" summary="Chunking, crossfade, seed, normalization and research mode">
          <div className="control-grid four">
            <Field label="Execution mode">
              <select value={mode} onChange={(event) => setMode(event.target.value)}>
                <option value="upstream">Upstream · safe</option>
                <option value="fast">Fast · experimental</option>
                <option value="graph">Graph · known omissions</option>
              </select>
            </Field>
            <Field label="Seed"><input type="number" value={seed} min={0} onChange={(event) => setSeed(Number(event.target.value))} /></Field>
            <Field label="Max chunk characters"><input type="number" value={chunkChars} min={100} max={5000} disabled={!chunking} onChange={(event) => setChunkChars(Number(event.target.value))} /></Field>
            <Field label="Crossfade (ms)"><input type="number" value={crossfade} min={0} max={500} disabled={!chunking} onChange={(event) => setCrossfade(Number(event.target.value))} /></Field>
          </div>
          <div className="toggle-row">
            <label><input type="checkbox" checked={chunking} onChange={(event) => setChunking(event.target.checked)} /><span>Automatic long-form chunking</span></label>
            <label><input type="checkbox" checked={normalize} onChange={(event) => setNormalize(event.target.checked)} /><span>Normalize output</span></label>
          </div>
          {mode !== 'upstream' && <Notice tone="warning">Fast is incompletely qualified. Graph measured 2.04–2.31× faster but reproduced severe spoken-text omissions.</Notice>}
        </Disclosure>
      </section>
      <aside className="result-column">
        <div className="aside-heading"><span className="eyebrow">Current output</span><strong>Listen and inspect</strong></div>
        {submitted ? <GenerationCard generation={submitted} notify={notify} onRefresh={refresh} /> : (
          <div className="empty-result"><AudioWaveform size={34} /><strong>Your next take appears here</strong><p>Audio, timing and fallback details update from backend history—even after a reload.</p></div>
        )}
      </aside>
    </div>
  );
}

export function HistoryPage({ history, total, notify, refresh }: PageProps & { total: number }) {
  const [filter, setFilter] = useState('all');
  const visible = history.filter((generation) => filter === 'all' || generation.status === filter);
  return (
    <section>
      <SectionTitle
        eyebrow="History"
        title="Every generation, one timeline"
        description={`${total.toLocaleString()} persisted backend records. Playback and status survive Studio reloads.`}
        action={<div className="segmented"><button className={filter === 'all' ? 'active' : ''} onClick={() => setFilter('all')}>All</button><button className={filter === 'completed' ? 'active' : ''} onClick={() => setFilter('completed')}>Complete</button><button className={filter === 'failed' ? 'active' : ''} onClick={() => setFilter('failed')}>Failed</button></div>}
      />
      <div className="history-grid">
        {visible.map((generation) => <GenerationCard key={generation.id} generation={generation} compact notify={notify} onRefresh={refresh} />)}
        {!visible.length && <div className="empty-result"><Clock3 size={30} /><strong>No matching generations</strong></div>}
      </div>
    </section>
  );
}

export function VoicesPage({ profiles, notify, refresh }: PageProps) {
  const [name, setName] = useState('');
  const [language, setLanguage] = useState('de');
  const [file, setFile] = useState<File | null>(null);
  const [transcript, setTranscript] = useState('');
  const [pending, setPending] = useState(false);
  const create = async () => {
    if (!name.trim() || !file || !transcript.trim()) return notify('Name, reference audio and exact transcript are required.');
    setPending(true);
    try {
      const profile = await studioApi.createProfile(name.trim(), language);
      await studioApi.addSample(profile.id, file, transcript.trim());
      setName(''); setFile(null); setTranscript('');
      notify(`Voice “${profile.name}” is ready.`);
      await refresh();
    } catch (error) {
      notify(error instanceof Error ? error.message : 'Voice creation failed.');
    } finally {
      setPending(false);
    }
  };
  return (
    <section>
      <SectionTitle eyebrow="Voice library" title="Persistent cloned voices" description="The same profiles and exact reference transcripts used by Voicebox, Podcast and every batch workflow." />
      <div className="voice-layout">
        <div className="voice-grid">
          {profiles.map((profile) => (
            <article className="voice-card" key={profile.id}>
              <div className="voice-orb">{profile.name.slice(0, 1).toUpperCase()}</div>
              <div><strong>{profile.name}</strong><span>{profile.language} · {profile.sample_count || 0} samples</span></div>
              <Pill tone="success">Qwen clone</Pill>
            </article>
          ))}
        </div>
        <aside className="studio-card voice-create">
          <span className="eyebrow">New voice</span><h2>Add a clean reference</h2>
          <Field label="Voice name"><input value={name} onChange={(event) => setName(event.target.value)} placeholder="e.g. German narrator" /></Field>
          <LanguageSelect value={language} onChange={setLanguage} label="Sample language" />
          <label className="file-drop"><Upload size={21} /><strong>{file?.name || 'Choose reference audio'}</strong><span>WAV, MP3, FLAC or M4A</span><input type="file" accept="audio/*" onChange={(event) => setFile(event.target.files?.[0] || null)} /></label>
          <Field label="Exact spoken transcript" hint="Include every audible word, hesitation and repetition."><textarea value={transcript} onChange={(event) => setTranscript(event.target.value)} rows={5} /></Field>
          <Button variant="primary" onClick={create} disabled={pending}>{pending ? <LoaderCircle className="spin" size={16} /> : <Plus size={16} />} Create voice</Button>
        </aside>
      </div>
    </section>
  );
}

export function BatchPage({ profiles, recentBatches, notify, refresh }: PageProps) {
  const [profileId, setProfileId] = useState(profiles[0]?.id || '');
  const [template, setTemplate] = usePersistentState('voicebox-studio-batch-template', 'Hello {value}, this is a Voicebox batch test.');
  const [values, setValues] = usePersistentState('voicebox-studio-batch-values', 'Ada\nGrace\nMargaret\nKatherine');
  const [language, setLanguage] = useState('en');
  const [batchSize, setBatchSize] = useState(4);
  const [mode, setMode] = useState('upstream');
  const [pending, setPending] = useState(false);
  const preview = useMemo(() => values.split(/\r?\n/).map((value) => value.trim()).filter(Boolean).map((value) => template.split('{value}').join(value)), [template, values]);
  useEffect(() => {
    if (!profileId && profiles[0]) setProfileId(profiles[0].id);
  }, [profileId, profiles]);
  const run = async () => {
    if (!profileId || !preview.length) return notify('Choose a voice and add at least one value.');
    setPending(true);
    try {
      const queued = await studioApi.generateBatch(
        preview.map((text) => ({ profile_id: profileId, text, language, seed: 42 })),
        { batchSize, mode, source: 'studio_batch' },
      );
      localStorage.setItem('voicebox-studio-last-batch', queued.batch_id);
      notify(`${preview.length} rows queued as B${batchSize}.`);
      await refresh();
    } catch (error) {
      notify(error instanceof Error ? error.message : 'Batch could not be queued.');
    } finally {
      setPending(false);
    }
  };
  return (
    <section>
      <SectionTitle eyebrow="Batch production" title="One voice, many outputs" description="Preview a template once, then use the shared prepared voice across a real Qwen tensor batch." />
      <div className="batch-layout">
        <div className="studio-card">
          <div className="control-grid three">
            <ProfileSelect profiles={profiles} value={profileId} onChange={setProfileId} />
            <LanguageSelect value={language} onChange={setLanguage} />
            <Field label="Tensor batch size">
              <select value={batchSize} onChange={(event) => setBatchSize(Number(event.target.value))}>
                <option value={1}>B1 · scalar reference</option><option value={2}>B2 · qualified</option><option value={4}>B4 · qualified maximum</option>
                <option value={6}>B6 · experimental</option><option value={8}>B8 · experimental</option>
              </select>
            </Field>
          </div>
          <Field label="Template" hint="Use {value} where each row should be inserted."><textarea rows={4} value={template} onChange={(event) => setTemplate(event.target.value)} /></Field>
          <Field label="Values" hint={`${preview.length} output rows`}><textarea rows={8} value={values} onChange={(event) => setValues(event.target.value)} /></Field>
          <Disclosure title="Execution details" summary="Mode and scheduling">
            <div className="control-grid two"><Field label="Optimization mode"><select value={mode} onChange={(event) => setMode(event.target.value)}><option value="upstream">Upstream · safe</option><option value="graph">Graph · research only</option></select></Field></div>
          </Disclosure>
          {batchSize > 4 ? <Notice tone="warning">B6/B8 are shape experiments, not qualified settings. Monitor VRAM and failures. B4 is the largest measured configuration, not a model hard limit.</Notice> : (
            <Notice tone="success">B2 and B4 measured 1.78× and 2.77× aggregate throughput in the bounded same-voice screen. This does not improve interactive latency or TTFA.</Notice>
          )}
          <Button variant="primary" onClick={run} disabled={pending}>{pending ? <LoaderCircle className="spin" size={16} /> : <Zap size={16} />} Queue {preview.length || 0} outputs</Button>
        </div>
        <aside className="batch-preview">
          <div className="aside-heading"><span className="eyebrow">Preview</span><strong>Expanded rows</strong></div>
          <div className="preview-list">{preview.slice(0, 20).map((text, index) => <div key={`${index}-${text}`}><span>{String(index + 1).padStart(2, '0')}</span><p>{text}</p></div>)}</div>
          {preview.length > 20 && <p className="muted-copy">+ {preview.length - 20} additional rows</p>}
          <div className="recent-batches"><span className="eyebrow">Recent batch jobs</span>{recentBatches.filter((item) => item.source === 'studio_batch').slice(0, 4).map((batch) => <div key={batch.batch_id}><strong>{batch.completed}/{batch.total}</strong><span>Batched outputs</span><Pill tone={batch.failed ? 'danger' : batch.active ? 'active' : 'success'}>{batch.active ? 'running' : batch.failed ? `${batch.failed} failed` : 'complete'}</Pill></div>)}</div>
        </aside>
      </div>
    </section>
  );
}

const RESEARCH_PRESETS = [
  { id: 'safe', name: 'Safe reference', mode: 'upstream', batch: 1, chunk: false, risk: 'Low', speed: '156–166 ms/frame baseline', detail: 'Quality-safe upstream scalar path.' },
  { id: 'throughput', name: 'Qualified throughput', mode: 'upstream', batch: 4, chunk: false, risk: 'Medium', speed: '2.77× aggregate', detail: 'B4 bounded same-voice screen; broader listening remains open.' },
  { id: 'chunk', name: 'Long-form chunk study', mode: 'upstream', batch: 2, chunk: true, risk: 'Medium', speed: '1.40× long diagnostic', detail: 'Two padded chunks; splice/prosody listening remains open.' },
  { id: 'graph', name: 'Graph mechanism', mode: 'graph', batch: 1, chunk: false, risk: 'Critical', speed: '2.04–2.31×', detail: 'Known severe omissions. Controlled A/B research only.' },
] as const;

export function ResearchPage({ profiles, notify, refresh }: PageProps) {
  const [profileId, setProfileId] = useState(profiles[0]?.id || '');
  const [texts, setTexts] = usePersistentState('voicebox-studio-research-texts', 'This is a controlled Voicebox research generation.');
  const [language, setLanguage] = useState('en');
  const [mode, setMode] = useState('upstream');
  const [batchSize, setBatchSize] = useState(1);
  const [chunking, setChunking] = useState(false);
  const [chunkChars, setChunkChars] = useState(800);
  const [crossfade, setCrossfade] = useState(50);
  const [seed, setSeed] = useState(42);
  const [pending, setPending] = useState(false);
  useEffect(() => { if (!profileId && profiles[0]) setProfileId(profiles[0].id); }, [profileId, profiles]);
  const rows = useMemo(() => {
    const source = texts.split(/\r?\n/).map((text) => text.trim()).filter(Boolean);
    return chunking ? source.flatMap((text) => splitTurn(text, chunkChars)) : source;
  }, [chunkChars, chunking, texts]);
  const risk = mode === 'graph' ? 'Critical · known omissions' : batchSize > 4 ? 'High · unqualified shape' : chunking ? 'Medium · splice/prosody open' : batchSize > 1 ? 'Medium · throughput quality gate open' : 'Low · safe baseline';
  const applyPreset = (preset: (typeof RESEARCH_PRESETS)[number]) => { setMode(preset.mode); setBatchSize(preset.batch); setChunking(preset.chunk); notify(`${preset.name} loaded.`); };
  const run = async () => {
    if (!profileId || !rows.length) return notify('Choose a voice and enter at least one text row.');
    setPending(true);
    try {
      if (rows.length === 1 && batchSize === 1) {
        await studioApi.generate({ profile_id: profileId, text: rows[0], language, seed, optimization_mode: mode, max_chunk_chars: chunking ? chunkChars : 5000, crossfade_ms: chunking ? crossfade : 0, normalize: true });
      } else {
        await studioApi.generateBatch(rows.map((text) => ({ profile_id: profileId, text, language, seed })), { batchSize, mode, source: 'studio_research' });
      }
      notify(`Research run queued: ${rows.length} row(s), B${batchSize}, ${mode}.`);
      await refresh();
    } catch (error) {
      notify(error instanceof Error ? error.message : 'Research run failed to queue.');
    } finally { setPending(false); }
  };
  return (
    <section>
      <SectionTitle eyebrow="Research harness" title="Compose a test configuration" description="Start from a documented recipe or combine batching and chunking deliberately. Every speed label maps to an actual benchmark result." />
      <div className="preset-grid">{RESEARCH_PRESETS.map((preset) => <button key={preset.id} onClick={() => applyPreset(preset)} className={mode === preset.mode && batchSize === preset.batch && chunking === preset.chunk ? 'selected' : ''}><div><CircleGauge size={20} /><Pill tone={preset.risk === 'Low' ? 'success' : preset.risk === 'Critical' ? 'danger' : 'warning'}>{preset.risk} risk</Pill></div><strong>{preset.name}</strong><span>{preset.speed}</span><p>{preset.detail}</p></button>)}</div>
      <div className="research-layout">
        <div className="studio-card">
          <div className="control-grid four"><ProfileSelect profiles={profiles} value={profileId} onChange={setProfileId} /><LanguageSelect value={language} onChange={setLanguage} /><Field label="Mode"><select value={mode} onChange={(event) => setMode(event.target.value)}><option value="upstream">Upstream</option><option value="graph">Graph research</option></select></Field><Field label="Batch"><select value={batchSize} onChange={(event) => setBatchSize(Number(event.target.value))}>{[1, 2, 4, 6, 8].map((size) => <option key={size} value={size}>B{size}{size > 4 ? ' · experimental' : ''}</option>)}</select></Field></div>
          <Field label="Input rows" hint={`${rows.length} rendered row(s) after optional splitting`}><textarea rows={9} value={texts} onChange={(event) => setTexts(event.target.value)} /></Field>
          <div className="toggle-row"><label><input type="checkbox" checked={chunking} onChange={(event) => setChunking(event.target.checked)} /><span>Split long rows before tensor batching</span></label></div>
          {chunking && <div className="control-grid three"><Field label="Chunk characters"><input type="number" min={100} max={5000} value={chunkChars} onChange={(event) => setChunkChars(Number(event.target.value))} /></Field><Field label="Crossfade ms"><input type="number" min={0} max={500} value={crossfade} onChange={(event) => setCrossfade(Number(event.target.value))} /></Field><Field label="Seed"><input type="number" min={0} value={seed} onChange={(event) => setSeed(Number(event.target.value))} /></Field></div>}
          <Button variant="primary" onClick={run} disabled={pending}>{pending ? <LoaderCircle className="spin" size={16} /> : <WandSparkles size={16} />} Run configuration</Button>
        </div>
        <aside className="risk-panel"><span className="eyebrow">Assessment</span><h2>{risk}</h2><div className="assessment-row"><strong>Batching</strong><span>{batchSize === 1 ? 'Scalar reference' : batchSize <= 4 ? `B${batchSize} supported` : `B${batchSize} experimental`}</span></div><div className="assessment-row"><strong>Chunking</strong><span>{chunking ? `${chunkChars} chars · ${crossfade} ms fade` : 'Disabled'}</span></div><div className="assessment-row"><strong>Claim boundary</strong><span>{mode === 'graph' ? 'Mechanism speed only; quality failed' : chunking ? 'Long two-chunk diagnostic only' : batchSize > 1 ? 'Aggregate throughput, not latency' : 'Production baseline'}</span></div><Notice tone={mode === 'graph' || batchSize > 4 ? 'warning' : 'info'}>Combining options does not combine their published speedups. The result must be measured as a new configuration.</Notice></aside>
      </div>
    </section>
  );
}

function PromptStudio({ draft, setDraft, notify }: {
  draft: PodcastDraft;
  setDraft: (value: PodcastDraft | ((current: PodcastDraft) => PodcastDraft)) => void;
  notify: (message: string) => void;
}) {
  const [prompt, setPrompt] = useState('');
  const updateSpeaker = (index: number, field: 'name' | 'role', value: string) => setDraft((current) => ({
    ...current,
    promptSpeakers: current.promptSpeakers.map((speaker, speakerIndex) => speakerIndex === index ? { ...speaker, [field]: value } : speaker),
  }));
  const createPrompt = () => {
    try {
      setPrompt(buildPodcastPrompt({ topic: draft.topic, targetLength: draft.targetLength, tone: draft.tone, speakers: draft.promptSpeakers }));
    } catch (error) { notify(error instanceof Error ? error.message : 'Could not build the prompt.'); }
  };
  const copy = async () => {
    if (!prompt) createPrompt();
    const value = prompt || buildPodcastPrompt({ topic: draft.topic, targetLength: draft.targetLength, tone: draft.tone, speakers: draft.promptSpeakers });
    await navigator.clipboard.writeText(value);
    notify('LLM prompt copied.');
  };
  return (
    <div className="prompt-layout">
      <div className="studio-card prompt-editor">
        <Notice tone="info"><strong>This step is editorial only.</strong> It creates no Voicebox profiles and embeds no voice IDs. The imported script later defines the production cast.</Notice>
        <div className="control-grid two"><Field label="Episode title"><input value={draft.title} onChange={(event) => setDraft((current) => ({ ...current, title: event.target.value }))} placeholder="Working title" /></Field><Field label="Target length"><input value={draft.targetLength} onChange={(event) => setDraft((current) => ({ ...current, targetLength: event.target.value }))} /></Field></div>
        <Field label="Topic and editorial angle"><textarea rows={4} value={draft.topic} onChange={(event) => setDraft((current) => ({ ...current, topic: event.target.value }))} placeholder="What should this episode discover, explain or debate?" /></Field>
        <Field label="Tone and format"><textarea rows={3} value={draft.tone} onChange={(event) => setDraft((current) => ({ ...current, tone: event.target.value }))} /></Field>
        <div className="speaker-briefs">
          <div className="speaker-brief-heading"><span className="eyebrow">Script identities</span><Button variant="ghost" onClick={() => setDraft((current) => ({ ...current, promptSpeakers: [...current.promptSpeakers, { name: '', role: '' }].slice(0, 8) }))}><Plus size={15} /> Add speaker</Button></div>
          {draft.promptSpeakers.map((speaker, index) => <div className="speaker-brief" key={`brief-${index}`}><span>{String(index + 1).padStart(2, '0')}</span><input aria-label={`Speaker ${index + 1} name`} value={speaker.name} onChange={(event) => updateSpeaker(index, 'name', event.target.value)} placeholder="Name" /><input aria-label={`Speaker ${index + 1} role`} value={speaker.role} onChange={(event) => updateSpeaker(index, 'role', event.target.value)} placeholder="Editorial role" /><button aria-label="Remove speaker" onClick={() => setDraft((current) => ({ ...current, promptSpeakers: current.promptSpeakers.filter((_, speakerIndex) => speakerIndex !== index) }))}><X size={15} /></button></div>)}
        </div>
        <div className="form-actions"><Button onClick={createPrompt}><WandSparkles size={16} /> Build prompt</Button><Button variant="primary" onClick={copy}><Copy size={16} /> Copy for LLM</Button></div>
      </div>
      <aside className="prompt-output"><div className="aside-heading"><span className="eyebrow">LLM handoff</span><strong>Portable script prompt</strong></div>{prompt ? <pre>{prompt}</pre> : <div className="empty-result"><Clipboard size={31} /><strong>No prompt built yet</strong><p>Voice mapping happens only after a script comes back.</p></div>}</aside>
    </div>
  );
}

function PodcastStepper({ step, onStep }: { step: number; onStep: (step: number) => void }) {
  const steps = ['Import script', 'Map voices', 'Review', 'Render'];
  return <div className="podcast-stepper">{steps.map((label, index) => { const number = index + 1; return <button key={label} className={step === number ? 'active' : step > number ? 'complete' : ''} onClick={() => onStep(number)}><i>{step > number ? <Check size={14} /> : number}</i><span>{label}</span></button>; })}</div>;
}

export function PodcastPage({ profiles, recentBatches, notify, refresh }: PageProps) {
  const [view, setView] = usePersistentState<'prompt' | 'produce'>('voicebox-studio-podcast-view', 'prompt');
  const [draft, setDraft] = usePersistentState<PodcastDraft>('voicebox-studio-podcast-draft-v2', EMPTY_PODCAST);
  const [busy, setBusy] = useState(false);
  const [exporting, setExporting] = useState(false);

  const updateFromScript = () => {
    try {
      const rows = parsePodcastScript(draft.scriptText).sort((left, right) => left.sourceOrder - right.sourceOrder);
      const speakers = [...new Set(rows.map((row) => row.speaker))];
      const existing = new Map(draft.mappings.map((mapping) => [mapping.speaker, mapping]));
      const mappings = speakers.map((speaker) => existing.get(speaker) || { speaker, profileId: '', defaultLanguage: 'de' });
      setDraft((current) => ({ ...current, scriptRows: rows, mappings, step: 2, preparedRows: [], batchId: undefined, jobId: undefined }));
      notify(`${rows.length} turns and ${speakers.length} speakers detected.`);
    } catch (error) { notify(error instanceof Error ? error.message : 'Script could not be parsed.'); }
  };

  const readFile = async (file?: File) => {
    if (!file) return;
    const scriptText = await file.text();
    setDraft((current) => ({ ...current, scriptText }));
    notify(`${file.name} imported. Review and detect its speakers.`);
  };

  const setMapping = (speaker: string, patch: Partial<SpeakerMapping>) => setDraft((current) => ({
    ...current,
    mappings: current.mappings.map((mapping) => mapping.speaker === speaker ? { ...mapping, ...patch } : mapping),
  }));

  const prepareRows = (): PreparedPodcastRow[] => {
    const mappingBySpeaker = new Map(draft.mappings.map((mapping) => [mapping.speaker, mapping]));
    const rows: PreparedPodcastRow[] = [];
    for (const source of draft.scriptRows) {
      const mapping = mappingBySpeaker.get(source.speaker);
      if (!mapping?.profileId) throw new Error(`Choose a voice profile for ${source.speaker}.`);
      const chunks = splitTurn(source.text, 800);
      chunks.forEach((text, chunkIndex) => rows.push({
        ...source,
        order: rows.length + 1,
        text,
        profileId: mapping.profileId,
        language: source.language || mapping.defaultLanguage,
        pauseMs: chunkIndex === chunks.length - 1 ? source.pauseMs : 120,
        status: 'ready',
      }));
    }
    return rows;
  };

  const goToReview = () => {
    try { setDraft((current) => ({ ...current, preparedRows: prepareRows(), step: 3 })); }
    catch (error) { notify(error instanceof Error ? error.message : 'Voice mapping is incomplete.'); }
  };

  const render = async () => {
    let rows: PreparedPodcastRow[];
    try { rows = prepareRows(); } catch (error) { return notify(error instanceof Error ? error.message : 'Podcast is not ready.'); }
    if (rows.length > 500) return notify(`This script expands to ${rows.length} chunks. The resumable job limit is 500.`);
    setBusy(true);
    try {
      const queued = await studioApi.generateBatch(rows.map((row) => ({ profile_id: row.profileId, text: row.text, language: row.language, seed: 42 })), { batchSize: draft.batchSize, mode: draft.mode, source: 'studio_podcast' });
      const preparedRows = rows.map((row, index) => ({ ...row, generationId: queued.generations[index].id, status: queued.generations[index].status }));
      setDraft((current) => ({ ...current, step: 4, jobId: current.jobId || crypto.randomUUID(), batchId: queued.batch_id, preparedRows }));
      notify(`${rows.length} podcast chunks queued. The workflow can now survive a reload.`);
      await refresh();
    } catch (error) { notify(error instanceof Error ? error.message : 'Podcast render could not be queued.'); }
    finally { setBusy(false); }
  };

  useEffect(() => {
    if (!draft.batchId || draft.step !== 4) return;
    let cancelled = false;
    const poll = async () => {
      try {
        const batch = await studioApi.batch(draft.batchId as string);
        if (cancelled) return;
        setDraft((current) => ({ ...current, preparedRows: current.preparedRows.map((row, index) => {
          const generation = batch.items.find((item) => item.batch_index === index) || batch.items[index];
          return generation ? { ...row, generationId: generation.id, status: generation.status, error: generation.error } : row;
        }) }));
      } catch { /* backend may still be starting */ }
    };
    void poll();
    const timer = window.setInterval(() => void poll(), 2200);
    return () => { cancelled = true; window.clearInterval(timer); };
  }, [draft.batchId, draft.step, setDraft]);

  const completed = draft.preparedRows.filter((row) => row.status === 'completed').length;
  const failed = draft.preparedRows.filter((row) => row.status === 'failed').length;
  const allComplete = draft.preparedRows.length > 0 && completed === draft.preparedRows.length;
  const exportPodcast = async () => {
    if (!allComplete) return notify('Every turn must complete before export.');
    setExporting(true);
    try {
      const blob = await studioApi.podcastExport(draft);
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement('a'); anchor.href = url; anchor.download = `${draft.title || 'voicebox-podcast'}.zip`; anchor.click(); URL.revokeObjectURL(url);
      notify('Podcast master and source bundle exported.');
    } catch (error) { notify(error instanceof Error ? error.message : 'Podcast export failed.'); }
    finally { setExporting(false); }
  };
  const cancel = async () => {
    if (!draft.batchId) return;
    try { await studioApi.cancelBatch(draft.batchId, draft.preparedRows.map((row) => row.generationId).filter((id): id is string => Boolean(id))); notify('Podcast cancellation requested.'); }
    catch (error) { notify(error instanceof Error ? error.message : 'Cancellation failed.'); }
  };
  const reset = () => { setDraft({ ...EMPTY_PODCAST }); notify('Podcast production draft reset.'); };

  return (
    <section>
      <SectionTitle eyebrow="Podcast studio" title="From editorial brief to mastered episode" description="Prompt creation and TTS production are independent. Import any compatible script, then map its speakers to local voices." action={<div className="segmented large"><button className={view === 'prompt' ? 'active' : ''} onClick={() => setView('prompt')}><WandSparkles size={15} /> Prompt brief</button><button className={view === 'produce' ? 'active' : ''} onClick={() => setView('produce')}><Mic2 size={15} /> Produce script</button></div>} />
      {view === 'prompt' ? <PromptStudio draft={draft} setDraft={setDraft} notify={notify} /> : (
        <div className="podcast-production">
          <div className="podcast-toolbar"><PodcastStepper step={draft.step} onStep={(step) => setDraft((current) => ({ ...current, step }))} /><Button variant="ghost" onClick={reset}><Trash2 size={15} /> Reset draft</Button></div>
          {draft.step === 1 && <div className="studio-card script-import"><div className="step-heading"><i>1</i><div><h2>Import the production script</h2><p>CSV owns speaker names, turn order, text, optional pause and optional row language.</p></div></div><div className="script-source"><Field label="Paste CSV or speaker-labelled text"><textarea rows={16} value={draft.scriptText} onChange={(event) => setDraft((current) => ({ ...current, scriptText: event.target.value }))} placeholder={'order,speaker,text,pause_ms,language\n1,Host,"Welcome to the show",350,en'} /></Field><aside><label className="file-drop tall"><FileUp size={24} /><strong>Import script file</strong><span>CSV or UTF-8 text</span><input type="file" accept=".csv,.txt,text/csv,text/plain" onChange={(event) => void readFile(event.target.files?.[0])} /></label><Notice tone="info">Row language is optional. A blank value uses that speaker’s production default.</Notice></aside></div><div className="form-actions"><Button variant="primary" onClick={updateFromScript}>Detect speakers <ArrowRight size={16} /></Button></div></div>}
          {draft.step === 2 && <div className="studio-card"><div className="step-heading"><i>2</i><div><h2>Cast the detected speakers</h2><p>Voice profiles and default language stay outside the script, so the same CSV can render in another environment.</p></div></div><div className="mapping-grid">{draft.mappings.map((mapping) => <article className="mapping-card" key={mapping.speaker}><div className="speaker-avatar">{mapping.speaker.slice(0, 1).toUpperCase()}</div><div><strong>{mapping.speaker}</strong><span>{draft.scriptRows.filter((row) => row.speaker === mapping.speaker).length} turns</span></div><ProfileSelect profiles={profiles} value={mapping.profileId} onChange={(profileId) => setMapping(mapping.speaker, { profileId })} label="Voice clone" /><LanguageSelect value={mapping.defaultLanguage} onChange={(defaultLanguage) => setMapping(mapping.speaker, { defaultLanguage })} label="Default language" /></article>)}</div><div className="form-actions"><Button onClick={() => setDraft((current) => ({ ...current, step: 1 }))}>Back</Button><Button variant="primary" onClick={goToReview}>Review production <ArrowRight size={16} /></Button></div></div>}
          {draft.step === 3 && <div className="review-layout"><div className="studio-card"><div className="step-heading"><i>3</i><div><h2>Review the render plan</h2><p>Long turns are sentence-split to 800 characters; order is restored after length-bucketed generation.</p></div></div><div className="control-grid two"><Field label="Batch strategy"><select value={draft.batchSize} onChange={(event) => setDraft((current) => ({ ...current, batchSize: Number(event.target.value) }))}><option value={1}>B1 · scalar</option><option value={2}>B2 · qualified</option><option value={4}>B4 · qualified maximum</option><option value={6}>B6 · experimental</option><option value={8}>B8 · experimental</option></select></Field><Field label="Execution mode"><select value={draft.mode} onChange={(event) => setDraft((current) => ({ ...current, mode: event.target.value as 'upstream' | 'graph' }))}><option value="upstream">Upstream · safe</option><option value="graph">Graph · known omissions</option></select></Field></div>{(draft.batchSize > 4 || draft.mode === 'graph') ? <Notice tone="warning">This selection is not production-qualified. B6/B8 are unmeasured shape experiments; Graph has known severe semantic failures.</Notice> : <Notice tone="success">B{draft.batchSize} uses the safe upstream model path. B4 measured 2.77× aggregate throughput in a bounded same-voice screen.</Notice>}<div className="form-actions"><Button onClick={() => setDraft((current) => ({ ...current, step: 2 }))}>Back</Button><Button variant="primary" onClick={render} disabled={busy}>{busy ? <LoaderCircle className="spin" size={16} /> : <Play size={16} />} Render {draft.preparedRows.length} chunks</Button></div></div><aside className="review-summary"><span className="eyebrow">Production summary</span><div className="metric-grid two"><div className="metric-card"><span>Script turns</span><strong>{draft.scriptRows.length}</strong></div><div className="metric-card"><span>Render chunks</span><strong>{draft.preparedRows.length}</strong></div><div className="metric-card"><span>Speakers</span><strong>{draft.mappings.length}</strong></div><div className="metric-card"><span>Batch</span><strong>B{draft.batchSize}</strong></div></div><div className="turn-preview">{draft.preparedRows.slice(0, 10).map((row) => <div key={row.order}><span>{row.speaker}</span><p>{row.text}</p><em>{row.language}</em></div>)}</div></aside></div>}
          {draft.step === 4 && <div className="render-layout"><div className="studio-card render-status"><div className="step-heading"><i>{allComplete ? <Check size={18} /> : <LoaderCircle className={failed ? '' : 'spin'} size={18} />}</i><div><h2>{allComplete ? 'Episode rendering complete' : failed ? 'Render needs attention' : 'Rendering in the shared backend'}</h2><p>{draft.batchId ? `Batch ${draft.batchId.slice(0, 8)} · persists across reloads` : 'Restoring batch state…'}</p></div></div><div className="render-progress"><div><span style={{ width: `${draft.preparedRows.length ? ((completed + failed) / draft.preparedRows.length) * 100 : 0}%` }} /></div><strong>{completed + failed} / {draft.preparedRows.length}</strong></div><div className="render-stats"><span><Check size={15} /> {completed} complete</span><span><LoaderCircle size={15} /> {Math.max(0, draft.preparedRows.length - completed - failed)} active</span><span><TriangleAlert size={15} /> {failed} failed</span></div><div className="render-turns">{draft.preparedRows.slice(0, 24).map((row) => <div key={row.order} className={row.status || 'ready'}><span>{String(row.order).padStart(3, '0')}</span><strong>{row.speaker}</strong><p>{row.text}</p><Pill tone={statusTone(row.status || 'ready')}>{row.status || 'ready'}</Pill></div>)}</div>{draft.preparedRows.length > 24 && <p className="muted-copy">Showing 24 of {draft.preparedRows.length} turns. All rows continue in the backend.</p>}<div className="form-actions"><Button variant="danger" onClick={cancel} disabled={allComplete}>Cancel active render</Button><Button variant="primary" onClick={exportPodcast} disabled={!allComplete || exporting}>{exporting ? <LoaderCircle className="spin" size={16} /> : <ArrowDownToLine size={16} />} Export episode bundle</Button></div></div><aside className="resume-panel"><span className="eyebrow">Resume & recent</span><h2>Nothing gets lost on reload</h2><p>The browser restores this script and cast. Backend history remains authoritative for every generated turn.</p>{recentBatches.filter((batch) => batch.source === 'studio_podcast').slice(0, 5).map((batch) => <div className="resume-job" key={batch.batch_id}><div><strong>{batch.batch_id.slice(0, 8)}</strong><span>{new Date(batch.created_at).toLocaleString()}</span></div><Pill tone={batch.failed ? 'danger' : batch.active ? 'active' : 'success'}>{batch.completed}/{batch.total}</Pill></div>)}<Button variant="ghost" onClick={() => void refresh()}><RefreshCw size={15} /> Refresh backend truth</Button></aside></div>}
        </div>
      )}
    </section>
  );
}
