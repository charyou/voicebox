import {
  AlertTriangle,
  ArrowDownToLine,
  ArrowRight,
  AudioWaveform,
  Boxes,
  Check,
  CircleGauge,
  Clipboard,
  Clock3,
  Copy,
  Download,
  FileUp,
  Flag,
  FolderOpen,
  Gauge,
  LoaderCircle,
  Mic2,
  Podcast,
  Play,
  Plus,
  RefreshCw,
  Search,
  RotateCcw,
  ShieldCheck,
  Trash2,
  TriangleAlert,
  Upload,
  WandSparkles,
  Pencil,
  Save,
  Scissors,
  X,
  Zap,
} from 'lucide-react';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  audioUrl,
  generationMp3Url,
  reconcilePodcastDraftCapabilities,
  sampleAudioUrl,
  studioApi,
  studioFeatureAvailability,
} from './api';
import type { VoiceboxServerCapabilities } from './api';
import { Button, DirectionField, Disclosure, Field, Notice, Pill, SectionTitle } from './components';
import { clonedVoiceEngine, type DeliveryMode } from './delivery';
import { VoiceAudition } from './VoiceAudition';
import { buildPodcastPrompt, parsePodcastScript, PODCAST_FORMAT_PRESETS, splitTurn } from './podcast';
import { createImportedScriptContract } from './podcastContracts';
import { buildStudioHistoryJobs, mergeGenerationHistory } from './history';
import type {
  BatchSummary,
  Generation,
  HistoryJobKind,
  HistoryJobStatus,
  HistoryJobSummary,
  ModelStatus,
  PodcastDraft,
  PreparedPodcastRow,
  Profile,
  ProfileSample,
  PodcastMixSettings,
  PodcastJobDetail,
  RuntimeMetrics,
  SpeakerMapping,
} from './types';
import { engineLabel, installedQwenSizes, isClonedVoice, qwenModelStatus, voiceEngine, voiceKindLabel } from './voices';
import type { QwenModelSize } from './voices';

type PageProps = {
  profiles: Profile[];
  models: ModelStatus[] | null;
  history: Generation[];
  runtime: RuntimeMetrics | null;
  recentBatches: BatchSummary[];
  capabilities: VoiceboxServerCapabilities | null;
  notify: (message: string) => void;
  refresh: () => Promise<void>;
};

const LANGUAGES = ['de', 'en', 'fr', 'es', 'it', 'pt', 'zh', 'ja', 'ko', 'ru'];
const DEFAULT_MIX_SETTINGS: PodcastMixSettings = {
  preset: 'normal',
  curve: 'equal_power',
  defaultCrossfadeMs: 70,
  shortLineChars: 70,
  shortCrossfadeMs: 180,
  longLineChars: 260,
  longCrossfadeMs: 35,
  cutoffFadeMs: 45,
  includeMp3: false,
  mp3BitrateKbps: 192,
};
const EMPTY_PODCAST: PodcastDraft = {
  step: 1,
  title: '',
  topic: '',
  targetLength: '10–15 minutes',
  tone: 'Natural expert conversation, clear structure, short cold open, practical conclusion.',
  formatPreset: 'writers-room',
  formatBrief: PODCAST_FORMAT_PRESETS[0].brief,
  promptSpeakers: [
    { name: 'Host', role: 'Guides the episode and its transitions' },
    { name: 'Guest', role: 'Subject-matter expert' },
  ],
  scriptText: '',
  scriptRows: [],
  mappings: [],
  batchSize: 4,
  mode: 'upstream',
  mixSettings: DEFAULT_MIX_SETTINGS,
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
  const cloned = profiles.filter(isClonedVoice);
  const presets = profiles.filter((profile) => profile.voice_type === 'preset' && voiceEngine(profile));
  return (
    <Field label={label}>
      <select value={value} onChange={(event) => onChange(event.target.value)}>
        <option value="">Choose a voice</option>
        {cloned.length > 0 && <optgroup label="Reference voices">
          {cloned.map((profile) => <option key={profile.id} value={profile.id}>{profile.name}</option>)}
        </optgroup>}
        {presets.length > 0 && <optgroup label="Preset voices">
          {presets.map((profile) => <option key={profile.id} value={profile.id}>{profile.name} · {engineLabel(profile.preset_engine)}</option>)}
        </optgroup>}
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

function GenerationCard({ generation, compact = false, allowFlag = false, allowLocalActions = false, notify, onRefresh }: {
  generation: Generation;
  compact?: boolean;
  allowFlag?: boolean;
  allowLocalActions?: boolean;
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
  const openDirectory = async () => {
    try {
      await studioApi.openGenerationDirectory(generation.id);
      notify('Opened the generation folder.');
    } catch (error) {
      notify(error instanceof Error ? error.message : 'Could not open the output folder.');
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
        <span>{engineLabel(generation.engine)}{generation.model_size ? ` ${generation.model_size}` : ''}</span>
        <span><Clock3 size={14} /> {formatNumber(generation.duration)} s audio</span>
        <span><Gauge size={14} /> {formatNumber(performance?.inference_ms_per_frame)} ms/frame</span>
        <span>RTF {formatNumber(performance?.inference_rtf, 2)}</span>
        {generation.engine === 'qwen' && <span>{generation.optimization_mode || 'upstream'} → {generation.optimization_selected || 'pending'}</span>}
      </div>
      <div className="card-actions">
        {generation.status === 'failed' && <Button variant="ghost" onClick={retry}><RotateCcw size={15} /> Retry</Button>}
        {generation.status === 'completed' && allowFlag && <Button variant="ghost" onClick={flag}><Flag size={15} /> Flag</Button>}
        {generation.status === 'completed' && (
          <a className="studio-button ghost" href={audioUrl(generation.id)} download><Download size={15} /> WAV</a>
        )}
        {generation.status === 'completed' && allowLocalActions && (
          <a className="studio-button ghost" href={generationMp3Url(generation.id)} download><Download size={15} /> MP3 · 192</a>
        )}
        {generation.status === 'completed' && allowLocalActions && (
          <Button variant="ghost" onClick={openDirectory}><FolderOpen size={15} /> Folder</Button>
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

export function CreatePage({ profiles, models, history, capabilities, notify, refresh }: PageProps) {
  const available = studioFeatureAvailability(capabilities);
  const [profileId, setProfileId] = usePersistentState('voicebox-studio-create-voice-id', profiles.find((profile) => voiceEngine(profile))?.id || '');
  const selectedProfile = profiles.find((profile) => profile.id === profileId);
  const voiceDefaultEngine = selectedProfile ? voiceEngine(selectedProfile) : null;
  const [delivery, setDelivery] = usePersistentState<DeliveryMode>('voicebox-studio-create-delivery', 'faithful');
  const canDirectClone = voiceDefaultEngine === 'qwen' && available.expressiveClone;
  const engine = voiceDefaultEngine === 'qwen' ? clonedVoiceEngine(delivery, canDirectClone) : voiceDefaultEngine;
  const directedClone = canDirectClone && engine === 'qwen_custom_voice';
  const installedSizes = engine === 'qwen' || engine === 'qwen_custom_voice' ? installedQwenSizes(engine, models) : [];
  const selectableSizes: QwenModelSize[] = installedSizes.length ? installedSizes : ['1.7B'];
  const [text, setText] = usePersistentState('voicebox-studio-create-text', '');
  const [language, setLanguage] = useState(profiles[0]?.language || 'de');
  const [mode, setMode] = useState('upstream');
  const [seed, setSeed] = useState(42);
  const [modelSize, setModelSize] = useState<QwenModelSize>('1.7B');
  const [instruct, setInstruct] = useState('');
  const [suggestedDirections, setSuggestedDirections] = useState<Array<{ label: string; instruct: string; why?: string }>>([]);
  const [chunking, setChunking] = useState(true);
  const [chunkChars, setChunkChars] = useState(800);
  const [crossfade, setCrossfade] = useState(50);
  const [normalize, setNormalize] = useState(true);
  const [pending, setPending] = useState(false);
  const [submittedId, setSubmittedId] = usePersistentState<string | null>('voicebox-studio-create-output', null);
  const [restoredGeneration, setRestoredGeneration] = useState<Generation | null>(null);

  useEffect(() => {
    if (!selectedProfile || !voiceEngine(selectedProfile)) {
      const first = profiles.find((profile) => voiceEngine(profile));
      setProfileId(first?.id || '');
      if (first) setLanguage(first.language || 'de');
    }
  }, [profiles, selectedProfile]);
  useEffect(() => {
    if (selectedProfile?.language) setLanguage(selectedProfile.language);
  }, [profileId, selectedProfile?.language]);
  useEffect(() => {
    if (engine && engine !== 'kokoro' && !selectableSizes.includes(modelSize)) setModelSize(selectableSizes[0]);
  }, [engine, modelSize, models]);
  useEffect(() => {
    if (!available.researchModes.includes(mode as 'upstream' | 'fast' | 'graph')) setMode('upstream');
  }, [available.researchModes, mode]);
  const submitted = history.find((generation) => generation.id === submittedId) || restoredGeneration;
  useEffect(() => {
    if (!submittedId || history.some((generation) => generation.id === submittedId)) return;
    let cancelled = false;
    studioApi.generation(submittedId).then((generation) => {
      if (!cancelled) setRestoredGeneration(generation);
    }).catch(() => {
      if (!cancelled) setRestoredGeneration(null);
    });
    return () => { cancelled = true; };
  }, [history, submittedId]);
  const submit = async () => {
    if (!profileId || !engine || !text.trim()) return notify('Choose a supported voice and enter text first.');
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
        engine,
        ...(engine === 'qwen' || engine === 'qwen_custom_voice' ? { model_size: modelSize } : {}),
        ...(engine === 'qwen_custom_voice' ? { instruct } : {}),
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
            <ProfileSelect profiles={profiles} value={profileId} onChange={(nextId) => {
              setProfileId(nextId);
              const profile = profiles.find((candidate) => candidate.id === nextId);
              if (profile?.language) setLanguage(profile.language);
            }} />
            <LanguageSelect value={language} onChange={setLanguage} />
          </div>
          {selectedProfile && engine && <div className="voice-context">
            <div><span className="eyebrow">Selected voice</span><strong>{voiceKindLabel(selectedProfile)} · {engineLabel(engine)}</strong>
              <small>{engine === 'qwen' ? 'Uses your reference audio and transcript.' : directedClone ? 'Speaker vector from your reference audio, directed by CustomVoice.' : engine === 'qwen_custom_voice' ? `Built-in speaker: ${selectedProfile.preset_voice_id || 'unknown'}` : 'Built-in preset speaker.'}</small></div>
            {engine !== 'kokoro' && <Pill tone={qwenModelStatus(models, engine, modelSize)?.loaded ? 'success' : 'neutral'}>
              {modelSize} · {qwenModelStatus(models, engine, modelSize)?.loaded ? 'loaded now' : qwenModelStatus(models, engine, modelSize)?.downloaded ? 'installed' : models ? 'download required' : 'status unavailable'}
            </Pill>}
          </div>}
          {canDirectClone && <div className="segmented delivery-switch" role="radiogroup" aria-label="Delivery">
            <button type="button" role="radio" aria-checked={delivery === 'faithful'} className={delivery === 'faithful' ? 'active' : ''} onClick={() => setDelivery('faithful')}>
              <strong>Faithful</strong><small>Closest to the reference</small>
            </button>
            <button type="button" role="radio" aria-checked={delivery === 'directed'} className={delivery === 'directed' ? 'active' : ''} onClick={() => setDelivery('directed')}>
              <strong>Directed</strong><small>Add emotion and style · experimental</small>
            </button>
          </div>}
          {engine === 'qwen_custom_voice' && <DirectionField value={instruct} onChange={setInstruct} suggestions={suggestedDirections} forClone={directedClone}
            onSuggest={async () => {
              if (!text.trim()) { notify('Write the script first; directions are suggested for its words.'); return; }
              try {
                const result = await studioApi.suggestDirections(text, language, selectedProfile?.origin?.instruct || selectedProfile?.description || '');
                setSuggestedDirections(result.directions);
                if (result.directions[0]) setInstruct(result.directions[0].instruct);
              } catch (error) { notify(error instanceof Error ? error.message : 'No suggestions available.'); }
            }}
            hint={directedClone ? 'How this voice should speak. Identity can drift with strong directions; Faithful stays closest to the reference.' : 'Optional delivery, emotion or prosody guidance for this preset speaker.'} />}
          <Field label="Script" hint={`${text.length.toLocaleString()} characters`}>
            <textarea
              className="hero-textarea"
              value={text}
              onChange={(event) => setText(event.target.value)}
              placeholder="Write or paste the words you want this voice to say…"
            />
          </Field>
          <div className="composer-footer">
            <div className="quality-lock"><ShieldCheck size={16} /><span><strong>{engine === 'qwen' ? 'Reference clone' : directedClone ? 'Directed clone' : 'Preset speaker'}</strong>{engine === 'qwen' ? 'Upstream quality path' : engine === 'qwen_custom_voice' ? 'Qwen CustomVoice' : engineLabel(engine)}</span></div>
            <Button variant="primary" onClick={submit} disabled={pending || !engine || !available.singleGeneration}>
              {pending ? <LoaderCircle className="spin" size={17} /> : <Play size={17} fill="currentColor" />}
              Generate audio
            </Button>
          </div>
        </div>
        <Disclosure title="Advanced controls" summary={engine === 'qwen' ? 'Model, chunking, seed and research settings' : 'Model, style, chunking and seed settings'}>
          <div className="control-grid four">
            {(engine === 'qwen' || engine === 'qwen_custom_voice') && <Field label="Model size" hint={installedSizes.length ? 'Only installed sizes are selectable' : models ? 'No size installed; 1.7B may download when used' : 'Model status unavailable'}>
              <select value={modelSize} disabled={models !== null && !installedSizes.length} onChange={(event) => setModelSize(event.target.value as QwenModelSize)}>
                {selectableSizes.map((size) => <option key={size} value={size}>{size}</option>)}
              </select>
            </Field>}
            {engine === 'qwen' && <Field label="Execution mode">
              <select value={mode} onChange={(event) => setMode(event.target.value)}>
                <option value="upstream">Upstream · safe</option>
                {available.researchModes.includes('fast') && <option value="fast">Fast · experimental</option>}
                {available.researchModes.includes('graph') && <option value="graph">Graph · known omissions</option>}
              </select>
            </Field>}
            <Field label="Seed"><input type="number" value={seed} min={0} onChange={(event) => setSeed(Number(event.target.value))} /></Field>
            <Field label="Max chunk characters"><input type="number" value={chunkChars} min={100} max={5000} disabled={!chunking} onChange={(event) => setChunkChars(Number(event.target.value))} /></Field>
            <Field label="Crossfade (ms)"><input type="number" value={crossfade} min={0} max={500} disabled={!chunking} onChange={(event) => setCrossfade(Number(event.target.value))} /></Field>
          </div>
          <div className="toggle-row">
            <label><input type="checkbox" checked={chunking} onChange={(event) => setChunking(event.target.checked)} /><span>Automatic long-form chunking</span></label>
            <label><input type="checkbox" checked={normalize} onChange={(event) => setNormalize(event.target.checked)} /><span>Normalize output</span></label>
          </div>
          {engine === 'qwen' && mode !== 'upstream' && <Notice tone="warning">Fast is incompletely qualified. Graph measured 2.04–2.31× faster but reproduced severe spoken-text omissions.</Notice>}
        </Disclosure>
      </section>
      <aside className="result-column">
        <div className="aside-heading"><span className="eyebrow">Recent output</span><strong>Listen and inspect</strong></div>
        {submitted ? <GenerationCard generation={submitted} allowFlag={available.outputFlagging} allowLocalActions={available.generationExports} notify={notify} onRefresh={refresh} /> : (
          <div className="empty-result"><AudioWaveform size={34} /><strong>Your next take appears here</strong><p>Audio, timing and fallback details update from backend history—even after a reload.</p></div>
        )}
      </aside>
    </div>
  );
}

export function HistoryPage({ history, total, recentBatches, capabilities, notify, refresh }: PageProps & { total: number }) {
  const available = studioFeatureAvailability(capabilities);
  const [kind, setKind] = usePersistentState<'all' | HistoryJobKind>('voicebox-studio-history-kind', 'all');
  const [status, setStatus] = usePersistentState<'all' | HistoryJobStatus>('voicebox-studio-history-status', 'all');
  const [search, setSearch] = useState('');
  const [searchQuery, setSearchQuery] = useState('');
  const [historyRecords, setHistoryRecords] = useState<Generation[]>(history);
  const [nextOffset, setNextOffset] = useState(history.length);
  const [podcastDetails, setPodcastDetails] = useState<Record<string, PodcastJobDetail>>({});
  const [loading, setLoading] = useState(false);
  const [expandedBatch, setExpandedBatch] = useState<string | null>(null);
  const [batchRows, setBatchRows] = useState<Record<string, Generation[]>>({});
  const attemptedPodcastDetails = useRef(new Set<string>());
  const sentinel = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const timer = window.setTimeout(() => setSearchQuery(search.trim()), 250);
    return () => window.clearTimeout(timer);
  }, [search]);

  useEffect(() => {
    setHistoryRecords((current) => mergeGenerationHistory(current, history));
    setNextOffset((current) => Math.max(current, history.length));
  }, [history]);

  const podcastBatchIds = useMemo(() => recentBatches
    .filter((batch) => batch.source === 'studio_podcast')
    .map((batch) => batch.batch_id), [recentBatches]);

  useEffect(() => {
    if (!available.podcastDurable) return;
    const pendingIds = podcastBatchIds.filter((batchId) => !attemptedPodcastDetails.current.has(batchId));
    pendingIds.forEach((batchId) => attemptedPodcastDetails.current.add(batchId));
    if (!pendingIds.length) return;
    void Promise.allSettled(pendingIds.map(async (batchId) => {
      const detail = await studioApi.podcastJob(batchId);
      setPodcastDetails((current) => ({ ...current, [batchId]: detail }));
    }));
  }, [available.podcastDurable, podcastBatchIds]);

  const items = useMemo(
    () => buildStudioHistoryJobs(historyRecords, recentBatches, podcastDetails),
    [historyRecords, podcastDetails, recentBatches],
  );
  const hasMore = nextOffset < total;

  const loadOlder = useCallback(async () => {
    if (!hasMore || loading) return;
    setLoading(true);
    try {
      const response = await studioApi.history(100, nextOffset);
      setHistoryRecords((current) => mergeGenerationHistory(current, response.items));
      setNextOffset(nextOffset + response.items.length);
    } catch (error) {
      notify(error instanceof Error ? error.message : 'Older history could not be loaded.');
    } finally {
      setLoading(false);
    }
  }, [hasMore, loading, nextOffset, notify]);

  useEffect(() => {
    if (!sentinel.current || !hasMore || loading) return;
    const observer = new IntersectionObserver((entries) => {
      if (entries[0]?.isIntersecting) void loadOlder();
    }, { rootMargin: '500px' });
    observer.observe(sentinel.current);
    return () => observer.disconnect();
  }, [hasMore, loadOlder, loading]);

  const visibleItems = useMemo(() => items.filter((item) => (
    (kind === 'all' || item.kind === kind)
    && (status === 'all' || item.status === status)
    && (!searchQuery || `${item.title} ${item.preview} ${item.profile_names.join(' ')} ${item.batch_id || ''} ${item.primary_generation_id}`.toLowerCase().includes(searchQuery.toLowerCase()))
  )), [items, kind, searchQuery, status]);
  const groupedByMonth = useMemo(() => {
    const groups = new Map<string, HistoryJobSummary[]>();
    visibleItems.forEach((item) => {
      const label = new Intl.DateTimeFormat(undefined, { month: 'long', year: 'numeric' }).format(new Date(item.updated_at));
      groups.set(label, [...(groups.get(label) || []), item]);
    });
    return [...groups.entries()];
  }, [visibleItems]);

  const toggleBatch = async (batchId: string) => {
    if (expandedBatch === batchId) return setExpandedBatch(null);
    setExpandedBatch(batchId);
    if (!batchRows[batchId]) {
      try {
        const batch = await studioApi.batch(batchId);
        setBatchRows((current) => ({ ...current, [batchId]: batch.items }));
      } catch (error) {
        notify(error instanceof Error ? error.message : 'Batch outputs could not be loaded.');
      }
    }
  };
  const openPodcast = (batchId: string) => {
    localStorage.setItem('voicebox-studio-selected-podcast-job', JSON.stringify(batchId));
    window.location.hash = '/podcast';
  };
  const openFolder = async (generationId: string) => {
    try { await studioApi.openGenerationDirectory(generationId); }
    catch (error) { notify(error instanceof Error ? error.message : 'Could not open the output folder.'); }
  };
  const copyId = async (item: HistoryJobSummary) => {
    const id = item.batch_id || item.primary_generation_id;
    try {
      await navigator.clipboard.writeText(id);
      notify(`${item.batch_id ? 'Job' : 'Generation'} ID copied.`);
    } catch {
      notify(`Could not copy ID: ${id}`);
    }
  };

  return (
    <section>
      <SectionTitle
        eyebrow="History"
        title="Your audio, organized by job"
        description={`${items.length.toLocaleString()} jobs reconstructed from ${historyRecords.length.toLocaleString()} of ${total.toLocaleString()} generation records. Newest activity appears first; older work stays reachable as you scroll.`}
      />
      <div className="history-controls studio-card">
        <div className="history-filter-row" aria-label="History type">
          {([['all', 'All'], ['podcast', 'Podcasts'], ['batch', 'Batches'], ['clip', 'Clips']] as const).map(([value, label]) => (
            <button key={value} className={kind === value ? 'active' : ''} onClick={() => setKind(value)}>{value === 'podcast' ? <Podcast size={15} /> : value === 'batch' ? <Boxes size={15} /> : value === 'clip' ? <AudioWaveform size={15} /> : null}{label}</button>
          ))}
        </div>
        <label className="history-search"><Search size={16} /><input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search titles, scripts, or voices" /></label>
        <div className="history-filter-row compact" aria-label="History status">
          {([['all', 'All states'], ['active', 'Active'], ['attention', 'Needs attention'], ['complete', 'Complete']] as const).map(([value, label]) => (
            <button key={value} className={status === value ? 'active' : ''} onClick={() => setStatus(value)}>{label}</button>
          ))}
        </div>
      </div>
      <div className="history-timeline">
        {groupedByMonth.map(([month, monthItems]) => <section className="history-month" key={month}>
          <h2>{month}<span>{monthItems.length} {monthItems.length === 1 ? 'job' : 'jobs'}</span></h2>
          <div className="history-job-list">
            {monthItems.map((item) => {
              const batchId = item.batch_id;
              const isPodcast = item.kind === 'podcast';
              const rows = batchId ? batchRows[batchId] || [] : [];
              const open = Boolean(batchId && expandedBatch === batchId);
              return <article className="history-job-card" key={item.id}>
                <div className={`history-kind-icon ${item.kind}`}>{isPodcast ? <Podcast size={19} /> : item.kind === 'batch' ? <Boxes size={19} /> : <AudioWaveform size={19} />}</div>
                <div className="history-job-body">
                  <div className="history-job-heading"><div><span>{item.kind} · {new Date(item.updated_at).toLocaleString()}</span><h3>{item.title}</h3></div><Pill tone={item.status === 'complete' ? 'success' : item.status === 'attention' ? 'danger' : 'active'}>{item.status === 'active' ? 'rendering' : item.status}</Pill></div>
                  <p>{item.preview}</p>
                  <div className="history-job-id"><span>{batchId ? 'Job ID' : 'Generation ID'}</span><code>{batchId || item.primary_generation_id}</code><button type="button" title="Copy ID" onClick={() => void copyId(item)}><Copy size={13} /> Copy</button></div>
                  <div className="history-job-primary-meta"><span>{item.profile_names.join(', ')}</span><span>{item.total > 1 ? `${item.completed}/${item.total} outputs` : `${formatNumber(item.duration_seconds)} s audio`}</span>{item.failed > 0 && <span className="danger-copy">{item.failed} failed</span>}</div>
                  {item.kind === 'clip' && item.status === 'complete' && <audio controls preload="none" src={audioUrl(item.primary_generation_id)} />}
                  <div className="history-job-actions">
                    {isPodcast && batchId && <Button variant="primary" onClick={() => openPodcast(batchId)}><Pencil size={15} /> Open Podcast</Button>}
                    {item.kind === 'batch' && batchId && <Button variant="ghost" onClick={() => void toggleBatch(batchId)}>{open ? <X size={15} /> : <ArrowDownToLine size={15} />}{open ? 'Hide outputs' : 'Show outputs'}</Button>}
                    {item.kind === 'clip' && item.status === 'complete' && <a className="studio-button ghost" href={audioUrl(item.primary_generation_id)} download><Download size={15} /> WAV</a>}
                    {item.kind === 'clip' && item.status === 'complete' && available.generationExports && <a className="studio-button ghost" href={generationMp3Url(item.primary_generation_id)} download><Download size={15} /> MP3 · 192</a>}
                    {item.kind === 'clip' && item.status === 'complete' && available.generationExports && <Button variant="ghost" onClick={() => void openFolder(item.primary_generation_id)}><FolderOpen size={15} /> Folder</Button>}
                    {item.inference_rtf != null && <span className="history-secondary-metric">RTF {formatNumber(item.inference_rtf, 3)}</span>}
                  </div>
                  {open && <div className="history-expanded-rows">{!rows.length ? <LoaderCircle className="spin" size={18} /> : rows.slice(0, 24).map((generation) => <GenerationCard key={generation.id} generation={generation} compact allowFlag={available.outputFlagging} allowLocalActions={available.generationExports} notify={notify} onRefresh={refresh} />)}{rows.length > 24 && <p className="muted-copy">Showing 24 of {rows.length} outputs.</p>}</div>}
                </div>
              </article>;
            })}
          </div>
        </section>)}
        {!visibleItems.length && !loading && <div className="empty-result"><Clock3 size={30} /><strong>No matching jobs</strong><p>Try another type, state, or search term.</p></div>}
        {loading && <div className="history-loading"><LoaderCircle className="spin" size={20} /> Loading jobs…</div>}
        <div ref={sentinel} className="history-sentinel" />
        {hasMore && !loading && <Button variant="ghost" onClick={() => void loadOlder()}>Load older jobs</Button>}
      </div>
    </section>
  );
}

export function VoicesPage({ profiles, models, capabilities, notify, refresh }: PageProps) {
  const available = studioFeatureAvailability(capabilities);
  const cloned = profiles.filter(isClonedVoice);
  const presets = profiles.filter((profile) => profile.voice_type === 'preset');
  const drafts = profiles.filter((profile) => profile.voice_type === 'designed');
  const unavailable = profiles.filter((profile) => !isClonedVoice(profile) && profile.voice_type !== 'preset' && profile.voice_type !== 'designed');
  const openDesign = (draftId?: string) => {
    if (draftId) localStorage.setItem('voicebox-studio-design-draft', JSON.stringify(draftId));
    window.location.hash = '/design';
  };
  const qwenModels = models?.filter((model) => model.model_name.startsWith('qwen-tts-') || model.model_name.startsWith('qwen-custom-voice-')) || [];
  const [selectedId, setSelectedId] = useState(profiles[0]?.id || '');
  const selected = profiles.find((profile) => profile.id === selectedId);
  const [samples, setSamples] = useState<ProfileSample[]>([]);
  const [editName, setEditName] = useState('');
  const [editLanguage, setEditLanguage] = useState('de');
  const [editDescription, setEditDescription] = useState('');
  const [sampleTexts, setSampleTexts] = useState<Record<string, string>>({});
  const [samplePending, setSamplePending] = useState<string | null>(null);
  const [newSampleFile, setNewSampleFile] = useState<File | null>(null);
  const [newSampleTranscript, setNewSampleTranscript] = useState('');
  const [name, setName] = useState('');
  const [language, setLanguage] = useState('de');
  const [file, setFile] = useState<File | null>(null);
  const [transcript, setTranscript] = useState('');
  const [pending, setPending] = useState(false);
  const loadSamples = useCallback(async (profileId: string) => {
    try {
      const next = await studioApi.profileSamples(profileId);
      setSamples(next);
      setSampleTexts(Object.fromEntries(next.map((sample) => [sample.id, sample.reference_text])));
    } catch (error) { notify(error instanceof Error ? error.message : 'Voice samples could not be loaded.'); }
  }, [notify]);
  useEffect(() => {
    if (!selected && profiles[0]) setSelectedId(profiles[0].id);
  }, [profiles, selected]);
  useEffect(() => {
    if (!selected) return;
    setEditName(selected.name);
    setEditLanguage(selected.language);
    setEditDescription(selected.description || '');
    if (isClonedVoice(selected)) void loadSamples(selected.id);
    else setSamples([]);
  }, [loadSamples, selected]);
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
  const saveProfile = async () => {
    if (!selected || !editName.trim()) return;
    setPending(true);
    try {
      await studioApi.updateProfile(selected, { name: editName.trim(), language: editLanguage, description: editDescription.trim() });
      notify('Voice profile updated.');
      await refresh();
    } catch (error) { notify(error instanceof Error ? error.message : 'Voice update failed.'); }
    finally { setPending(false); }
  };
  const mutateSample = async (sampleId: string, operation: () => Promise<unknown>, message: string) => {
    setSamplePending(sampleId);
    try {
      await operation();
      notify(message);
      if (selected) await loadSamples(selected.id);
      await refresh();
    } catch (error) { notify(error instanceof Error ? error.message : 'Sample update failed.'); }
    finally { setSamplePending(null); }
  };
  const addAnotherSample = async () => {
    if (!selected || !isClonedVoice(selected) || !newSampleFile || !newSampleTranscript.trim()) return notify('Choose a reference voice, audio and its exact transcript.');
    setSamplePending('new');
    try {
      await studioApi.addSample(selected.id, newSampleFile, newSampleTranscript.trim());
      setNewSampleFile(null); setNewSampleTranscript('');
      await loadSamples(selected.id); await refresh();
      notify('Reference sample added and the prepared voice cache invalidated.');
    } catch (error) { notify(error instanceof Error ? error.message : 'Sample upload failed.'); }
    finally { setSamplePending(null); }
  };
  return (
    <section>
      <SectionTitle eyebrow="Voice library" title="Your voices" description="Reference clones, designed voices and model preset voices share one library. Each voice keeps its own compatible engine." action={<Button variant="primary" onClick={() => openDesign()}><WandSparkles size={15} /> Design a voice</Button>} />
      <div className="voice-layout">
        <div className="voice-groups">
          {([['Preset voices', presets], ['Reference voices', cloned], ['Design drafts', drafts], ['Other profiles', unavailable]] as const).map(([title, group]) => group.length > 0 && <section key={title}>
            <div className="voice-group-heading"><h2>{title}</h2><span>{group.length}</span></div>
            <div className="voice-grid">{group.map((profile) => (
              <button className={`voice-card ${selectedId === profile.id ? 'selected' : ''}`} key={profile.id} onClick={() => setSelectedId(profile.id)}>
                <div className="voice-orb">{profile.name.slice(0, 1).toUpperCase()}</div>
                <div><strong>{profile.name}</strong><span>{profile.language} · {isClonedVoice(profile) ? `${profile.sample_count || 0} samples` : profile.voice_type === 'designed' ? `${profile.generation_count || 0} takes` : profile.preset_voice_id || engineLabel(profile.preset_engine)}</span></div>
                <Pill tone={voiceEngine(profile) ? 'success' : 'neutral'}>{voiceKindLabel(profile)}</Pill>
              </button>
            ))}</div>
          </section>)}
        </div>
        <aside className="voice-sidebar">
          {selected && <div className="studio-card voice-selected-summary">
            <span className="eyebrow">Selected voice</span><h2>{selected.name}</h2>
            <p>{voiceKindLabel(selected)} · {engineLabel(voiceEngine(selected))}{selected.preset_voice_id ? ` · ${selected.preset_voice_id}` : ''}</p>
            {voiceEngine(selected) && <Button variant="primary" onClick={() => { localStorage.setItem('voicebox-studio-create-voice-id', JSON.stringify(selected.id)); window.location.hash = '/create'; }}><Play size={15} /> Use in Create</Button>}
            {selected.voice_type === 'designed' && <Button variant="primary" onClick={() => openDesign(selected.id)}><WandSparkles size={15} /> Open in Design</Button>}
          </div>}
          <div className="studio-card qwen-model-overview">
            <span className="eyebrow">Qwen models</span><h2>Available for this server</h2>
            {models === null ? <p>Model status is unavailable on this server.</p> : qwenModels.map((model) => <div className="qwen-model-row" key={model.model_name}>
              <div><strong>{model.display_name}</strong><span>{model.model_name.startsWith('qwen-custom-voice') ? 'Preset speakers' : 'Reference cloning'}</span></div>
              <Pill tone={model.loaded ? 'success' : model.downloaded ? 'neutral' : 'warning'}>{model.loaded ? 'loaded now' : model.downloading ? 'downloading' : model.downloaded ? 'installed' : 'not installed'}</Pill>
            </div>)}
            {models !== null && <p>Loaded means resident now. A voice selects its required engine; installed model sizes can be chosen in Create.</p>}
          </div>
          <div className="studio-card voice-create">
            <span className="eyebrow">New reference voice</span><h2>Add a clean reference</h2>
            <Field label="Voice name"><input value={name} onChange={(event) => setName(event.target.value)} placeholder="e.g. German narrator" /></Field>
            <LanguageSelect value={language} onChange={setLanguage} label="Sample language" />
            <label className="file-drop"><Upload size={21} /><strong>{file?.name || 'Choose reference audio'}</strong><span>WAV, MP3, FLAC or M4A</span><input type="file" accept="audio/*" onChange={(event) => setFile(event.target.files?.[0] || null)} /></label>
            <Field label="Exact spoken transcript" hint="Include every audible word, hesitation and repetition."><textarea value={transcript} onChange={(event) => setTranscript(event.target.value)} rows={5} /></Field>
            <Button variant="primary" onClick={create} disabled={pending}>{pending ? <LoaderCircle className="spin" size={16} /> : <Plus size={16} />} Create voice</Button>
          </div>
        </aside>
      </div>
      {selected && <div className="studio-card voice-detail">
        <div className="step-heading"><i><Pencil size={16} /></i><div><h2>Edit {selected.name}</h2><p>{isClonedVoice(selected) ? 'Profile metadata and the exact reference samples used for this clone.' : `${voiceKindLabel(selected)} · ${engineLabel(selected.preset_engine)}${selected.preset_voice_id ? ` · ${selected.preset_voice_id}` : ''}`}</p></div></div>
        <div className="control-grid three"><Field label="Voice name"><input value={editName} onChange={(event) => setEditName(event.target.value)} /></Field><LanguageSelect value={editLanguage} onChange={setEditLanguage} /><Field label="Description"><input value={editDescription} onChange={(event) => setEditDescription(event.target.value)} /></Field></div>
        <div className="form-actions"><Button onClick={saveProfile} disabled={pending}><Save size={15} /> Save profile</Button>{voiceEngine(selected) && <Button variant="primary" onClick={() => { localStorage.setItem('voicebox-studio-create-voice-id', JSON.stringify(selected.id)); window.location.hash = '/create'; }}><Play size={15} /> Use in Create</Button>}</div>
        {selected.voice_type === 'preset' && <Notice tone="info">This voice uses a built-in speaker. It needs no reference audio. Its model and installed sizes appear above and in Create.</Notice>}
        {selected.voice_type === 'designed' && <Notice tone="info">This is a design draft: a description that produces a new random speaker on every take. Open it in Design and keep a take to turn it into a reusable voice.</Notice>}
        {!isClonedVoice(selected) && selected.voice_type !== 'preset' && selected.voice_type !== 'designed' && <Notice tone="warning">This profile type has no supported Studio generation path yet.</Notice>}
        {selected.origin?.kind === 'voice_design' && <div className="voice-origin">
          <span className="eyebrow">Designed voice · provenance</span>
          <p>“{selected.origin.instruct || 'No description recorded'}”</p>
          <div className="keep-meta">
            <span>{engineLabel(selected.origin.engine)}{selected.origin.model_size ? ` ${selected.origin.model_size}` : ''}</span>
            <span>seed {selected.origin.seed ?? '—'}</span>
            <span>{formatNumber(selected.origin.duration_seconds)} s take</span>
            {selected.origin.created_at && <span>saved {new Date(selected.origin.created_at).toLocaleString()}</span>}
            {selected.origin.source_generation_id && <span>take {selected.origin.source_generation_id.slice(0, 8)}</span>}
          </div>
        </div>}
        {(isClonedVoice(selected) || selected.preset_engine === 'qwen_custom_voice') && <VoiceAudition profile={selected} capabilities={capabilities} notify={notify} refresh={refresh} />}
        {isClonedVoice(selected) && <>
        {!available.sampleMaintenance && <Notice tone="info">Voicebox baseline supports profiles, samples and transcript edits. Sample playback/download, audio replacement and mono conversion require Voicebox enhanced.</Notice>}
        <div className="sample-list">
          {samples.map((sample, index) => <article className="sample-editor" key={sample.id}>
            <div className="sample-heading"><strong>Sample {index + 1}</strong><span>{formatNumber(sample.duration_seconds)} s · {sample.sample_rate || '—'} Hz · {sample.channels === 1 ? 'mono' : sample.channels ? `${sample.channels} channels` : 'unknown channels'}</span></div>
            {available.sampleMaintenance && <audio controls preload="none" src={sampleAudioUrl(sample.id)} />}
            <Field label="Exact transcript"><textarea rows={3} value={sampleTexts[sample.id] ?? sample.reference_text} onChange={(event) => setSampleTexts((current) => ({ ...current, [sample.id]: event.target.value }))} /></Field>
            <div className="card-actions">
              <Button variant="ghost" disabled={samplePending === sample.id} onClick={() => void mutateSample(sample.id, () => studioApi.updateSampleText(sample.id, sampleTexts[sample.id] || sample.reference_text), 'Reference transcript updated.')}><Save size={14} /> Save transcript</Button>
              {available.sampleMaintenance && <><a className="studio-button ghost" href={sampleAudioUrl(sample.id)} download><Download size={14} /> WAV</a>
              <label className="studio-button ghost file-button"><Upload size={14} /> Replace audio<input type="file" accept="audio/*,.wav,.mp3,.flac,.m4a,.ogg,.webm" onChange={(event) => { const replacement = event.target.files?.[0]; if (replacement) void mutateSample(sample.id, () => studioApi.replaceSampleAudio(sample.id, replacement), 'Sample replaced; the previous WAV was backed up and the voice cache invalidated.'); event.currentTarget.value = ''; }} /></label>
              <Button variant="ghost" disabled={samplePending === sample.id || sample.channels === 1} onClick={() => void mutateSample(sample.id, () => studioApi.convertSampleToMono(sample.id), sample.channels === 1 ? 'Sample is already mono.' : 'Sample converted to mono and the voice cache invalidated.')}><Scissors size={14} /> Convert to mono</Button></>}
            </div>
          </article>)}
          {!samples.length && <Notice tone="warning">This clone has no reference samples yet.</Notice>}
        </div>
        <Disclosure title="Add another reference sample" summary="All active samples are combined into the prepared clone prompt">
          <div className="control-grid two"><label className="file-drop"><Upload size={20} /><strong>{newSampleFile?.name || 'Choose audio'}</strong><span>Automatically stored as validated 24 kHz mono WAV</span><input type="file" accept="audio/*,.wav,.mp3,.flac,.m4a,.ogg,.webm" onChange={(event) => setNewSampleFile(event.target.files?.[0] || null)} /></label><Field label="Exact transcript"><textarea rows={4} value={newSampleTranscript} onChange={(event) => setNewSampleTranscript(event.target.value)} /></Field></div>
          <Button onClick={addAnotherSample} disabled={samplePending === 'new'}><Plus size={15} /> Add sample</Button>
        </Disclosure>
        </>}
      </div>}
    </section>
  );
}

export function BatchPage({ profiles, recentBatches, capabilities, notify, refresh }: PageProps) {
  const available = studioFeatureAvailability(capabilities);
  const [profileId, setProfileId] = useState(profiles[0]?.id || '');
  const [template, setTemplate] = usePersistentState('voicebox-studio-batch-template', 'Hello {value}, this is a Voicebox batch test.');
  const [values, setValues] = usePersistentState('voicebox-studio-batch-values', 'Ada\nGrace\nMargaret\nKatherine');
  const [language, setLanguage] = useState(profiles[0]?.language || 'en');
  const [batchSize, setBatchSize] = useState(4);
  const [mode, setMode] = useState('upstream');
  const [pending, setPending] = useState(false);
  const [batchDelivery, setBatchDelivery] = usePersistentState<DeliveryMode>('voicebox-studio-batch-delivery', 'faithful');
  const [batchDirection, setBatchDirection] = usePersistentState('voicebox-studio-batch-direction', '');
  const batchProfile = profiles.find((profile) => profile.id === profileId);
  const batchCanDirect = Boolean(batchProfile && isClonedVoice(batchProfile) && available.expressiveClone);
  const batchEngine = batchCanDirect ? clonedVoiceEngine(batchDelivery, true) : 'qwen';
  const preview = useMemo(() => values.split(/\r?\n/).map((value) => value.trim()).filter(Boolean).map((value) => template.split('{value}').join(value)), [template, values]);
  useEffect(() => {
    if (!profileId && profiles[0]) {
      setProfileId(profiles[0].id);
      setLanguage(profiles[0].language || 'en');
    }
  }, [profileId, profiles]);
  useEffect(() => {
    if (!available.tensorBatch) setBatchSize(1);
    if (!available.researchModes.includes(mode as 'upstream' | 'fast' | 'graph')) setMode('upstream');
  }, [available.researchModes, available.tensorBatch, mode]);
  const run = async () => {
    if (!profileId || !preview.length) return notify('Choose a voice and add at least one value.');
    setPending(true);
    try {
      const directed = batchEngine === 'qwen_custom_voice';
      const queued = await studioApi.generateBatch(
        preview.map((text) => ({ profile_id: profileId, text, language, seed: 42, ...(directed && batchDirection.trim() ? { instruct: batchDirection.trim() } : {}) })),
        { batchSize, mode: directed ? 'upstream' : mode, source: 'studio_batch', engine: batchEngine },
      );
      localStorage.setItem('voicebox-studio-last-batch', queued.batch_id);
      notify(available.tensorBatch
        ? `${preview.length} rows queued as B${batchSize}.`
        : `${preview.length} rows queued through the baseline /generate path.`);
      await refresh();
    } catch (error) {
      notify(error instanceof Error ? error.message : 'Batch could not be queued.');
    } finally {
      setPending(false);
    }
  };
  return (
    <section>
      <SectionTitle eyebrow="Batch production" title="One voice, many outputs" description={available.tensorBatch ? 'Preview a template once, then use the shared prepared voice across a real Qwen tensor batch.' : 'Voicebox baseline queues the previewed rows through the core /generate route in source order.'} />
      <div className="batch-layout">
        <div className="studio-card">
          <div className="control-grid three">
            <ProfileSelect profiles={profiles} value={profileId} onChange={(nextId) => {
              setProfileId(nextId);
              const profile = profiles.find((candidate) => candidate.id === nextId);
              if (profile?.language) setLanguage(profile.language);
            }} />
            <LanguageSelect value={language} onChange={setLanguage} />
            <Field label={available.tensorBatch ? 'Tensor batch size' : 'Scheduling'}>
              <select value={batchSize} disabled={!available.tensorBatch} onChange={(event) => setBatchSize(Number(event.target.value))}>
                <option value={1}>B1 · scalar reference</option><option value={2}>B2 · qualified</option><option value={4}>B4 · qualified maximum</option>
                <option value={6}>B6 · experimental</option><option value={8}>B8 · experimental</option>
              </select>
            </Field>
          </div>
          {batchCanDirect && <div className="segmented delivery-switch" role="radiogroup" aria-label="Batch delivery">
            <button type="button" role="radio" aria-checked={batchDelivery === 'faithful'} className={batchDelivery === 'faithful' ? 'active' : ''} onClick={() => setBatchDelivery('faithful')}><strong>Faithful</strong><small>Closest to the reference</small></button>
            <button type="button" role="radio" aria-checked={batchDelivery === 'directed'} className={batchDelivery === 'directed' ? 'active' : ''} onClick={() => setBatchDelivery('directed')}><strong>Directed</strong><small>One direction for every row · experimental</small></button>
          </div>}
          {batchEngine === 'qwen_custom_voice' && <DirectionField value={batchDirection} onChange={setBatchDirection} forClone hint="Applied to every row. Rows render with CustomVoice using this voice's speaker vector." />}
          <Field label="Template" hint="Use {value} where each row should be inserted."><textarea rows={4} value={template} onChange={(event) => setTemplate(event.target.value)} /></Field>
          <Field label="Values" hint={`${preview.length} output rows`}><textarea rows={8} value={values} onChange={(event) => setValues(event.target.value)} /></Field>
          <Disclosure title="Execution details" summary="Mode and scheduling">
            <div className="control-grid two"><Field label="Optimization mode"><select value={mode} disabled={!available.researchModes.includes('graph')} onChange={(event) => setMode(event.target.value)}><option value="upstream">Upstream · safe</option>{available.researchModes.includes('graph') && <option value="graph">Graph · research only</option>}</select></Field></div>
          </Disclosure>
          {!available.tensorBatch ? <Notice tone="info">Baseline mode has no tensor-batch or batch-restore contract. Studio safely submits scalar requests in source order; the Voicebox queue remains the only inference owner.</Notice> : batchSize > 4 ? <Notice tone="warning">B6/B8 are shape experiments, not qualified settings. Monitor VRAM and failures. B4 is the largest measured configuration, not a model hard limit.</Notice> : (
            <Notice tone="success">B2 and B4 measured 1.78× and 2.77× aggregate throughput in the bounded same-voice screen. This does not improve interactive latency or TTFA.</Notice>
          )}
          <Button variant="primary" onClick={run} disabled={pending}>{pending ? <LoaderCircle className="spin" size={16} /> : <Zap size={16} />} Queue {preview.length || 0} outputs</Button>
        </div>
        <aside className="batch-preview">
          <div className="aside-heading"><span className="eyebrow">Preview</span><strong>Expanded rows</strong></div>
          <div className="preview-list">{preview.slice(0, 20).map((text, index) => <div key={`${index}-${text}`}><span>{String(index + 1).padStart(2, '0')}</span><p>{text}</p></div>)}</div>
          {preview.length > 20 && <p className="muted-copy">+ {preview.length - 20} additional rows</p>}
          <div className="recent-batches"><span className="eyebrow">Recent batch jobs</span>{recentBatches.filter((item) => item.source === 'studio_batch').slice(0, 4).map((batch) => <button key={batch.batch_id} onClick={() => { localStorage.setItem('voicebox-studio-history-kind', JSON.stringify('batch')); window.location.hash = '/history'; }}><strong>{batch.completed}/{batch.total}</strong><span>Open in History</span><Pill tone={batch.failed ? 'danger' : batch.active ? 'active' : 'success'}>{batch.active ? 'running' : batch.failed ? `${batch.failed} failed` : 'complete'}</Pill></button>)}</div>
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

export function ResearchPage({ profiles, capabilities, notify, refresh }: PageProps) {
  const available = studioFeatureAvailability(capabilities);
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
  useEffect(() => {
    if (!available.tensorBatch) setBatchSize(1);
    if (!available.researchModes.includes(mode as 'upstream' | 'fast' | 'graph')) setMode('upstream');
  }, [available.researchModes, available.tensorBatch, mode]);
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
      {!available.tensorBatch && <Notice tone="info">Voicebox baseline exposes only the safe upstream scalar path. Enhanced tensor and graph recipes are hidden.</Notice>}
      <div className="preset-grid">{RESEARCH_PRESETS.filter((preset) => available.researchModes.includes(preset.mode) && (preset.batch === 1 || available.tensorBatch)).map((preset) => <button key={preset.id} onClick={() => applyPreset(preset)} className={mode === preset.mode && batchSize === preset.batch && chunking === preset.chunk ? 'selected' : ''}><div><CircleGauge size={20} /><Pill tone={preset.risk === 'Low' ? 'success' : preset.risk === 'Critical' ? 'danger' : 'warning'}>{preset.risk} risk</Pill></div><strong>{preset.name}</strong><span>{preset.speed}</span><p>{preset.detail}</p></button>)}</div>
      <div className="research-layout">
        <div className="studio-card">
          <div className="control-grid four"><ProfileSelect profiles={profiles} value={profileId} onChange={setProfileId} /><LanguageSelect value={language} onChange={setLanguage} /><Field label="Mode"><select value={mode} disabled={!available.researchModes.includes('graph')} onChange={(event) => setMode(event.target.value)}><option value="upstream">Upstream</option>{available.researchModes.includes('graph') && <option value="graph">Graph research</option>}</select></Field><Field label="Batch"><select value={batchSize} disabled={!available.tensorBatch} onChange={(event) => setBatchSize(Number(event.target.value))}>{[1, 2, 4, 6, 8].map((size) => <option key={size} value={size}>B{size}{size > 4 ? ' · experimental' : ''}</option>)}</select></Field></div>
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
  const [seriesLibrary, setSeriesLibrary] = usePersistentState<Array<{ id: string; name: string; format: string }>>('voicebox-studio-podcast-series-v1', []);
  const promptInput = () => ({
    topic: draft.topic,
    targetLength: draft.targetLength,
    tone: draft.tone,
    speakers: draft.promptSpeakers,
    formatBrief: draft.formatBrief,
    seriesName: draft.seriesName,
    existingSeries: Boolean(draft.seriesId),
  });
  const updateSpeaker = (index: number, field: 'name' | 'role', value: string) => setDraft((current) => ({
    ...current,
    promptSpeakers: current.promptSpeakers.map((speaker, speakerIndex) => speakerIndex === index ? { ...speaker, [field]: value } : speaker),
  }));
  const createPrompt = () => {
    try {
      setPrompt(buildPodcastPrompt(promptInput()));
    } catch (error) { notify(error instanceof Error ? error.message : 'Could not build the prompt.'); }
  };
  const copy = async () => {
    if (!prompt) createPrompt();
    const value = prompt || buildPodcastPrompt(promptInput());
    await navigator.clipboard.writeText(value);
    notify('LLM prompt copied.');
  };
  const choosePreset = (presetId: string) => {
    const preset = PODCAST_FORMAT_PRESETS.find((item) => item.id === presetId) || PODCAST_FORMAT_PRESETS[0];
    setDraft((current) => ({ ...current, formatPreset: preset.id, formatBrief: preset.brief, seriesId: undefined, seriesName: '' }));
    setPrompt('');
  };
  const chooseSeries = (seriesId: string) => {
    const series = seriesLibrary.find((item) => item.id === seriesId);
    setDraft((current) => ({ ...current, seriesId: series?.id, seriesName: series?.name || '', formatBrief: series?.format || current.formatBrief }));
    setPrompt('');
  };
  const saveSeries = () => {
    const name = draft.seriesName?.trim();
    const format = draft.formatBrief?.trim();
    if (!name || !format) return notify('Enter a series name and paste its reusable format first.');
    const id = draft.seriesId || crypto.randomUUID();
    setSeriesLibrary((current) => [...current.filter((item) => item.id !== id), { id, name, format }]);
    setDraft((current) => ({ ...current, seriesId: id }));
    notify(`Series “${name}” saved for future episode prompts.`);
  };
  return (
    <div className="prompt-layout">
      <div className="studio-card prompt-editor">
        <Notice tone="info"><strong>This step is editorial only.</strong> It creates no Voicebox profiles and embeds no voice IDs. The imported script later defines the production cast.</Notice>
        <div className="control-grid two"><Field label="Format preset"><select value={draft.seriesId ? '' : (draft.formatPreset || 'writers-room')} onChange={(event) => choosePreset(event.target.value)}><option value="" disabled>Using saved series</option>{PODCAST_FORMAT_PRESETS.map((preset) => <option key={preset.id} value={preset.id}>{preset.name}</option>)}</select></Field><Field label="Existing podcast series"><select value={draft.seriesId || ''} onChange={(event) => chooseSeries(event.target.value)}><option value="">New series / standalone episode</option>{seriesLibrary.map((series) => <option key={series.id} value={series.id}>{series.name}</option>)}</select></Field></div>
        <div className="control-grid two"><Field label="Series name"><input value={draft.seriesName || ''} onChange={(event) => setDraft((current) => ({ ...current, seriesName: event.target.value }))} placeholder="Saved name for future episodes" /></Field><div className="series-save"><Button variant="ghost" onClick={saveSeries}><Save size={15} /> Save / update series</Button></div></div>
        <Field label="Reusable podcast format / series bible" hint={draft.seriesId ? 'Passed as authoritative context; format-worldbuilding is skipped.' : 'For a new series, paste the PODCAST_FORMAT block returned by the LLM here, then save it.'}><textarea rows={7} value={draft.formatBrief || PODCAST_FORMAT_PRESETS[0].brief} onChange={(event) => setDraft((current) => ({ ...current, formatBrief: event.target.value, seriesId: undefined }))} /></Field>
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
  return <div className="podcast-stepper">{steps.map((label, index) => { const number = index + 1; return <button key={label} disabled={number > step} className={step === number ? 'active' : step > number ? 'complete' : ''} onClick={() => onStep(number)}><i>{step > number ? <Check size={14} /> : number}</i><span>{label}</span></button>; })}</div>;
}

function PodcastJobWorkspace({ batchId, profiles, notify, refresh, onNew }: {
  batchId: string;
  profiles: Profile[];
  notify: (message: string) => void;
  refresh: () => Promise<void>;
  onNew: () => void;
}) {
  const [detail, setDetail] = useState<PodcastJobDetail | null>(null);
  const [edits, setEdits] = useState<Record<number, Partial<PreparedPodcastRow>>>({});
  const [mix, setMix] = useState<PodcastMixSettings>(DEFAULT_MIX_SETTINGS);
  const [pending, setPending] = useState<string | null>(null);
  const [editingTitle, setEditingTitle] = useState(false);
  const [titleDraft, setTitleDraft] = useState('');
  const [matrixQuery, setMatrixQuery] = useState('');
  const [matrixStatus, setMatrixStatus] = useState<'all' | HistoryJobStatus>('all');
  const [matrixLimit, setMatrixLimit] = useState(40);
  const load = useCallback(async () => {
    try {
      const next = await studioApi.podcastJob(batchId);
      setDetail(next);
      setMix((current) => current === DEFAULT_MIX_SETTINGS ? next.job.mixSettings : current);
    } catch (error) { notify(error instanceof Error ? error.message : 'Podcast job could not be opened.'); }
  }, [batchId, notify]);
  useEffect(() => {
    let stopped = false;
    const poll = async () => { if (!stopped) await load(); };
    void poll();
    const timer = window.setInterval(() => void poll(), 2500);
    return () => { stopped = true; window.clearInterval(timer); };
  }, [load]);
  useEffect(() => setMatrixLimit(40), [matrixQuery, matrixStatus]);
  if (!detail) return <div className="studio-card empty-result"><LoaderCircle className="spin" size={28} /><strong>Opening Podcast job…</strong></div>;
  const rows = detail.job.rows.map((row) => ({ ...row, ...(edits[row.order] || {}) }));
  const filteredRows = rows.filter((row) => {
    const rowStatus: HistoryJobStatus = row.status === 'completed' ? 'complete' : row.status === 'failed' ? 'attention' : 'active';
    const matchesStatus = matrixStatus === 'all' || matrixStatus === rowStatus;
    const needle = matrixQuery.trim().toLowerCase();
    const matchesQuery = !needle || `${row.order} ${row.speaker} ${row.text} ${row.language}`.toLowerCase().includes(needle);
    return matchesStatus && matchesQuery;
  });
  const visibleRows = filteredRows.slice(0, matrixLimit);
  const completed = rows.filter((row) => row.status === 'completed').length;
  const failed = rows.filter((row) => row.status === 'failed').length;
  const active = rows.length - completed - failed;
  const groups = new Map<number, number>();
  let duration = 0; let scalar = 0;
  rows.forEach((row) => {
    duration += row.duration || row.performance?.audio_duration_seconds || 0;
    const group = row.performance?.batch_group_index; const seconds = row.performance?.batch_inference_seconds;
    if (group != null && seconds != null) groups.set(group, seconds); else scalar += row.performance?.inference_seconds || 0;
  });
  const inference = scalar + [...groups.values()].reduce((sum, value) => sum + value, 0);
  const updateRow = (order: number, patch: Partial<PreparedPodcastRow>) => setEdits((current) => ({ ...current, [order]: { ...(current[order] || {}), ...patch } }));
  const repeat = async (row: typeof rows[number]) => {
    if (!row.generationId) return;
    setPending(`repeat-${row.order}`);
    try { await studioApi.regenerate(row.generationId); notify(`Turn ${row.order} queued as another take.`); await load(); }
    catch (error) { notify(error instanceof Error ? error.message : 'Repeat failed.'); }
    finally { setPending(null); }
  };
  const rerender = async (row: typeof rows[number]) => {
    setPending(`rerender-${row.order}`);
    try { await studioApi.rerenderPodcastRow(batchId, row); setEdits((current) => { const next = { ...current }; delete next[row.order]; return next; }); notify(`Turn ${row.order} queued with the edited production settings.`); await load(); }
    catch (error) { notify(error instanceof Error ? error.message : 'Rerender failed.'); }
    finally { setPending(null); }
  };
  const exportJob = async () => {
    if (completed !== rows.length) return notify('Every current take must complete before export.');
    setPending('export');
    try {
      const blob = await studioApi.podcastExport({ jobId: detail.job.jobId, batchId, title: detail.job.title, preparedRows: rows, mixSettings: mix });
      const url = URL.createObjectURL(blob); const anchor = document.createElement('a'); anchor.href = url; anchor.download = `${detail.job.title || 'voicebox-podcast'}.zip`; anchor.click(); URL.revokeObjectURL(url);
      notify('A new mix revision was exported from the existing turn audio.'); await load();
    } catch (error) { notify(error instanceof Error ? error.message : 'Podcast export failed.'); }
    finally { setPending(null); }
  };
  const cancel = async () => {
    setPending('cancel');
    try {
      const original = await studioApi.batch(batchId);
      const activeOriginalIds = original.items.filter((row) => !['completed', 'failed'].includes(row.status)).map((row) => row.id);
      if (activeOriginalIds.length) await studioApi.cancelBatch(batchId, activeOriginalIds);
      const replacementIds = rows.reduce<string[]>((ids, row) => {
        const generationId = row.generationId;
        if (!['completed', 'failed'].includes(row.status || '') && generationId && !original.items.some((originalRow) => originalRow.id === generationId)) ids.push(generationId);
        return ids;
      }, []);
      await Promise.all(replacementIds.map((id) => studioApi.cancelGeneration(id).catch(() => undefined)));
      notify('Cancellation requested for every active take in this job.'); await load(); await refresh();
    } catch (error) { notify(error instanceof Error ? error.message : 'Cancellation failed.'); }
    finally { setPending(null); }
  };
  const saveTitle = async () => {
    const title = titleDraft.trim();
    if (!title) return notify('Podcast title cannot be empty.');
    setPending('title');
    try {
      const next = await studioApi.renamePodcastJob(batchId, title);
      setDetail(next);
      setEditingTitle(false);
      notify('Podcast title updated.');
      await refresh();
    } catch (error) { notify(error instanceof Error ? error.message : 'Podcast title could not be updated.'); }
    finally { setPending(null); }
  };
  return <section>
    <SectionTitle eyebrow="Podcast job" title={editingTitle ? <span className="podcast-title-editor"><input autoFocus value={titleDraft} maxLength={160} aria-label="Podcast title" onChange={(event) => setTitleDraft(event.target.value)} onKeyDown={(event) => { if (event.key === 'Enter') void saveTitle(); if (event.key === 'Escape') setEditingTitle(false); }} /><button aria-label="Save Podcast title" disabled={pending === 'title'} onClick={() => void saveTitle()}><Save size={18} /></button><button aria-label="Cancel Podcast title edit" onClick={() => setEditingTitle(false)}><X size={18} /></button></span> : <span className="podcast-title-display">{detail.job.title}<button aria-label="Rename Podcast" onClick={() => { setTitleDraft(detail.job.title); setEditingTitle(true); }}><Pencil size={17} /></button></span>} description={`Batch ${batchId.slice(0, 8)} · B${detail.job.batchSize} · ${detail.job.mode} · ${new Date(detail.job.createdAt).toLocaleString()}`} action={<Button variant="primary" onClick={onNew}><Plus size={15} /> Prepare another Podcast</Button>} />
    {detail.job.inferred && <Notice tone="warning">This job predates durable Podcast snapshots. Voice, text and generation settings were recovered from history; original speaker labels and pauses were not persisted and therefore use profile names and 350 ms defaults.</Notice>}
    <div className="metric-grid four podcast-job-summary"><div className="metric-card"><span>Progress</span><strong>{completed}/{rows.length}</strong></div><div className="metric-card"><span>Audio</span><strong>{formatNumber(duration)} s</strong></div><div className="metric-card"><span>Inference</span><strong>{formatNumber(inference)} s</strong></div><div className="metric-card"><span>RTF</span><strong>{formatNumber(duration ? inference / duration : null, 3)}</strong></div></div>
    <div className="studio-card podcast-job-controls">
      <div className="step-heading"><i><Scissors size={16} /></i><div><h2>Mix without regenerating</h2><p>Change transitions and export another revision from the completed WAV turns.</p></div></div>
      <div className="control-grid four"><Field label="Preset"><select value={mix.preset} onChange={(event) => setMix({ ...mix, preset: event.target.value as PodcastMixSettings['preset'] })}><option value="off">Off</option><option value="normal">Normal</option><option value="dynamic">Dynamic</option><option value="advanced">Advanced</option></select></Field><Field label="Curve"><select value={mix.curve} onChange={(event) => setMix({ ...mix, curve: event.target.value as PodcastMixSettings['curve'] })}><option value="equal_power">Equal power</option><option value="s_curve">S-curve</option><option value="linear">Linear</option></select></Field><Field label="Default ms"><input type="number" min={0} max={1000} value={mix.defaultCrossfadeMs} onChange={(event) => setMix({ ...mix, defaultCrossfadeMs: Number(event.target.value) })} /></Field><Field label="Cutoff ms"><input type="number" min={2} max={500} value={mix.cutoffFadeMs} onChange={(event) => setMix({ ...mix, cutoffFadeMs: Number(event.target.value) })} /></Field></div>
      {(mix.preset === 'dynamic' || mix.preset === 'advanced') && <div className="control-grid four"><Field label="Short ≤ chars"><input type="number" value={mix.shortLineChars} onChange={(event) => setMix({ ...mix, shortLineChars: Number(event.target.value) })} /></Field><Field label="Short fade ms"><input type="number" value={mix.shortCrossfadeMs} onChange={(event) => setMix({ ...mix, shortCrossfadeMs: Number(event.target.value) })} /></Field><Field label="Long ≥ chars"><input type="number" value={mix.longLineChars} onChange={(event) => setMix({ ...mix, longLineChars: Number(event.target.value) })} /></Field><Field label="Long fade ms"><input type="number" value={mix.longCrossfadeMs} onChange={(event) => setMix({ ...mix, longCrossfadeMs: Number(event.target.value) })} /></Field></div>}
      <div className="control-grid two"><Field label="Format"><select value={mix.includeMp3 ? 'both' : 'wav'} onChange={(event) => setMix({ ...mix, includeMp3: event.target.value === 'both' })}><option value="wav">WAV</option><option value="both">WAV + MP3</option></select></Field><Field label="MP3 bitrate"><select disabled={!mix.includeMp3} value={mix.mp3BitrateKbps} onChange={(event) => setMix({ ...mix, mp3BitrateKbps: Number(event.target.value) as PodcastMixSettings['mp3BitrateKbps'] })}>{[128, 192, 256, 320].map((rate) => <option key={rate}>{rate}</option>)}</select></Field></div>
      <div className="form-actions"><Button variant="danger" disabled={!active || pending === 'cancel'} onClick={() => void cancel()}>Cancel active takes</Button><Button disabled={!detail.hasExports} onClick={() => void studioApi.openPodcastDirectory(batchId).catch((error) => notify(error.message))}><FolderOpen size={15} /> Open export folder</Button><Button variant="primary" disabled={completed !== rows.length || pending === 'export'} onClick={() => void exportJob()}><ArrowDownToLine size={15} /> Export new revision</Button></div>
    </div>
    <div className="studio-card podcast-job-matrix"><div className="step-heading"><i><Mic2 size={16} /></i><div><h2>Turn matrix</h2><p>Edit a row and rerender only that line, or repeat the exact current settings as a new version.</p></div></div>
      <div className="matrix-toolbar"><label className="history-search"><Search size={16} /><input value={matrixQuery} onChange={(event) => setMatrixQuery(event.target.value)} placeholder="Search turn, speaker, or text" /></label><div className="history-filter-row compact">{([['all', 'All'], ['active', 'Active'], ['attention', 'Needs attention'], ['complete', 'Complete']] as const).map(([value, label]) => <button key={value} className={matrixStatus === value ? 'active' : ''} onClick={() => setMatrixStatus(value)}>{label}</button>)}</div><span>Showing {Math.min(visibleRows.length, filteredRows.length)} of {filteredRows.length}</span></div>
      <div className="podcast-matrix-scroll">{visibleRows.map((row) => <article className={`podcast-matrix-row ${row.status || 'ready'}`} key={row.order}>
        <span className="matrix-order">{String(row.order).padStart(3, '0')}</span>
        <Field label="Speaker"><input value={row.speaker} onChange={(event) => updateRow(row.order, { speaker: event.target.value })} /></Field>
        <ProfileSelect profiles={profiles} value={row.profileId} onChange={(profileId) => updateRow(row.order, { profileId })} label="Voice" />
        <Field label="Text"><textarea rows={2} value={row.text} onChange={(event) => updateRow(row.order, { text: event.target.value })} /></Field>
        <LanguageSelect value={row.language} onChange={(language) => updateRow(row.order, { language })} label="Language" />
        <Field label="Pause ms"><input type="number" min={-5000} max={5000} value={row.pauseMs} onChange={(event) => updateRow(row.order, { pauseMs: Number(event.target.value) })} /></Field>
        <div className="matrix-take"><Pill tone={statusTone(row.status || 'ready')}>{row.status || 'ready'}</Pill>{row.generationId && row.status === 'completed' && <audio controls preload="none" src={audioUrl(row.generationId)} />}</div>
        <div className="matrix-actions"><Button variant="ghost" disabled={row.status !== 'completed' || pending === `repeat-${row.order}`} onClick={() => void repeat(row)}><RotateCcw size={14} /> Repeat</Button><Button disabled={pending === `rerender-${row.order}`} onClick={() => void rerender(row)}><RefreshCw size={14} /> Rerender</Button></div>
      </article>)}</div>
      {matrixLimit < filteredRows.length && <div className="matrix-load-more"><Button variant="ghost" onClick={() => setMatrixLimit((current) => current + 40)}>Show 40 more turns</Button></div>}
      {!filteredRows.length && <div className="empty-result"><Search size={26} /><strong>No matching turns</strong></div>}
    </div>
  </section>;
}

export function PodcastPage({ profiles, recentBatches, capabilities, notify, refresh }: PageProps) {
  const available = studioFeatureAvailability(capabilities);
  const [view, setView] = usePersistentState<'prompt' | 'produce'>('voicebox-studio-podcast-view', 'prompt');
  const [draft, setDraft] = usePersistentState<PodcastDraft>('voicebox-studio-podcast-draft-v2', EMPTY_PODCAST);
  const [busy, setBusy] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [selectedJobId, setSelectedJobId] = usePersistentState<string | null>('voicebox-studio-selected-podcast-job', null);
  const [showDraft, setShowDraft] = useState(false);
  const mixSettings = { ...DEFAULT_MIX_SETTINGS, ...(draft.mixSettings || {}) };
  const setMix = (patch: Partial<PodcastMixSettings>) => setDraft((current) => ({ ...current, mixSettings: { ...DEFAULT_MIX_SETTINGS, ...(current.mixSettings || {}), ...patch } }));
  const setScriptText = (scriptText: string) => setDraft((current) => ({
    ...current,
    scriptText,
    scriptRows: [],
    mappings: [],
    preparedRows: [],
    batchId: undefined,
    jobId: undefined,
    step: 1,
  }));

  useEffect(() => {
    if (!capabilities) return;
    const reconciled = reconcilePodcastDraftCapabilities(draft, capabilities);
    if (reconciled !== draft) setDraft(reconciled);
    if (!available.podcastDurable && selectedJobId) {
      setSelectedJobId(null);
      setShowDraft(true);
    }
  }, [available.podcastDurable, capabilities, draft, selectedJobId, setDraft, setSelectedJobId]);

  useEffect(() => {
    if (!available.podcastDurable) return;
    if (showDraft) return;
    if (selectedJobId) return;
    if (draft.batchId && draft.step === 4) setSelectedJobId(draft.batchId);
    else {
      const active = recentBatches.find((batch) => batch.source === 'studio_podcast' && batch.active > 0);
      if (active) setSelectedJobId(active.batch_id);
    }
  }, [available.podcastDurable, draft.batchId, draft.step, recentBatches, selectedJobId, setSelectedJobId, showDraft]);

  useEffect(() => {
    if (!available.podcastDurable || !draft.batchId || draft.step !== 4 || !draft.preparedRows.length || draft.preparedRows.some((row) => !row.generationId)) return;
    void studioApi.savePodcastJob({ ...draft, jobId: draft.batchId }).catch(() => undefined);
  }, [available.podcastDurable, draft.batchId]);

  const updateFromScript = () => {
    try {
      const rows = parsePodcastScript(draft.scriptText).sort((left, right) => left.sourceOrder - right.sourceOrder);
      const episodeId = draft.episodeId || `episode-${crypto.randomUUID()}`;
      const importedScriptId = draft.importedScriptId || `script-${crypto.randomUUID()}`;
      const sourceFormat = /^\s*(?:```(?:csv)?\s*)?order\s*,/i.test(draft.scriptText) ? 'csv' : 'speaker-labelled';
      createImportedScriptContract({ id: importedScriptId, episodeId, sourceFormat, rows });
      const speakers = [...new Set(rows.map((row) => row.speaker))];
      const existing = new Map(draft.mappings.map((mapping) => [mapping.speaker, mapping]));
      const mappings = speakers.map((speaker) => existing.get(speaker) || { speaker, profileId: '', defaultLanguage: 'de' });
      setDraft((current) => ({ ...current, episodeId, importedScriptId, scriptRows: rows, mappings, step: 2, preparedRows: [], batchId: undefined, jobId: undefined }));
      notify(`${rows.length} turns and ${speakers.length} speakers detected.`);
    } catch (error) { notify(error instanceof Error ? error.message : 'Script could not be parsed.'); }
  };

  const readFile = async (file?: File) => {
    if (!file) return;
    const scriptText = await file.text();
    const filenameTitle = file.name.replace(/\.[^.]+$/, '').replace(/[_-]+/g, ' ').trim();
    setDraft((current) => ({
      ...current,
      title: current.title.trim() || filenameTitle,
      scriptText,
      scriptRows: [],
      mappings: [],
      preparedRows: [],
      batchId: undefined,
      jobId: undefined,
      step: 1,
    }));
    notify(`${file.name} imported. Review and detect its speakers.`);
  };

  const setMapping = (speaker: string, patch: Partial<SpeakerMapping>) => setDraft((current) => ({
    ...current,
    mappings: current.mappings.map((mapping) => mapping.speaker === speaker ? { ...mapping, ...patch } : mapping),
    preparedRows: [],
    batchId: undefined,
    jobId: undefined,
    step: 2,
  }));

  const prepareRows = (): PreparedPodcastRow[] => {
    const mappingBySpeaker = new Map(draft.mappings.map((mapping) => [mapping.speaker, mapping]));
    const rows: PreparedPodcastRow[] = [];
    for (const source of draft.scriptRows) {
      const mapping = mappingBySpeaker.get(source.speaker);
      if (!mapping?.profileId) throw new Error(`Choose a voice profile for ${source.speaker}.`);
      const chunks = splitTurn(source.text, 800);
      chunks.forEach((text, chunkIndex) => {
        rows.push({
          ...source,
          order: rows.length + 1,
          text,
          profileId: mapping.profileId,
          language: source.language || mapping.defaultLanguage,
          pauseMs: chunkIndex === chunks.length - 1 ? source.pauseMs : 120,
          status: 'ready',
        });
      });
    }
    return rows;
  };

  const goToReview = () => {
    try {
      const preparedRows = prepareRows();
      setDraft((current) => ({ ...current, preparedRows, step: 3 }));
    }
    catch (error) { notify(error instanceof Error ? error.message : 'Voice mapping is incomplete.'); }
  };

  const render = async () => {
    if (!available.podcastSerial) return notify('This server is missing the core generation or profile-sample contract required by Podcast.');
    let rows: PreparedPodcastRow[];
    try { rows = prepareRows(); } catch (error) { return notify(error instanceof Error ? error.message : 'Podcast is not ready.'); }
    if (rows.length > 500) return notify(`This script expands to ${rows.length} chunks. The resumable job limit is 500.`);
    setBusy(true);
    try {
      const queued = await studioApi.generateBatch(rows.map((row) => ({ profile_id: row.profileId, text: row.text, language: row.language, seed: 42 })), { batchSize: available.tensorBatch ? draft.batchSize : 1, mode: draft.mode, source: 'studio_podcast' });
      const preparedRows = rows.map((row, index) => ({ ...row, generationId: queued.generations[index].id, status: queued.generations[index].status }));
      const fallbackTitle = draft.scriptRows[0]?.text.split(/\s+/).slice(0, 8).join(' ') || 'Voicebox Podcast';
      const queuedDraft = { ...draft, title: draft.title.trim() || fallbackTitle, step: 4, jobId: queued.batch_id, batchId: queued.batch_id, preparedRows };
      setDraft(queuedDraft);
      if (available.podcastDurable) {
        await studioApi.savePodcastJob(queuedDraft);
        setSelectedJobId(queued.batch_id);
        setShowDraft(false);
        notify(`${rows.length} podcast chunks queued as a durable enhanced job.`);
      } else {
        notify(`${rows.length} podcast chunks queued through baseline /generate. Draft and generation IDs remain in this browser; remix/export are unavailable.`);
      }
      await refresh();
    } catch (error) { notify(error instanceof Error ? error.message : 'Podcast render could not be queued.'); }
    finally { setBusy(false); }
  };

  useEffect(() => {
    if (!draft.batchId || draft.step !== 4) return;
    let cancelled = false;
    const poll = async () => {
      try {
        const batch = available.tensorBatch
          ? await studioApi.batch(draft.batchId as string)
          : { items: await Promise.all(draft.preparedRows.map((row) => row.generationId ? studioApi.generation(row.generationId) : Promise.resolve(null))) };
        if (cancelled) return;
        setDraft((current) => ({ ...current, preparedRows: current.preparedRows.map((row, index) => {
          const generation = batch.items.find((item) => item?.batch_index === index) || batch.items[index];
          return generation ? { ...row, generationId: generation.id, status: generation.status, error: generation.error, performance: generation.performance, duration: generation.duration } : row;
        }) }));
      } catch { /* backend may still be starting */ }
    };
    void poll();
    const timer = window.setInterval(() => void poll(), 2200);
    return () => { cancelled = true; window.clearInterval(timer); };
  }, [available.tensorBatch, draft.batchId, draft.preparedRows, draft.step, setDraft]);

  const completed = draft.preparedRows.filter((row) => row.status === 'completed').length;
  const failed = draft.preparedRows.filter((row) => row.status === 'failed').length;
  const allComplete = draft.preparedRows.length > 0 && completed === draft.preparedRows.length;
  const podcastMetrics = useMemo(() => {
    const groups = new Map<number, number>();
    let scalar = 0;
    let duration = 0;
    draft.preparedRows.forEach((row) => {
      duration += row.duration || row.performance?.audio_duration_seconds || 0;
      const group = row.performance?.batch_group_index;
      const seconds = row.performance?.batch_inference_seconds;
      if (group != null && seconds != null) groups.set(group, seconds);
      else scalar += row.performance?.inference_seconds || 0;
    });
    const inference = scalar + [...groups.values()].reduce((sum, value) => sum + value, 0);
    return { duration, inference, rtf: duration ? inference / duration : null };
  }, [draft.preparedRows]);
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
  const prepareAnotherPodcast = () => {
    setDraft((current) => ({
      ...EMPTY_PODCAST,
      seriesId: current.seriesId,
      seriesName: current.seriesName,
      formatPreset: current.formatPreset,
      formatBrief: current.formatBrief,
      promptSpeakers: current.promptSpeakers,
      targetLength: current.targetLength,
      tone: current.tone,
      batchSize: current.batchSize,
      mode: current.mode,
      mixSettings: current.mixSettings || DEFAULT_MIX_SETTINGS,
    }));
    setSelectedJobId(null);
    setView('produce');
    setShowDraft(true);
  };

  if (available.podcastDurable && selectedJobId && !showDraft) return <PodcastJobWorkspace key={selectedJobId} batchId={selectedJobId} profiles={profiles} notify={notify} refresh={refresh} onNew={prepareAnotherPodcast} />;

  return (
    <section>
      <SectionTitle eyebrow="Podcast studio" title="From editorial brief to mastered episode" description="Prompt creation and TTS production are independent. Import any compatible script, then map its speakers to local voices." action={<div className="segmented large">{selectedJobId && <button onClick={() => setShowDraft(false)}><Clock3 size={15} /> Current job</button>}<button className={view === 'prompt' ? 'active' : ''} onClick={() => setView('prompt')}><WandSparkles size={15} /> Prompt brief</button><button className={view === 'produce' ? 'active' : ''} onClick={() => setView('produce')}><Mic2 size={15} /> Produce script</button></div>} />
      {!available.podcastDurable && <Notice tone="info">Voicebox baseline can import, cast and queue Podcast rows through scalar /generate. Durable jobs, tensor batching, replacement takes, remix and export require Voicebox enhanced or a future Studio companion.</Notice>}
      {view === 'prompt' ? <PromptStudio draft={draft} setDraft={setDraft} notify={notify} /> : (
        <div className="podcast-production">
          <div className="podcast-toolbar"><PodcastStepper step={draft.step} onStep={(step) => setDraft((current) => ({ ...current, step }))} /><Button variant="ghost" onClick={reset}><Trash2 size={15} /> Reset draft</Button></div>
          {draft.step === 1 && <div className="studio-card script-import"><div className="step-heading"><i>1</i><div><h2>Name and import the production script</h2><p>The title follows this job into History and can be renamed later. CSV owns speaker names, turn order, text, optional pause and optional row language.</p></div></div><Field label="Podcast title" hint="Optional. An imported filename or the first script words provide a fallback."><input value={draft.title} maxLength={160} onChange={(event) => setDraft((current) => ({ ...current, title: event.target.value }))} placeholder="e.g. Designing faster local voices" /></Field><div className="script-source"><Field label="Paste CSV or speaker-labelled text"><textarea rows={16} value={draft.scriptText} onChange={(event) => setScriptText(event.target.value)} placeholder={'order,speaker,text,pause_ms,language\n1,Host,"Welcome to the show",350,en'} /></Field><aside><label className="file-drop tall"><FileUp size={24} /><strong>Import script file</strong><span>CSV or UTF-8 text</span><input type="file" accept=".csv,.txt,text/csv,text/plain" onChange={(event) => void readFile(event.target.files?.[0])} /></label><Notice tone="info">Row language is optional. A blank value uses that speaker’s production default. Negative pause_ms deliberately interrupts the outgoing speaker.</Notice></aside></div><div className="form-actions"><Button variant="primary" onClick={updateFromScript}>Detect speakers <ArrowRight size={16} /></Button></div></div>}
          {draft.step === 2 && <div className="studio-card"><div className="step-heading"><i>2</i><div><h2>Cast the detected speakers</h2><p>Voice profiles and default language stay outside the script, so the same CSV can render in another environment.</p></div></div><div className="mapping-grid">{draft.mappings.map((mapping) => <article className="mapping-card" key={mapping.speaker}><div className="speaker-avatar">{mapping.speaker.slice(0, 1).toUpperCase()}</div><div><strong>{mapping.speaker}</strong><span>{draft.scriptRows.filter((row) => row.speaker === mapping.speaker).length} turns</span></div><ProfileSelect profiles={profiles} value={mapping.profileId} onChange={(profileId) => setMapping(mapping.speaker, { profileId })} label="Voice clone" /><LanguageSelect value={mapping.defaultLanguage} onChange={(defaultLanguage) => setMapping(mapping.speaker, { defaultLanguage })} label="Default language" /></article>)}</div><div className="form-actions"><Button onClick={() => setDraft((current) => ({ ...current, step: 1 }))}>Back</Button><Button variant="primary" onClick={goToReview}>Review production <ArrowRight size={16} /></Button></div></div>}
          {draft.step === 3 && (
            <div className="review-layout">
              <div className="studio-card">
                <div className="step-heading"><i>3</i><div><h2>Review the render plan</h2><p>Long turns are sentence-split to 800 characters; order is restored after length-bucketed generation.</p></div></div>
                <div className="control-grid two">
                  <Field label="Batch strategy"><select value={draft.batchSize} disabled={!available.tensorBatch} onChange={(event) => setDraft((current) => ({ ...current, batchSize: Number(event.target.value) }))}><option value={1}>B1 · scalar</option><option value={2}>B2 · qualified</option><option value={4}>B4 · qualified maximum</option><option value={6}>B6 · experimental</option><option value={8}>B8 · experimental</option></select></Field>
                  <Field label="Execution mode"><select value={draft.mode} disabled={!available.researchModes.includes('graph')} onChange={(event) => setDraft((current) => ({ ...current, mode: event.target.value as 'upstream' | 'graph' }))}><option value="upstream">Upstream · safe</option>{available.researchModes.includes('graph') && <option value="graph">Graph · known omissions</option>}</select></Field>
                </div>
                <Disclosure title="Podcast transitions" summary={`${mixSettings.preset} · ${mixSettings.curve} · ${mixSettings.includeMp3 ? 'WAV + MP3' : 'WAV'}`}>
                  <div className="control-grid three">
                    <Field label="Preset"><select value={mixSettings.preset} onChange={(event) => setMix({ preset: event.target.value as PodcastMixSettings['preset'] })}><option value="off">Off · exact CSV pauses</option><option value="normal">Normal · consistent handoff</option><option value="dynamic">Dynamic · line-length aware</option><option value="advanced">Advanced · custom values</option></select></Field>
                    <Field label="Curve"><select value={mixSettings.curve} disabled={mixSettings.preset === 'off'} onChange={(event) => setMix({ curve: event.target.value as PodcastMixSettings['curve'] })}><option value="equal_power">Equal power</option><option value="s_curve">S-curve</option><option value="linear">Linear</option></select></Field>
                    <Field label="Default crossfade ms"><input type="number" min={0} max={1000} value={mixSettings.defaultCrossfadeMs} disabled={mixSettings.preset === 'off'} onChange={(event) => setMix({ defaultCrossfadeMs: Number(event.target.value) })} /></Field>
                  </div>
                  {(mixSettings.preset === 'dynamic' || mixSettings.preset === 'advanced') && <div className="control-grid four">
                    <Field label="Short line ≤ chars"><input type="number" min={1} max={800} value={mixSettings.shortLineChars} onChange={(event) => setMix({ shortLineChars: Number(event.target.value) })} /></Field>
                    <Field label="Short crossfade ms"><input type="number" min={0} max={1000} value={mixSettings.shortCrossfadeMs} onChange={(event) => setMix({ shortCrossfadeMs: Number(event.target.value) })} /></Field>
                    <Field label="Long line ≥ chars"><input type="number" min={1} max={2000} value={mixSettings.longLineChars} onChange={(event) => setMix({ longLineChars: Number(event.target.value) })} /></Field>
                    <Field label="Long crossfade ms"><input type="number" min={0} max={1000} value={mixSettings.longCrossfadeMs} onChange={(event) => setMix({ longCrossfadeMs: Number(event.target.value) })} /></Field>
                  </div>}
                  <div className="control-grid three">
                    <Field label="Interruption cutoff ms"><input type="number" min={2} max={500} value={mixSettings.cutoffFadeMs} disabled={mixSettings.preset === 'off'} onChange={(event) => setMix({ cutoffFadeMs: Number(event.target.value) })} /></Field>
                    <Field label="Export format"><select value={mixSettings.includeMp3 ? 'wav-mp3' : 'wav'} onChange={(event) => setMix({ includeMp3: event.target.value === 'wav-mp3' })}><option value="wav">WAV bundle</option><option value="wav-mp3">WAV + MP3</option></select></Field>
                    <Field label="MP3 bitrate"><select value={mixSettings.mp3BitrateKbps} disabled={!mixSettings.includeMp3} onChange={(event) => setMix({ mp3BitrateKbps: Number(event.target.value) as PodcastMixSettings['mp3BitrateKbps'] })}>{[128, 192, 256, 320].map((rate) => <option key={rate} value={rate}>{rate} kbps</option>)}</select></Field>
                  </div>
                  <Notice tone="info">The selected crossfade shortens positive CSV pauses. If it exceeds the pause, turns overlap. Negative pause_ms always starts the next speaker early and fades the outgoing speaker down over the cutoff window.</Notice>
                </Disclosure>
                {!available.tensorBatch ? <Notice tone="info">Baseline scheduling uses B1 upstream requests in source order.</Notice> : (draft.batchSize > 4 || draft.mode === 'graph') ? <Notice tone="warning">This selection is not production-qualified. B6/B8 are unmeasured shape experiments; Graph has known severe semantic failures.</Notice> : <Notice tone="success">B{draft.batchSize} uses the safe upstream model path. B4 measured 2.77× aggregate throughput in a bounded same-voice screen.</Notice>}
                <div className="form-actions"><Button onClick={() => setDraft((current) => ({ ...current, step: 2 }))}>Back</Button><Button variant="primary" onClick={render} disabled={busy || !available.podcastSerial}>{busy ? <LoaderCircle className="spin" size={16} /> : <Play size={16} />} Render {draft.preparedRows.length} chunks</Button></div>
              </div>
              <aside className="review-summary"><span className="eyebrow">Production summary</span><div className="metric-grid two"><div className="metric-card"><span>Script turns</span><strong>{draft.scriptRows.length}</strong></div><div className="metric-card"><span>Render chunks</span><strong>{draft.preparedRows.length}</strong></div><div className="metric-card"><span>Speakers</span><strong>{draft.mappings.length}</strong></div><div className="metric-card"><span>Batch</span><strong>B{draft.batchSize}</strong></div></div><div className="turn-preview">{draft.preparedRows.slice(0, 10).map((row) => <div key={row.order}><span>{row.speaker}</span><p>{row.text}</p><em>{row.language}</em></div>)}</div></aside>
            </div>
          )}
          {draft.step === 4 && (
            <div className="render-layout">
              <div className="studio-card render-status">
                <div className="step-heading"><i>{allComplete ? <Check size={18} /> : <LoaderCircle className={failed ? '' : 'spin'} size={18} />}</i><div><h2>{allComplete ? 'Episode rendering complete' : failed ? 'Render needs attention' : 'Rendering in the shared backend'}</h2><p>{available.podcastDurable && draft.batchId ? `Batch ${draft.batchId.slice(0, 8)} · durable backend snapshot` : 'Baseline rows · browser draft plus authoritative generation history'}</p></div></div>
                <div className="render-progress"><div><span style={{ width: `${draft.preparedRows.length ? ((completed + failed) / draft.preparedRows.length) * 100 : 0}%` }} /></div><strong>{completed + failed} / {draft.preparedRows.length}</strong></div>
                <div className="render-stats"><span><Check size={15} /> {completed} complete</span><span><LoaderCircle size={15} /> {Math.max(0, draft.preparedRows.length - completed - failed)} active</span><span><TriangleAlert size={15} /> {failed} failed</span></div>
                <div className="metric-grid three podcast-live-metrics"><div className="metric-card"><span>Generated turns</span><strong>{formatNumber(podcastMetrics.duration)} s</strong></div><div className="metric-card"><span>Batch inference wall</span><strong>{formatNumber(podcastMetrics.inference)} s</strong></div><div className="metric-card"><span>Accumulated RTF</span><strong>{formatNumber(podcastMetrics.rtf, 3)}</strong></div></div>
                <div className="render-turns">{draft.preparedRows.slice(0, 24).map((row) => <div key={row.order} className={row.status || 'ready'}><span>{String(row.order).padStart(3, '0')}</span><strong>{row.speaker}</strong><p>{row.text}</p><Pill tone={statusTone(row.status || 'ready')}>{row.status || 'ready'}</Pill></div>)}</div>
                {draft.preparedRows.length > 24 && <p className="muted-copy">Showing 24 of {draft.preparedRows.length} turns. All rows continue in the backend.</p>}
                <div className="form-actions"><Button variant="danger" onClick={cancel} disabled={allComplete || !capabilities?.features.generation_cancel}>Cancel active render</Button><Button variant="primary" onClick={exportPodcast} disabled={!available.podcastDurable || !allComplete || exporting}>{exporting ? <LoaderCircle className="spin" size={16} /> : <ArrowDownToLine size={16} />} Export {mixSettings.includeMp3 ? 'WAV + MP3' : 'WAV'} bundle</Button></div>
              </div>
              <aside className="resume-panel"><span className="eyebrow">Resume & recent</span><h2>{available.podcastDurable ? 'Nothing gets lost on reload' : 'Baseline continuity'}</h2><p>{available.podcastDurable ? 'The browser restores this script and cast. Backend history remains authoritative for every generated turn. RTF is inference wall divided by total generated turn duration.' : 'The browser retains the draft and generation IDs; Voicebox history remains authoritative for each row. Durable job matrices and exports are not advertised.'}</p>{recentBatches.filter((batch) => batch.source === 'studio_podcast').slice(0, 5).map((batch) => <div className="resume-job" key={batch.batch_id}><div><strong>{batch.batch_id.slice(0, 8)}</strong><span>{new Date(batch.created_at).toLocaleString()} · RTF {formatNumber(batch.inference_rtf, 3)}</span></div><Pill tone={batch.failed ? 'danger' : batch.active ? 'active' : 'success'}>{batch.completed}/{batch.total}</Pill></div>)}<Button variant="ghost" onClick={() => void refresh()}><RefreshCw size={15} /> Refresh backend truth</Button></aside>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
