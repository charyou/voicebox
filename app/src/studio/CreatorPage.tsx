import {
  AlertTriangle,
  ArrowDown,
  ArrowLeft,
  AudioLines,
  BookOpen,
  Bookmark,
  Check,
  ChevronRight,
  Clapperboard,
  Copy,
  CopyPlus,
  Download,
  Ear,
  FileAudio,
  FolderOpen,
  History,
  Library,
  Lightbulb,
  MapPin,
  LoaderCircle,
  Lock,
  Mic2,
  MoreHorizontal,
  Music,
  Pause,
  PenLine,
  Pin,
  Play,
  Plus,
  Redo2,
  RefreshCw,
  Scissors,
  Send,
  ShieldCheck,
  Sparkles,
  Square,
  Trash2,
  Undo2,
  Users,
  VolumeX,
  WandSparkles,
  X,
  Zap,
} from 'lucide-react';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import { studioApi } from './api';
import { Button, Field, Modal, Notice, Pill, SectionTitle } from './components';
import {
  CreatorError,
  ENTRY_LABELS,
  EVENT_LABELS,
  HEARD_LABELS,
  JOBS_READING_A_CUT,
  KIND_LABELS,
  MIX_LEVELS,
  SECTION_LEVEL_LABELS,
  TELLING_LABELS,
  WHERE_LABELS,
  TEMPO_HINTS,
  TEMPO_LABELS,
  dialogueTiming,
  VERSION_KINDS,
  creatorApi,
  cutFileUrl,
  describeChange,
  foldVersions,
  groupDiff,
  emotionFamily,
  estimateMinutes,
  formatBytes,
  formatClock,
  guessIntent,
  intakeSummary,
  laterInTheBook,
  listenItems,
  listenQueue,
  listenSeconds,
  markRange,
  musicUrl,
  partNoun,
  partProgress,
  pickedTake,
  relativeTime,
  restoreMessage,
  speakerColours,
  stateLabel,
  stepTitle,
  takeMethod,
  takeUrl,
  versionTitle,
  videoLinePreview,
} from './creator';
import type {
  AssistantStatus,
  Character,
  CreatorJob,
  CreatorSettings,
  CueSheet,
  CutWithFiles,
  DiffItem,
  EarlierVoice,
  Entry,
  ExportFile,
  HeardVerdict,
  HistoryBrief,
  HistoryView,
  Inventory,
  ListenItem,
  ListenMode,
  MomentMark,
  Overview,
  Part,
  PlanChange,
  RevisionPlan,
  SavedVoice,
  Score,
  ScoreSection,
  ScoreTheme,
  SectionLevel,
  Segment,
  Take,
  Telling,
  Tempo,
  Version,
  VersionDiff,
  Work,
  WorkKind,
} from './creator';
import { BookTab } from './CreatorBook';
import { BracketsPanel } from './CreatorBrackets';
import { MarkButton, MomentsTab } from './CreatorMoments';
import { SoundTab } from './CreatorSound';
import { InlineText } from './creatorWidgets';
import './creator.css';

type Tab = 'book' | 'script' | 'cast' | 'music' | 'moments' | 'export';
interface Route { work: string | null; part: string | null; tab: Tab; short?: string | null }

const LAST_KEY = 'voicebox-studio-creator-last';
const DRAFT_KEY = 'voicebox-studio-creator-draft';
const VERSIONS_KEY = 'voicebox-studio-creator-versions-open';  // a preference: the panel stays where the user left it
const LANGUAGES: Array<[string, string]> = [['', 'Detect'], ['en', 'English'], ['de', 'German'], ['fr', 'French'], ['es', 'Spanish'], ['it', 'Italian'], ['pt', 'Portuguese'], ['nl', 'Dutch'], ['ja', 'Japanese'], ['zh', 'Chinese']];

function readRoute(): Route {
  const query = new URLSearchParams(window.location.hash.split('?')[1] || '');
  const tab = query.get('tab');
  return { work: query.get('work'), part: query.get('part'), tab: tab === 'cast' || tab === 'export' || tab === 'music' || tab === 'book' || tab === 'moments' ? tab : 'script',
           short: query.get('short') };
}

function writeRoute(route: Route): void {
  const query = new URLSearchParams();
  if (route.work) query.set('work', route.work);
  if (route.part) query.set('part', route.part);
  if (route.work && route.tab !== 'script') query.set('tab', route.tab);
  if (route.work && route.tab === 'moments' && route.short) query.set('short', route.short);
  const text = query.toString();
  window.location.hash = `/creator${text ? `?${text}` : ''}`;
  try {
    if (route.work) localStorage.setItem(LAST_KEY, JSON.stringify(route));
  } catch { /* storage is a convenience only */ }
}

const FOCUS_KEY = 'voicebox-studio-creator-focus';

/** Passages to select when the script opens next (from a moment's "In the script"); kept for one opening only. */
function focusLater(part: string, segments: string[]): void {
  try { sessionStorage.setItem(FOCUS_KEY, JSON.stringify({ part, segments })); } catch { /* a convenience only */ }
}

function takeFocus(part: string): string[] | null {
  try {
    const raw = sessionStorage.getItem(FOCUS_KEY);
    if (!raw) return null;
    const value = JSON.parse(raw) as { part: string; segments: string[] };
    if (value.part !== part) return null;
    sessionStorage.removeItem(FOCUS_KEY);
    return value.segments;
  } catch {
    return null;
  }
}

/** One audio element for every take button on the page. */
function usePlayer() {
  const audio = useRef<HTMLAudioElement | null>(null);
  const [playing, setPlaying] = useState<string | null>(null);
  useEffect(() => () => { audio.current?.pause(); }, []);
  const toggle = useCallback((key: string, url: string) => {
    if (!audio.current) {
      audio.current = new Audio();
      audio.current.addEventListener('ended', () => setPlaying(null));
      audio.current.addEventListener('error', () => setPlaying(null));
    }
    const element = audio.current;
    if (playing === key) {
      element.pause();
      setPlaying(null);
      return;
    }
    element.src = url;
    void element.play().then(() => setPlaying(key)).catch(() => setPlaying(null));
  }, [playing]);
  const stop = useCallback(() => { audio.current?.pause(); setPlaying(null); }, []);
  return { playing, toggle, stop };
}

export function CreatorPage({ notify }: { notify: (message: string) => void }) {
  const [route, setRouteState] = useState<Route>(readRoute);
  const [problem, setProblem] = useState<CreatorError | null>(null);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    const onHash = () => setRouteState(readRoute());
    window.addEventListener('hashchange', onHash);
    return () => window.removeEventListener('hashchange', onHash);
  }, []);
  useEffect(() => {
    creatorApi.version().then(() => setReady(true)).catch((error: CreatorError) => setProblem(error));
  }, []);
  const go = useCallback((next: Partial<Route>) => {
    const merged = { ...readRoute(), ...next };
    if (!merged.work) merged.part = null;
    if (merged.tab !== 'moments' || next.short === null) merged.short = next.short ?? (merged.tab === 'moments' ? merged.short : null);
    writeRoute(merged);
    setRouteState(merged);
  }, []);

  if (problem) {
    return (
      <div className="page-grid">
        <SectionTitle eyebrow="Creator" title="From a text or an idea to a finished production." />
        <Notice tone="warning"><strong>The Creator is not available.</strong> {problem.message}</Notice>
      </div>
    );
  }
  if (!ready) return <div className="cr-loading"><LoaderCircle className="spin" size={18} /> Opening the Creator…</div>;
  if (!route.work) return <Home notify={notify} open={(work, part, tab) => go({ work, part, tab: tab ?? 'script' })} />;
  return <WorkView key={route.work} route={route} go={go} notify={notify} />;
}

// ── assistant ────────────────────────────────────────────────────────────

function AssistantChip({ notify, onChange }: { notify: (message: string) => void; onChange?: (ready: boolean) => void }) {
  const [status, setStatus] = useState<AssistantStatus | null>(null);
  const [open, setOpen] = useState(false);
  const [api, setApi] = useState({ base_url: '', model: '', api_key: '' });
  const load = useCallback(async () => {
    try {
      const next = await creatorApi.assistant();
      setStatus(next);
      setApi((current) => ({ ...current, base_url: next.api.base_url, model: next.api.model }));
      onChange?.(next.ready);
    } catch { /* shown as "not connected" */ }
  }, [onChange]);
  useEffect(() => { void load(); }, [load]);
  useEffect(() => {
    if (!open) return undefined;
    const timer = window.setInterval(() => void load(), 2500);
    return () => window.clearInterval(timer);
  }, [open, load]);
  const label = !status ? 'Assistant…' : status.active === 'chatgpt' ? 'ChatGPT connected' : status.active === 'api' ? 'API assistant' : 'No assistant';
  const save = async (payload: Record<string, unknown>) => {
    try {
      setStatus(await creatorApi.configureAssistant(payload));
      notify('Assistant settings saved.');
    } catch (error) { notify((error as Error).message); }
  };
  return (
    <>
      <button type="button" className={`cr-assistant ${status?.ready ? 'on' : 'off'}`} onClick={() => setOpen(true)} title="Assistant settings">
        <Sparkles size={14} /> {label}
      </button>
      <Modal open={open} onOpenChange={setOpen} title="The assistant" description="It writes, interprets, casts and directs. It never receives audio or voice recordings.">
        {status && (
          <div className="cr-modal-body">
            <div className="cr-provider">
              <div>
                <strong>ChatGPT</strong>
                <p>{status.chatgpt.signed_in ? `Connected${status.chatgpt.email ? ` as ${status.chatgpt.email}` : ''}. Uses your ChatGPT plan, no API key.` : 'Sign in with your ChatGPT account. No API key needed.'}</p>
                {status.chatgpt.last_error && <p className="cr-error">{status.chatgpt.last_error}</p>}
              </div>
              {status.chatgpt.signed_in
                ? <Pill tone="success">connected</Pill>
                : <Button variant="primary" onClick={async () => {
                  const started = await studioApi.assistSignIn();
                  notify(started.opened ? 'Finish the sign-in in your browser.' : 'Open the sign-in link to connect.');
                }}>Connect ChatGPT</Button>}
            </div>
            {status.chatgpt.signed_in && (
              <Field label="Model" hint="One model for all assistant work. The account's first model is used when nothing is chosen.">
                <select value={status.models.default || ''} onChange={(event) => void save({ models: { default: event.target.value } })}>
                  <option value="">Account default ({status.chatgpt.default_model || '–'})</option>
                  {status.chatgpt.models.map((model) => <option key={model} value={model}>{model}</option>)}
                </select>
              </Field>
            )}
            <details className="cr-details">
              <summary>Use an API key instead</summary>
              <p className="studio-hint">Any OpenAI-compatible chat endpoint (OpenAI, OpenRouter, a local server). The key is stored encrypted on this computer and never shown again.</p>
              <div className="cr-form-grid">
                <Field label="API address"><input value={api.base_url} placeholder="https://api.openai.com/v1" onChange={(event) => setApi({ ...api, base_url: event.target.value })} /></Field>
                <Field label="Model"><input value={api.model} placeholder="model name" onChange={(event) => setApi({ ...api, model: event.target.value })} /></Field>
                <Field label={status.api.key_stored ? `API key (stored ${status.api.key_hint})` : 'API key'}>
                  <input type="password" value={api.api_key} autoComplete="off" placeholder={status.api.key_stored ? 'leave empty to keep' : ''} onChange={(event) => setApi({ ...api, api_key: event.target.value })} />
                </Field>
                <Field label="Use">
                  <select value={status.provider} onChange={(event) => void save({ provider: event.target.value })}>
                    <option value="auto">ChatGPT when connected, else the API</option>
                    <option value="chatgpt">ChatGPT only</option>
                    <option value="api">The API only</option>
                  </select>
                </Field>
              </div>
              <div className="cr-row-actions">
                <Button onClick={() => void save({ api: { base_url: api.base_url, model: api.model, ...(api.api_key ? { api_key: api.api_key } : {}) } }).then(() => setApi({ ...api, api_key: '' }))}>Save API settings</Button>
                {status.api.key_stored && <Button variant="ghost" onClick={() => void save({ api: { api_key: '' } })}>Remove stored key</Button>}
              </div>
            </details>
            <p className="studio-hint">{status.sends}</p>
            {status.recent.length > 0 && (
              <details className="cr-details">
                <summary>Recent assistant calls ({status.recent.length})</summary>
                <ul className="cr-calls">{status.recent.slice().reverse().map((entry, index) => (
                  <li key={`${entry.at}-${index}`}><span>{entry.at}</span><span>{entry.task}</span><span>{entry.model}</span><span>{entry.seconds}s</span></li>
                ))}</ul>
              </details>
            )}
          </div>
        )}
      </Modal>
    </>
  );
}

// ── home ─────────────────────────────────────────────────────────────────

interface Draft { input: string; mode: 'text' | 'idea' | null; target: string; kind: WorkKind | ''; language: string; minutes: number; title: string; note: string; sound: boolean }
const EMPTY_DRAFT: Draft = { input: '', mode: null, target: '', kind: '', language: '', minutes: 3, title: '', note: '', sound: false };

function loadDraft(): Draft {
  try {
    return { ...EMPTY_DRAFT, ...(JSON.parse(localStorage.getItem(DRAFT_KEY) || '{}') as Partial<Draft>) };
  } catch {
    return EMPTY_DRAFT;
  }
}

function Composer({ works, fixedWork, notify, onStarted, assistantReady, onBook }: {
  works: Overview['works'];
  fixedWork?: Work;
  notify: (message: string) => void;
  onStarted: (work: string, part: string) => void;
  assistantReady: boolean;
  onBook?: (work: string) => void;
}) {
  const [importing, setImporting] = useState(false);
  const bookFile = useRef<HTMLInputElement | null>(null);
  const importBook = async (file: File) => {
    setImporting(true);
    try {
      const result = await creatorApi.importBook(file);
      const chapters = result.book.chapters.length;
      notify(`“${result.work.title}”: ${chapters} ${result.book.form === 'collection' ? 'tale' : 'chapter'}${chapters === 1 ? '' : 's'} recognised. Nothing is recorded yet.`);
      onBook?.(result.work_id);
    } catch (error) {
      notify((error as Error).message);
    } finally {
      setImporting(false);
      if (bookFile.current) bookFile.current.value = '';
    }
  };
  const [draft, setDraftState] = useState<Draft>(() => (fixedWork ? EMPTY_DRAFT : loadDraft()));
  const [busy, setBusy] = useState(false);
  const setDraft = (patch: Partial<Draft>) => setDraftState((current) => {
    const next = { ...current, ...patch };
    if (!fixedWork) {
      try { localStorage.setItem(DRAFT_KEY, JSON.stringify(next)); } catch { /* a draft is a convenience */ }
    }
    return next;
  });
  const mode = draft.mode ?? guessIntent(draft.input);
  const target = fixedWork?.id ?? draft.target;
  const targetWork = fixedWork ?? works.find((work) => work.id === target);
  const noun = targetWork ? partNoun(targetWork.kind) : 'piece';
  const minutes = mode === 'text' ? estimateMinutes(draft.input) : draft.minutes;
  const start = async (auto: boolean) => {
    if (!draft.input.trim()) return;
    setBusy(true);
    try {
      const payload = {
        ...(mode === 'text' ? { text: draft.input } : { premise: draft.input }),
        ...(target ? { work_id: target, part_title: draft.title } : { title: draft.title }),
        kind: draft.kind, language: draft.language, minutes: draft.minutes, note: draft.note, auto, sound: draft.sound && assistantReady,
      };
      const started = target ? await creatorApi.addPart(target, payload) : await creatorApi.create(payload);
      setDraftState({ ...EMPTY_DRAFT, sound: draft.sound });  // the text is used up; how you like to work is not
      try { localStorage.setItem(DRAFT_KEY, JSON.stringify({ sound: draft.sound })); } catch { /* a preference only */ }
      onStarted(started.work_id, started.part_id);
    } catch (error) {
      notify((error as Error).message);
    } finally {
      setBusy(false);
    }
  };
  const needsAssistant = mode === 'idea' && !assistantReady;
  return (
    <section className="studio-card cr-composer">
      {!fixedWork && <h2>What do you want to make?</h2>}
      <div className="cr-entry-grid" role="radiogroup" aria-label="How do you want to start?">
        {([
          ['text', BookOpen, 'I have a text', 'A poem, a story, a chapter or a script. Your wording stays exactly as it is.'],
          ['idea', Lightbulb, 'I have an idea', 'A premise is enough. The assistant writes it; you read, change and direct.'],
        ] as const).map(([id, Icon, title, what]) => (
          <button key={id} type="button" role="radio" aria-checked={mode === id} className={`cr-entry ${mode === id ? 'active' : ''}`} onClick={() => setDraft({ mode: id })}>
            <Icon size={18} /><strong>{title}</strong><span>{what}</span>
          </button>
        ))}
        {!fixedWork && onBook && (
          <button type="button" className="cr-entry book" disabled={importing} onClick={() => bookFile.current?.click()}>
            {importing ? <LoaderCircle className="spin" size={18} /> : <Library size={18} />}<strong>I have a book</strong>
            <span>An EPUB (or HTML, Markdown, text). Chapters and front matter are recognised; you see how it was understood before anything is recorded.</span>
          </button>
        )}
        <input ref={bookFile} type="file" hidden accept=".epub,.html,.htm,.xhtml,.md,.markdown,.txt,application/epub+zip"
          onChange={(event) => { const file = event.target.files?.[0]; if (file) void importBook(file); }} />
      </div>
      <textarea
        className="cr-input"
        value={draft.input}
        rows={mode === 'text' ? 9 : 4}
        placeholder={mode === 'text'
          ? 'Paste your text here. Prose with dialogue and scripts (NAME: line) are both understood.'
          : targetWork ? `What happens in the next ${noun}? The cast and what happened so far are known.` : 'Describe it in a sentence or two: who, where, what is funny or at stake.'}
        onChange={(event) => setDraft({ input: event.target.value, ...(draft.mode && !event.target.value ? { mode: null } : {}) })}
      />
      <div className="cr-compose-options">
        {!fixedWork && (
          <Field label="Add to">
            <select value={draft.target} onChange={(event) => setDraft({ target: event.target.value })}>
              <option value="">A new work</option>
              {works.map((work) => <option key={work.id} value={work.id}>{work.title}</option>)}
            </select>
          </Field>
        )}
        <Field label={target ? `Title of this ${noun}` : 'Title'}>
          <input value={draft.title} placeholder="optional" onChange={(event) => setDraft({ title: event.target.value })} />
        </Field>
        {!target && (
          <Field label="Kind">
            <select value={draft.kind} onChange={(event) => setDraft({ kind: event.target.value as WorkKind | '' })}>
              <option value="">Decide for me</option>
              <option value="story">Story or poem</option>
              <option value="book">Book (chapters)</option>
              <option value="podcast">Podcast</option>
              <option value="drama">Audio play</option>
            </select>
          </Field>
        )}
        {!target && (
          <Field label="Language">
            <select value={draft.language} onChange={(event) => setDraft({ language: event.target.value })}>
              {LANGUAGES.map(([code, label]) => <option key={code} value={code}>{label}</option>)}
            </select>
          </Field>
        )}
        {mode === 'idea' && (
          <Field label="Length">
            <select value={draft.minutes} onChange={(event) => setDraft({ minutes: Number(event.target.value) })}>
              {[1, 2, 3, 5, 8, 12].map((value) => <option key={value} value={value}>about {value} min</option>)}
            </select>
          </Field>
        )}
        <Field label="Note to the director" className="cr-wide">
          <input value={draft.note} placeholder="optional: tone, casting wishes, what matters to you" onChange={(event) => setDraft({ note: event.target.value })} />
        </Field>
      </div>
      <label className="cr-check-row cr-compose-sound" title="The director decides from the text how much sound it should have - often little, sometimes none. Recordings come from open libraries. You can change or switch it off at any time; no voice is recorded again for that.">
        <input type="checkbox" checked={draft.sound && assistantReady} disabled={!assistantReady} onChange={(event) => setDraft({ sound: event.target.checked })} />
        <AudioLines size={13} /> Let the director add places and sounds where the text asks for them
      </label>
      {needsAssistant && <Notice tone="warning">Writing from an idea needs the assistant. Connect ChatGPT (top right), or paste a finished text.</Notice>}
      {mode === 'text' && !assistantReady && draft.input.trim() && <Notice>Without the assistant a script is voiced as written (speakers from its names, no direction). Connect ChatGPT for interpretation, casting and direction.</Notice>}
      <div className="cr-compose-actions">
        <span className="studio-hint">
          {draft.input.trim() ? (mode === 'text' ? `About ${Math.max(0.1, minutes).toFixed(1)} min of audio. ` : '') : ''}
          {targetWork ? `Cast and context of “${targetWork.title}” are used.` : 'Cast, direction and voices are proposed for you.'}
        </span>
        <Button disabled={busy || !draft.input.trim() || needsAssistant} onClick={() => void start(false)} title="Stops before rendering so you can check cast and direction">
          <Users size={15} /> Propose first
        </Button>
        <Button variant="primary" disabled={busy || !draft.input.trim() || needsAssistant} onClick={() => void start(true)}>
          {busy ? <LoaderCircle className="spin" size={15} /> : <WandSparkles size={15} />} Produce it
        </Button>
      </div>
    </section>
  );
}

function Home({ notify, open }: { notify: (message: string) => void; open: (work: string, part: string | null, tab?: Tab) => void }) {
  const [overview, setOverview] = useState<Overview | null>(null);
  const [assistantReady, setAssistantReady] = useState(true);
  const load = useCallback(() => creatorApi.overview().then(setOverview).catch((error: Error) => notify(error.message)), [notify]);
  useEffect(() => { void load(); }, [load]);
  const last = useMemo(() => {
    try { return JSON.parse(localStorage.getItem(LAST_KEY) || 'null') as Route | null; } catch { return null; }
  }, []);
  return (
    <div className="page-grid cr-home">
      <SectionTitle
        eyebrow="Creator"
        title="From a text or an idea to a finished production."
        description="Paste a story or describe an episode. The assistant reads it, proposes a cast and a direction, and produces the audio. Every line stays open for your notes afterwards."
        action={<AssistantChip notify={notify} onChange={setAssistantReady} />}
      />
      <div className="cr-home-grid">
        <Composer works={overview?.works ?? []} notify={notify} onStarted={open} assistantReady={assistantReady} onBook={(work) => open(work, null, 'book')} />
        <section className="cr-works">
          <div className="cr-works-head"><h2>Your works</h2>{overview && <span>{overview.works.length}</span>}</div>
          {overview && overview.works.length === 0 && <p className="cr-empty">Nothing here yet. Your first production becomes a work you can come back to: add chapters or episodes, keep the cast, change any line.</p>}
          {overview?.works.map((work) => {
            const duration = work.parts.reduce((sum, part) => sum + (part.duration || 0), 0);
            return (
              <button key={work.id} type="button" className={`cr-work-card ${last?.work === work.id ? 'recent' : ''}`} onClick={() => (last?.work === work.id ? open(work.id, last.part, last.tab) : open(work.id, null, work.kind === 'book' && work.parts.length > 1 ? 'book' : 'script'))}>
                <div className="cr-work-top"><strong>{work.title}</strong><Pill>{KIND_LABELS[work.kind] ?? 'Text'}</Pill></div>
                <span className="cr-work-meta">
                  {work.parts.length} {partNoun(work.kind)}{work.parts.length === 1 ? '' : 's'}
                  {duration > 0 && ` · ${formatClock(duration)}`} · {work.characters.length} voice{work.characters.length === 1 ? '' : 's'}
                </span>
                <span className="cr-work-cast">{work.characters.slice(0, 6).map((character) => character.name).join(' · ')}</span>
                <ChevronRight size={16} className="cr-work-go" />
              </button>
            );
          })}
        </section>
      </div>
    </div>
  );
}

// ── work ─────────────────────────────────────────────────────────────────

function WorkView({ route, go, notify }: { route: Route; go: (next: Partial<Route>) => void; notify: (message: string) => void }) {
  const workId = route.work as string;
  const [work, setWork] = useState<Work | null>(null);
  const [part, setPart] = useState<Part | null>(null);
  const [jobs, setJobs] = useState<Record<string, CreatorJob>>({});
  const [plan, setPlan] = useState<RevisionPlan | null>(null);
  const [adding, setAdding] = useState(false);
  const [missing, setMissing] = useState(false);
  const [assistantReady, setAssistantReady] = useState(true);
  const [history, setHistory] = useState<HistoryBrief | null>(null);
  const [versionsOpen, setVersionsOpen] = useState(() => {
    try { return localStorage.getItem(VERSIONS_KEY) === '1'; } catch { return false; }
  });
  useEffect(() => {
    try { localStorage.setItem(VERSIONS_KEY, versionsOpen ? '1' : '0'); } catch { /* a preference only */ }
  }, [versionsOpen]);
  const [historyStamp, setHistoryStamp] = useState(0);  // bumped after every history change: the panel reloads
  const [manage, setManage] = useState<'duplicate' | 'delete' | null>(null);
  const [menu, setMenu] = useState(false);
  const seen = useRef<Set<string>>(new Set());
  const partId = route.part ?? work?.parts[work.parts.length - 1]?.id ?? null;
  const loadHistory = useCallback(() => {
    creatorApi.history(workId).then((view) => setHistory({ undo: view.undo, redo: view.redo })).catch(() => setHistory(null));
    setHistoryStamp((stamp) => stamp + 1);
  }, [workId]);
  useEffect(() => { loadHistory(); }, [loadHistory]);

  const loadWork = useCallback(async () => {
    try {
      const loaded = await creatorApi.work(workId);
      setWork(loaded.work);
      setJobs((current) => {
        const next = { ...current };
        for (const job of loaded.jobs) next[job.id] = job;
        return next;
      });
    } catch (error) {
      if ((error as CreatorError).status === 404) setMissing(true);
      else notify((error as Error).message);
    }
  }, [workId, notify]);
  const loadPart = useCallback(async () => {
    if (!partId) { setPart(null); return; }
    try {
      setPart((await creatorApi.part(workId, partId)).part);
    } catch (error) {
      if ((error as CreatorError).status !== 404) notify((error as Error).message);
    }
  }, [workId, partId, notify]);
  useEffect(() => { void loadWork(); }, [loadWork]);
  useEffect(() => { setPart(null); void loadPart(); }, [loadPart]);
  // A change to the cast or the world changes what every passage needs: the part's derived states
  // (outdated, no voice) are recomputed by the companion, so fetch them again.
  const workStamp = work?.updated_at;
  useEffect(() => { if (workStamp) void loadPart(); }, [workStamp, route.tab, loadPart]);

  const running = useMemo(() => Object.values(jobs).filter((job) => job.status === 'running'), [jobs]);
  const runningKey = running.map((job) => job.id).join(',');
  useEffect(() => {
    if (!runningKey) return undefined;
    let ticks = 0;
    const timer = window.setInterval(async () => {
      ticks += 1;
      const ids = runningKey.split(',');
      const updates = await Promise.all(ids.map((id) => creatorApi.job(id).then((result) => result.job).catch(() => null)));
      setJobs((current) => {
        const next = { ...current };
        for (const job of updates) if (job) next[job.id] = job;
        return next;
      });
      if (ticks % 2 === 0) { void loadPart(); void loadWork(); }
    }, 1200);
    return () => window.clearInterval(timer);
  }, [runningKey, loadPart, loadWork]);
  useEffect(() => {
    for (const job of Object.values(jobs)) {
      if (job.status === 'running' || seen.current.has(job.id)) continue;
      seen.current.add(job.id);
      void loadWork();
      void loadPart();
      loadHistory();
      if (job.status === 'failed') notify(job.error || 'That did not work.');
      else if (job.kind === 'revise' && job.result.plan && !job.result.applied) setPlan(job.result.plan);
      else if (job.status === 'done') notify(job.message || `${job.title} finished.`);
    }
  }, [jobs, loadWork, loadPart, loadHistory, notify]);

  const track = useCallback((job: CreatorJob | undefined) => {
    if (job) setJobs((current) => ({ ...current, [job.id]: job }));
  }, []);
  const act = useCallback(async <T,>(operation: () => Promise<T>): Promise<T | null> => {
    try {
      const result = await operation();
      const record = result as { job?: CreatorJob; work?: Work; part?: Part; history?: HistoryBrief };
      if (record?.job) track(record.job);
      if (record?.work) setWork(record.work);
      if (record?.part) setPart(record.part);
      if (record?.history) { setHistory(record.history); setHistoryStamp((stamp) => stamp + 1); }
      return result;
    } catch (error) {
      notify((error as Error).message);
      return null;
    }
  }, [notify, track]);

  // undo and redo: one logical edit at a time (a burst of slider moves is one); takes are never lost
  const editingJobs = Object.values(jobs).some((job) => job.status === 'running' && !JOBS_READING_A_CUT.has(job.kind));
  const step = useCallback(async (direction: 'undo' | 'redo') => {
    const result = await act(() => (direction === 'undo' ? creatorApi.undo(workId) : creatorApi.redo(workId)));
    if (!result) return;
    void loadPart();
    notify(`${direction === 'undo' ? 'Undone' : 'Redone'}: ${result.step.label}.${result.report.outdated ? ` ${result.report.outdated} passage${result.report.outdated === 1 ? ' needs' : 's need'} a new take.` : ''}`);
  }, [act, workId, loadPart, notify]);
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (!(event.ctrlKey || event.metaKey) || event.altKey) return;
      const target = event.target as HTMLElement | null;
      if (target && (target.closest('input, textarea, select, [contenteditable="true"]'))) return;  // the field's own undo
      if (route.tab === 'moments' && route.short) return;  // a short has its own undo
      const key = event.key.toLowerCase();
      if (key !== 'z' && key !== 'y') return;
      const redo = key === 'y' || event.shiftKey;
      if (editingJobs || !(redo ? history?.redo : history?.undo)) return;
      event.preventDefault();
      void step(redo ? 'redo' : 'undo');
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [editingJobs, history, step, route.tab, route.short]);
  const restored = useCallback(() => { void loadWork(); void loadPart(); loadHistory(); }, [loadWork, loadPart, loadHistory]);

  if (missing) {
    return (
      <div className="page-grid">
        <Notice tone="warning">This work no longer exists.</Notice>
        <div><Button onClick={() => go({ work: null })}><ArrowLeft size={15} /> All works</Button></div>
      </div>
    );
  }
  if (!work) return <div className="cr-loading"><LoaderCircle className="spin" size={18} /> Opening…</div>;
  const colours = speakerColours(work.characters);
  const noun = work.book?.form === 'collection' ? 'tale' : partNoun(work.kind);
  // a video only reads a finished cut: it never holds the part (a change made meanwhile becomes a new cut)
  const editing = running.filter((job) => !JOBS_READING_A_CUT.has(job.kind));
  const partJobs = editing.filter((job) => !job.part_id || job.part_id === partId);
  const later = laterInTheBook(work);
  const uncast = work.characters.filter((character) => !character.voice?.profile_id && !later.has(character.id)
    && !(work.book?.form === 'collection' && character.story && character.story !== partId)).length;
  const proposed = work.characters.filter((character) => character.voice?.status === 'proposed').length;

  return (
    <div className="cr-work">
      <header className="cr-work-header">
        <button type="button" className="cr-back" onClick={() => go({ work: null })} title="All works"><ArrowLeft size={16} /></button>
        <div className="cr-work-title">
          <span className="eyebrow">{KIND_LABELS[work.kind] ?? 'Work'} · {work.language.toUpperCase()}</span>
          <InlineText value={work.title} className="cr-title-input" onSave={(title) => void act(() => creatorApi.updateWork(workId, { title }))} />
        </div>
        <div className="segmented cr-tabs" role="tablist">
          {([...(work.book ? [['book', work.book.form === 'collection' ? 'Collection' : 'Book', Library] as const] : []),
            ['script', 'Script', PenLine], ['cast', 'Cast & world', Users], ['music', 'Sound', AudioLines], ['moments', 'Moments', Bookmark], ['export', 'Export', Download]] as const).map(([id, label, Icon]) => (
            <button key={id} type="button" role="tab" aria-selected={route.tab === id} className={route.tab === id ? 'active' : ''} onClick={() => go({ tab: id })}>
              <Icon size={14} /> {label}
              {id === 'cast' && (uncast + proposed > 0) && <em>{uncast + proposed}</em>}
            </button>
          ))}
        </div>
        <div className="cr-history-buttons">
          <button type="button" className="cr-icon-button" disabled={!history?.undo || editingJobs} title={`${stepTitle(history?.undo ?? null, 'Undo')} (Ctrl+Z)`}
            aria-label="Undo" onClick={() => void step('undo')}><Undo2 size={15} /></button>
          <button type="button" className="cr-icon-button" disabled={!history?.redo || editingJobs} title={`${stepTitle(history?.redo ?? null, 'Redo')} (Ctrl+Shift+Z)`}
            aria-label="Redo" onClick={() => void step('redo')}><Redo2 size={15} /></button>
          <button type="button" className={`cr-versions-button ${versionsOpen ? 'active' : ''}`} onClick={() => setVersionsOpen((open) => !open)}
            title="Saved versions, safety points and what changed"><History size={14} /> Versions</button>
          <div className="cr-menu-anchor">
            <button type="button" className="cr-icon-button" aria-label="More" title="Duplicate or delete" onClick={() => setMenu((open) => !open)}><MoreHorizontal size={16} /></button>
            {menu && (
              <div className="cr-menu" role="menu" onMouseLeave={() => setMenu(false)}>
                <button type="button" role="menuitem" onClick={() => { setMenu(false); setManage('duplicate'); }}><CopyPlus size={14} /> Duplicate…</button>
                <button type="button" role="menuitem" className="danger" onClick={() => { setMenu(false); setManage('delete'); }}><Trash2 size={14} /> Delete this work…</button>
              </div>
            )}
          </div>
        </div>
        <AssistantChip notify={notify} onChange={setAssistantReady} />
      </header>

      <div className={`cr-work-body ${versionsOpen ? "with-versions" : ""}`}>
        <aside className="cr-parts">
          <span className="eyebrow">{noun}s</span>
          {work.parts.map((entry, index) => (
            <div key={entry.id}>
              {entry.group && entry.group !== work.parts[index - 1]?.group && <span className="cr-part-group">{entry.group}</span>}
              <button type="button" className={`cr-part ${entry.id === partId && route.tab !== 'book' ? 'active' : ''}`}
                onClick={() => go({ part: entry.id, ...(route.tab === 'book' ? { tab: 'script' as Tab } : {}) })}>
                <i className={`cr-dot ${entry.approved ? 'approved' : entry.status}`} />
                <span><strong>{entry.title || `${noun} ${index + 1}`}</strong>
                  <small>{entry.approved ? 'approved' : entry.status === 'previewed' ? 'preview ready' : entry.duration && entry.status === 'produced' ? formatClock(entry.duration)
                    : entry.status === 'draft' ? (work.book ? 'not prepared' : 'draft') : 'not produced'}</small></span>
              </button>
            </div>
          ))}
          {!work.book && <button type="button" className="cr-part add" onClick={() => setAdding(true)}><Plus size={15} /> Add {noun === 'episode' ? 'an' : 'a'} {noun}</button>}
        </aside>

        <div className="cr-main">
          {(route.tab === 'book' ? editing : partJobs).map((job) => <JobBanner key={job.id} job={job} onStop={() => void creatorApi.cancelJob(job.id).then((result) => track(result.job))} />)}
          {route.tab === 'book' && work.book && (
            <BookTab work={work} act={act} notify={notify} busy={editing.length > 0} assistantReady={assistantReady} jobs={Object.values(jobs)}
              open={(target, tab) => go({ part: target, tab: tab ?? 'script' })} />
          )}
          {route.tab === 'script' && (part
            ? <ScriptTab work={work} part={part} colours={colours} act={act} notify={notify} busy={partJobs.length > 0} plan={plan} setPlan={setPlan} go={go} assistantReady={assistantReady} />
            : <p className="cr-empty">{work.parts.length ? 'Opening…' : `This work has no ${noun}s yet.`}</p>)}
          {route.tab === 'cast' && <CastTab work={work} colours={colours} act={act} notify={notify} busy={editing.length > 0} assistantReady={assistantReady} partId={partId} />}
          {route.tab === 'music' && (part
            ? <SoundTab work={work} part={part} act={act} notify={notify} busy={partJobs.length > 0} assistantReady={assistantReady}
              music={<MusicTab work={work} part={part} act={act} notify={notify} busy={partJobs.length > 0} assistantReady={assistantReady} go={go} />} />
            : <p className="cr-empty">Add a {noun} first.</p>)}
          {route.tab === 'moments' && (
            <MomentsTab work={work} partId={partId} act={act} notify={notify} assistantReady={assistantReady} jobs={Object.values(jobs)}
              shortId={route.short ?? null} openShort={(short) => go({ tab: 'moments', short })}
              goToScript={(target, segments) => { focusLater(target, segments); go({ part: target, tab: 'script' }); }} />
          )}
          {route.tab === 'export' && (part ? <ExportTab work={work} part={part} act={act} notify={notify} jobs={Object.values(jobs)} /> : <p className="cr-empty">Nothing to export yet.</p>)}
        </div>
        {versionsOpen && (
          <VersionsPanel work={work} partId={partId} busy={editingJobs} stamp={historyStamp} act={act} notify={notify} onRestored={restored}
            onUndo={() => void step('undo')} canUndo={!!history?.undo && !editingJobs} undoTitle={stepTitle(history?.undo ?? null, 'Undo')}
            onClose={() => setVersionsOpen(false)} />
        )}
      </div>

      <DuplicateDialog open={manage === 'duplicate'} work={work} partId={partId} onClose={() => setManage(null)} notify={notify}
        onDone={(newWork) => { setManage(null); go({ work: newWork, part: null, tab: 'script' }); }} />
      <DeleteDialog open={manage === 'delete'} work={work} part={null} onClose={() => setManage(null)} notify={notify}
        onDone={() => { setManage(null); go({ work: null, part: null }); }} />

      <Modal open={adding} onOpenChange={setAdding} title={`Add ${noun === 'episode' ? 'an' : 'a'} ${noun} to “${work.title}”`} description="The cast, their voices and what happened so far are kept and used.">
        <Composer works={[]} fixedWork={work} notify={notify} assistantReady={assistantReady} onStarted={(_, newPart) => { setAdding(false); void loadWork(); go({ part: newPart, tab: 'script' }); }} />
      </Modal>
    </div>
  );
}

function JobBanner({ job, onStop }: { job: CreatorJob; onStop: () => void }) {
  const share = job.total > 0 ? Math.min(100, Math.round((job.done / job.total) * 100)) : null;
  return (
    <div className="cr-job">
      <LoaderCircle className="spin" size={16} />
      <div className="cr-job-text">
        <strong>{job.title}</strong>
        <span>{job.message}{job.total > 0 ? ` · ${job.done} / ${job.total}` : ''}</span>
        <div className={`cr-job-bar ${share == null ? 'indeterminate' : ''}`}><i style={share == null ? undefined : { width: `${share}%` }} /></div>
      </div>
      <Button variant="ghost" onClick={onStop}><Square size={13} /> Stop</Button>
    </div>
  );
}

// ── script ───────────────────────────────────────────────────────────────

type Act = <T>(operation: () => Promise<T>) => Promise<T | null>;

function ScriptTab({ work, part, colours, act, notify, busy, plan, setPlan, go, assistantReady }: {
  work: Work; part: Part; colours: Record<string, string>; act: Act; notify: (message: string) => void; busy: boolean;
  plan: RevisionPlan | null; setPlan: (plan: RevisionPlan | null) => void; go: (next: Partial<Route>) => void; assistantReady: boolean;
}) {
  const [selected, setSelected] = useState<string[]>([]);
  const [anchor, setAnchor] = useState<string | null>(null);
  const [filter, setFilter] = useState<'all' | 'check' | 'silent'>('all');
  const [cue, setCue] = useState<CueSheet | null>(null);
  const [nowPlaying, setNowPlaying] = useState<string | null>(null);
  const [editingText, setEditingText] = useState(false);
  const [listening, setListening] = useState(false);
  const [marks, setMarks] = useState<MomentMark[]>([]);
  const [bracketsOpen, setBracketsOpen] = useState(false);
  const lastMark = useRef<{ id: string; at: number; part: string; end: number; count: number } | null>(null);
  const player = usePlayer();
  const master = useRef<HTMLAudioElement | null>(null);
  const names = useMemo(() => Object.fromEntries(work.characters.map((character) => [character.id, character.name])), [work.characters]);
  const lastCut = part.cuts[part.cuts.length - 1];

  useEffect(() => { setSelected([]); setAnchor(null); setFilter('all'); setEditingText(false); setListening(false); setBracketsOpen(false); }, [part.id]);
  // moments kept in this chapter (ADR-0019): which passages belong to one, for the marks in the text
  useEffect(() => {
    setMarks([]);
    creatorApi.momentMarks(work.id, part.id).then((result) => setMarks(result.marks)).catch(() => setMarks([]));
  }, [work.id, part.id]);
  const markOf = useMemo(() => {
    const out = new Map<string, { mark: MomentMark; first: boolean }>();
    for (const mark of marks) mark.segments.forEach((id, index) => { if (!out.has(id)) out.set(id, { mark, first: index === 0 }); });
    return out;
  }, [marks]);
  useEffect(() => {
    setCue(null);
    if (lastCut) creatorApi.cut(work.id, part.id, lastCut.id).then((result) => setCue(result.cut)).catch(() => setCue(null));
  }, [work.id, part.id, lastCut?.id]);
  useEffect(() => {
    setSelected((current) => current.filter((id) => part.segments.some((segment) => segment.id === id)));
  }, [part.segments]);

  const needsCheck = (segment: Segment) =>
    (segment.role === 'speech' && segment.state.state !== 'silent' && (segment.speaker == null || ((segment.confidence ?? 1) < 0.7 && !(segment.locked || []).includes('speaker'))))
    || (segment.state.state === 'ok' && (segment.state.level === 'warn' || segment.state.level === 'fail'))
    || !!segment.previous_pick || segment.state.state === 'unvoiced' || segment.state.state === 'stale';
  // what is not heard, and why: muted by hand or skipped by the work's rule (ADR-0018) - stage directions are not text to hear
  const notHeard = (segment: Segment) => segment.state.why === 'muted' || segment.state.why === 'tag-rule' || (segment.role === 'tag' && !!segment.speak && work.settings.speaker_tags === 'skip');
  const visible = filter === 'check' ? part.segments.filter(needsCheck) : filter === 'silent' ? part.segments.filter(notHeard) : part.segments;
  const silentCount = part.segments.filter((segment) => segment.state.why === 'muted' || segment.state.why === 'tag-rule').length;
  const progress = partProgress(part.counts);
  const order = part.segments.map((segment) => segment.id);

  // ── listening while editing: the text follows the mix until you take over ──
  // Follow is on by default. It lets go by itself the moment you scroll or select something while the mix plays,
  // so the text never pulls you back; "Back to playback" (or the line shown in the player) brings it back. A click
  // selects and never moves the audio; a double-click, the context menu, the inspector or "P" plays the mix from a
  // passage (ADR-0018 review notes).
  const [follow, setFollow] = useState(true);
  const [playing, setPlaying] = useState(false);
  const [menu, setMenu] = useState<{ id: string; x: number; y: number } | null>(null);
  const lines = useRef<HTMLDivElement | null>(null);
  const steering = useRef(0);  // until when a scroll is ours (programmatic), not the user's
  const cueOf = useMemo(() => new Map((cue?.cues ?? []).map((item) => [item.segment, item])), [cue]);
  const previewIds = useMemo(() => (lastCut?.preview ? new Set(cue?.cues.map((item) => item.segment) ?? []) : null), [lastCut?.preview, cue]);
  const reveal = useCallback((id: string, force = false) => {
    const row = lines.current?.querySelector<HTMLElement>(`[data-segment="${CSS.escape(id)}"]`);
    if (!row) return;
    const box = row.getBoundingClientRect();
    const roomy = box.top > window.innerHeight * 0.18 && box.bottom < window.innerHeight * 0.78;
    if (roomy && !force) return;  // already well in view: no jitter
    steering.current = Date.now() + 900;
    // glide to a near line; jump to a far one (a long smooth scroll is dizzying, and Chromium can drop it altogether)
    const far = Math.abs(box.top - window.innerHeight / 2) > window.innerHeight * 1.5;
    row.scrollIntoView({ block: 'center', behavior: far ? 'auto' : 'smooth' });
  }, []);
  useEffect(() => {
    if (playing && follow && nowPlaying && filter === 'all') reveal(nowPlaying);
  }, [nowPlaying, follow, playing, filter, reveal]);
  useEffect(() => {
    // the user takes over: a wheel, a touch, a key that scrolls, or dragging a scrollbar while the mix plays
    let pointerDown = false;
    const letGo = () => { if (Date.now() > steering.current) setFollow(false); };
    const onKey = (event: KeyboardEvent) => {
      const target = event.target;
      if (target instanceof Element && target.closest('input, textarea, select, [contenteditable="true"]')) return;
      if (['PageUp', 'PageDown', 'Home', 'End', 'ArrowUp', 'ArrowDown'].includes(event.key)) letGo();
    };
    const onScroll = () => { if (pointerDown) letGo(); };
    const down = () => { pointerDown = true; };
    const up = () => { pointerDown = false; };
    window.addEventListener('wheel', letGo, { passive: true });
    window.addEventListener('touchmove', letGo, { passive: true });
    window.addEventListener('keydown', onKey);
    window.addEventListener('scroll', onScroll, true);
    window.addEventListener('pointerdown', down, true);
    window.addEventListener('pointerup', up, true);
    return () => {
      window.removeEventListener('wheel', letGo);
      window.removeEventListener('touchmove', letGo);
      window.removeEventListener('keydown', onKey);
      window.removeEventListener('scroll', onScroll, true);
      window.removeEventListener('pointerdown', down, true);
      window.removeEventListener('pointerup', up, true);
    };
  }, []);
  useEffect(() => {
    if (!menu) return undefined;
    const close = () => setMenu(null);
    const onKey = (event: KeyboardEvent) => { if (event.key === 'Escape') setMenu(null); };
    window.addEventListener('pointerdown', close);
    window.addEventListener('scroll', close, true);
    window.addEventListener('keydown', onKey);
    return () => { window.removeEventListener('pointerdown', close); window.removeEventListener('scroll', close, true); window.removeEventListener('keydown', onKey); };
  }, [menu]);
  const backToPlayback = () => {
    setFollow(true);
    if (nowPlaying) reveal(nowPlaying, true);
  };

  const select = (id: string, event: { shiftKey: boolean; ctrlKey: boolean; metaKey: boolean; detail?: number }) => {
    if ((event.detail ?? 1) > 1) return;  // the second click of a double-click plays; it does not undo the selection
    if (playing) setFollow(false);  // you are working on a line now: the text stays where you are
    if (event.shiftKey && anchor) {
      const [a, b] = [order.indexOf(anchor), order.indexOf(id)].sort((x, y) => x - y);
      setSelected(order.slice(a, b + 1));
    } else if (event.ctrlKey || event.metaKey) {
      setSelected((current) => (current.includes(id) ? current.filter((item) => item !== id) : [...current, id]));
      setAnchor(id);
    } else {
      setSelected((current) => (current.length === 1 && current[0] === id ? [] : [id]));
      setAnchor(id);
    }
  };
  const playFrom = (segmentId: string) => {
    const entry = cueOf.get(segmentId);
    if (!entry || !master.current) {
      notify(lastCut ? 'This passage is not in the newest mix yet. Update the mix to hear it in context.' : 'There is no mix yet.');
      return;
    }
    player.stop();
    master.current.currentTime = Math.max(0, entry.start - 0.15);
    void master.current.play();
    setFollow(true);
    setNowPlaying(segmentId);
  };
  const onTime = () => {
    const element = master.current;
    const time = element?.currentTime ?? 0;
    setPlaying(!!element && !element.paused);
    const entry = cue?.cues.find((item) => time >= item.start - 0.05 && time < item.end + 0.15);
    // between two lines the last one stays "now": the marker does not flicker in every pause
    if (entry) setNowPlaying(entry.segment);
    else if (!element || element.ended) setNowPlaying(null);
  };
  /** Keep a moment: while the mix plays, what was just heard (pressed again on the next lines, the same moment
   * grows); otherwise the selected passages. Listening goes on. */
  const markMoment = async (segments?: string[]) => {
    const element = master.current;
    const live = !segments && !!element && !element.paused && !!cue;
    let ids = segments ?? [];
    if (live && cue) ids = markRange(cue.cues.map((item) => ({ segment: item.segment, start: item.start })), element.currentTime);
    else if (!segments) ids = selected;
    if (!ids.length) { notify(lastCut ? 'Play the mix or select passages, then press M to keep a moment.' : 'There is no mix yet.'); return; }
    // M again a little later on the lines that follow grows the same moment; a jump elsewhere starts a new one
    const recent = lastMark.current;
    const startsAt = cue?.cues.find((item) => item.segment === ids[0])?.start ?? 0;
    const extend = live && recent && recent.part === part.id && Date.now() - recent.at < 90_000 && startsAt - recent.end < 15 ? recent.id : undefined;
    try {
      const result = await creatorApi.addMoment(work.id, { part: part.id, segments: ids, extend,
        heard_in: live && lastCut && element ? { cut: lastCut.id, at: Math.round(element.currentTime * 10) / 10 } : undefined });
      setMarks(result.marks);
      const count = result.moment.passages.filter((p) => p.heard).length;
      const lines = `${count} passage${count === 1 ? '' : 's'}, ${formatClock(result.moment.seconds)}`;
      lastMark.current = live ? { id: result.moment.id, at: Date.now(), part: part.id, end: result.moment.at?.end ?? startsAt, count } : null;
      notify(extend && recent?.count === count ? `This is in “${result.moment.title}” already (${lines}).`
        : extend ? `“${result.moment.title}” grows: ${lines}.`
          : `Moment kept: “${result.moment.title}” (${lines})${live ? ' - press M again on the next lines to take them in' : ''}. It is in the Moments tab.`);
    } catch (error) {
      notify((error as Error).message);
    }
  };
  useEffect(() => {
    // "M" keeps a moment without stopping the mix
    const onKey = (event: KeyboardEvent) => {
      const target = event.target;
      if ((target instanceof Element && target.closest('input, textarea, select, [contenteditable="true"]')) || event.ctrlKey || event.metaKey || event.altKey) return;
      if (event.key.toLowerCase() === 'm' && !event.repeat) {
        event.preventDefault();
        void markMoment();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  });
  // "In the script" from a moment: select its passages and show them
  useEffect(() => {
    const wanted = takeFocus(part.id);
    if (!wanted?.length) return;
    const present = wanted.filter((id) => part.segments.some((segment) => segment.id === id));
    if (!present.length) return;
    setSelected(present);
    setAnchor(present[0]);
    window.setTimeout(() => reveal(present[0], true), 80);
  }, [part.id, part.segments, reveal]);
  useEffect(() => {
    // "P" plays the mix from the selected passage (for everybody who does not double-click or right-click)
    const onKey = (event: KeyboardEvent) => {
      const target = event.target;
      if ((target instanceof Element && target.closest('input, textarea, select, [contenteditable="true"]')) || event.ctrlKey || event.metaKey || event.altKey) return;
      if (event.key.toLowerCase() === 'p' && selected.length === 1) {
        event.preventDefault();
        playFrom(selected[0]);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  });
  const toHear = useMemo(() => ({ check: listenQueue(part, 'check').length, unheard: listenQueue(part, 'unheard').length }), [part]);
  const followUp = part.counts.follow_up ?? 0;
  const openListening = () => { player.stop(); master.current?.pause(); setListening(true); };
  const single = selected.length === 1 ? part.segments.find((segment) => segment.id === selected[0]) : undefined;
  const sceneOf = (id: string) => part.scenes.find((scene) => scene.id === id);
  const empty = part.segments.length === 0;
  const musicStarts = useMemo(() => Object.fromEntries((part.score?.sections ?? []).map((section) => [section.from, section])), [part.score]);
  const themeNames = useMemo(() => Object.fromEntries((part.score?.themes ?? []).map((theme) => [theme.id, theme.name])), [part.score]);
  const soundNames = useMemo(() => Object.fromEntries((work.sounds ?? []).map((entry) => [entry.id, entry.name])), [work.sounds]);
  const soundMarks = useMemo(() => {
    const marks: Record<string, Array<{ key: string; place: boolean; plays: boolean; label: string; why: string }>> = {};
    for (const item of part.soundscape?.ambiences ?? []) {
      if (!item.sound && !item.why) continue;
      (marks[item.from] ??= []).push({ key: item.id, place: true, plays: !!item.plays, label: item.sound ? soundNames[item.sound] ?? 'Place' : 'dry', why: item.why });
    }
    for (const item of part.soundscape?.events ?? []) {
      (marks[item.at] ??= []).push({ key: item.id, place: false, plays: !!item.plays, label: `${soundNames[item.sound] ?? 'Sound'} · ${WHERE_LABELS[item.where]}`, why: item.why });
    }
    return marks;
  }, [part.soundscape, soundNames]);

  return (
    <div className="cr-script-layout">
      <div className="cr-script">
        <div className="cr-part-head">
          <div>
            <InlineText value={part.title} className="cr-part-title" onSave={(title) => void act(() => creatorApi.updatePart(work.id, part.id, { title }))} />
            <span className="cr-part-meta">
              {progress.label}
              {part.text_locked && <span title="Imported text: the wording is protected. Reading forms and directions can change."><Lock size={11} /> wording protected</span>}
            </span>
          </div>
          <div className="cr-part-actions">
            {part.counts.unvoiced > 0 && <Button onClick={() => go({ tab: 'cast' })}><Users size={15} /> Cast voices</Button>}
            {!empty && (progress.toRender > 0
              ? <Button variant="primary" disabled={busy} onClick={() => void act(() => creatorApi.produce(work.id, part.id))}><WandSparkles size={15} /> {part.counts.ok ? `Render ${progress.toRender} change${progress.toRender === 1 ? '' : 's'}` : 'Produce'}</Button>
              : part.complete && !part.cut_current
                ? <Button variant="primary" disabled={busy} onClick={() => void act(() => creatorApi.recut(work.id, part.id))}><Scissors size={15} /> Update the mix</Button>
                : part.complete && <span className="cr-uptodate"><Check size={14} /> Up to date</span>)}
          </div>
        </div>

        {lastCut && (
          <div className={`cr-master ${part.cut_current && part.complete ? '' : 'outdated'}`}>
            <audio ref={master} controls preload="metadata" src={cutFileUrl(work.id, part.id, lastCut.id, 'master.wav')}
              onTimeUpdate={onTime} onPause={onTime} onPlay={onTime} onSeeked={onTime} onEnded={() => { setNowPlaying(null); setPlaying(false); }} />
            <div className="cr-master-info">
              <span>
                {formatClock(lastCut.duration)} · {lastCut.preview ? <strong>Preview</strong> : <>mix {lastCut.id.replace('c', '#')}</>}
                {lastCut.preview ? <em> · {lastCut.preview.why || 'a stretch of the chapter'}</em>
                  : !(part.cut_current && part.complete) && <em> · does not include your latest changes yet</em>}
              </span>
              {nowPlaying && (() => {
                const segment = part.segments.find((item) => item.id === nowPlaying);
                if (!segment) return null;
                const who = segment.role === 'speech' || segment.role === 'thought' ? names[segment.speaker ?? ''] ?? 'Who?' : 'Narrator';
                return (
                  <button type="button" className={`cr-now ${follow || !playing ? '' : 'away'}`} onClick={backToPlayback}
                    title={follow ? 'The text follows the mix. Scroll or select a line to look elsewhere; it lets go by itself.' : 'Show the passage that is playing and follow the mix again'}>
                    {follow || !playing ? <AudioLines size={12} /> : <ArrowDown size={12} />}
                    <span><b>{who}</b> {segment.text.slice(0, 70)}{segment.text.length > 70 ? '…' : ''}</span>
                    {!follow && playing && <em>Back to playback</em>}
                  </button>
                );
              })()}
            </div>
            {previewIds && previewIds.size > 0 && (
              <Button variant="ghost" title="Show where the preview starts in the text" onClick={() => { const first = part.segments.find((item) => previewIds.has(item.id)); if (first) { setFollow(false); reveal(first.id, true); } }}>
                <ArrowDown size={14} /> To the preview
              </Button>
            )}
            <MarkButton disabled={!cue} onMark={() => void markMoment()} />
            <Button variant="ghost" onClick={() => go({ tab: 'export' })}><Download size={14} /> Export</Button>
          </div>
        )}

        {empty && (
          <div className="cr-draft">
            {part.writer_notes && <Notice>{part.writer_notes}</Notice>}
            {part.text ? <pre>{part.text}</pre> : <p className="cr-empty">{busy ? 'The script is being written…' : 'There is no text yet.'}</p>}
            {part.text && !busy && <Button variant="primary" onClick={() => void act(() => creatorApi.interpret(work.id, part.id))}><Sparkles size={15} /> Interpret this text</Button>}
          </div>
        )}

        {!empty && (
          <div className="cr-toolbar">
            <div className="segmented">
              <button type="button" className={filter === 'all' ? 'active' : ''} onClick={() => setFilter('all')}>Everything</button>
              <button type="button" className={filter === 'check' ? 'active' : ''} onClick={() => setFilter('check')}>
                To check {part.segments.filter(needsCheck).length > 0 && <em>{part.segments.filter(needsCheck).length}</em>}
              </button>
              <button type="button" className={filter === 'silent' ? 'active' : ''} onClick={() => setFilter('silent')}
                title="Passages that are in the text but not in the audio: muted by hand, or attributions the work's rule skips - and the exceptions you made.">
                Not heard {silentCount > 0 && <em>{silentCount}</em>}
              </button>
            </div>
            {part.counts.uncertain > 0 && <span className="cr-flag warn"><AlertTriangle size={13} /> {part.counts.uncertain} speaker{part.counts.uncertain === 1 ? '' : 's'} unsure</span>}
            {((part.counts.brackets ?? 0) > 0 || bracketsOpen || part.segments.some((segment) => segment.brackets)) && (
              <Button className={bracketsOpen ? 'active' : ''} onClick={() => setBracketsOpen((open) => !open)}
                title="Round brackets cannot be heard: how each one is read aloud (an explained word, an aside, a direction left out).">
                ( ) Brackets{(part.counts.brackets ?? 0) > 0 ? ` · ${part.counts.brackets} read as written` : ''}
              </Button>
            )}
            {toHear.unheard > 0 && (
              <Button onClick={openListening} title="Listen to takes one after the other and say what you hear: good, again, or the wrong feeling.">
                <Ear size={14} /> Listen{toHear.check > 0 ? ` · ${toHear.check} to check` : ''}
              </Button>
            )}
            {followUp > 0 && (
              <Button variant="primary" disabled={busy} onClick={() => void act(() => creatorApi.heard(work.id, part.id, { apply: true }))}
                title="Record the passages you marked 'again' once more and apply your notes.">
                <RefreshCw size={14} /> Follow up {followUp} you heard
              </Button>
            )}
            <span className="cr-toolbar-hint">Click selects (Shift/Ctrl: several) · double-click or right-click plays the mix from there · P with a passage selected</span>
          </div>
        )}

        {bracketsOpen && !empty && <BracketsPanel work={work} part={part} act={act} busy={busy} onClose={() => setBracketsOpen(false)} />}

        {part.needs_interpretation && !empty && (
          <Notice tone="warning">The text was edited. <button type="button" className="cr-link" onClick={() => void act(() => creatorApi.interpret(work.id, part.id))}>Interpret it again</button> to bring speakers and direction up to date. Passages that did not change keep their takes.</Notice>
        )}

        {!empty && <div className="cr-lines" ref={lines}>
          {visible.map((segment, index) => {
            const previous = visible[index - 1];
            const scene = (!previous || previous.scene !== segment.scene) ? sceneOf(segment.scene) : undefined;
            return (
              <div key={segment.id}>
                {scene && filter === 'all' && (part.scenes.length > 1 || scene.direction) && (
                  <div className="cr-scene">
                    <Clapperboard size={14} />
                    <InlineText value={scene.title} placeholder="Scene" className="cr-scene-title" onSave={(title) => void act(() => creatorApi.updatePart(work.id, part.id, { scenes: [{ id: scene.id, title }] }))} />
                    {scene.mood && <Pill>{scene.mood}</Pill>}
                    <select className="cr-tempo" value={scene.tempo ?? ''} title="How quickly people answer each other in this scene"
                      onChange={(event) => void act(() => creatorApi.updatePart(work.id, part.id, { scenes: [{ id: scene.id, tempo: event.target.value || null }] }))}>
                      <option value="">tempo: auto</option>
                      {(Object.keys(TEMPO_LABELS) as Tempo[]).map((tempo) => <option key={tempo} value={tempo}>{TEMPO_LABELS[tempo]}</option>)}
                    </select>
                    <InlineText value={scene.direction} placeholder="Staging note for this scene" className="cr-scene-direction" onSave={(direction) => void act(() => creatorApi.updatePart(work.id, part.id, { scenes: [{ id: scene.id, direction }] }))} />
                  </div>
                )}
                {musicStarts[segment.id] && filter === 'all' && (
                  <button type="button" className={`cr-music-mark ${musicStarts[segment.id].music ? 'on' : 'off'}`} onClick={() => go({ tab: 'music' })}
                    title={musicStarts[segment.id].function || 'Open the music'}>
                    {musicStarts[segment.id].music ? <Music size={12} /> : <VolumeX size={12} />}
                    <strong>{musicStarts[segment.id].title || (musicStarts[segment.id].music ? 'Music' : 'Without music')}</strong>
                    <span>{musicStarts[segment.id].music ? `♪ ${themeNames[musicStarts[segment.id].theme ?? ''] ?? ''}` : 'no music'}{musicStarts[segment.id].function ? ` · ${musicStarts[segment.id].function}` : ''}</span>
                  </button>
                )}
                {soundMarks[segment.id] && filter === 'all' && (
                  <button type="button" className="cr-sound-mark" onClick={() => go({ tab: 'music' })} title="Open the sound of this part">
                    {soundMarks[segment.id].map((mark) => (
                      <span key={mark.key} className={mark.plays ? 'on' : 'off'} title={mark.why || undefined}>{mark.place ? <MapPin size={11} /> : <Zap size={11} />} {mark.label}</span>
                    ))}
                  </button>
                )}
                <SegmentRow
                  segment={segment}
                  work={work}
                  colour={segment.speaker ? colours[segment.speaker] : undefined}
                  name={segment.speaker ? names[segment.speaker] : undefined}
                  selected={selected.includes(segment.id)}
                  inPreview={!!previewIds?.has(segment.id)}
                  moment={markOf.get(segment.id)}
                  onMoment={() => go({ tab: 'moments' })}
                  onPlayMix={() => playFrom(segment.id)}
                  onMenu={(x, y) => { setMenu({ id: segment.id, x, y }); if (!selected.includes(segment.id)) select(segment.id, { shiftKey: false, ctrlKey: false, metaKey: false }); }}
                  playing={player.playing === segment.id}
                  inMix={nowPlaying === segment.id}
                  gap={!!previous && previous.paragraph !== segment.paragraph}
                  onSelect={(event) => select(segment.id, event)}
                  onPlay={() => { const take = pickedTake(segment); if (take) { master.current?.pause(); player.toggle(segment.id, takeUrl(work.id, take.id)); } }}
                  onSpeak={busy ? undefined : (speak) => void act(() => creatorApi.updateSegments(work.id, part.id, [segment.id], { speak, ...(speak ? { silent: false } : {}) }))}
                />
              </div>
            );
          })}
          {filter === 'check' && visible.length === 0 && <p className="cr-empty">Nothing needs your attention.</p>}
          {filter === 'silent' && (
            <p className="cr-silent-note">
              {visible.length === 0 ? 'Every passage of the text is heard.' : <>
                {(part.counts.tag_rule ?? 0) > 0 && <>{part.counts.tag_rule} attribution{part.counts.tag_rule === 1 ? ' is' : 's are'} skipped by this work's rule (<button type="button" className="cr-link" onClick={() => go({ tab: 'cast' })}>Cast &amp; world → Speaker names</button>). </>}
                {(part.counts.muted ?? 0) > 0 && <>{part.counts.muted} passage{part.counts.muted === 1 ? ' is' : 's are'} muted. </>}
                {(part.counts.exceptions ?? 0) > 0 && <>{part.counts.exceptions} attribution{part.counts.exceptions === 1 ? ' is' : 's are'} heard as an exception. </>}
                Select a passage to change it, or tell the director ("read this attribution anyway").
              </>}
            </p>
          )}
        </div>}

        {menu && (() => {
          const segment = part.segments.find((item) => item.id === menu.id);
          if (!segment) return null;
          const take = pickedTake(segment);
          const inMix = cueOf.has(segment.id);
          return (
            <div className="cr-context-menu" role="menu" style={{ left: Math.min(menu.x, window.innerWidth - 260), top: Math.min(menu.y, window.innerHeight - 140) }}
              onPointerDown={(event) => event.stopPropagation()}>
              <button type="button" role="menuitem" disabled={!inMix} onClick={() => { setMenu(null); playFrom(segment.id); }}
                title={inMix ? 'The chapter mix from this passage: music, sound and timing as they are' : 'Not in the newest mix yet'}>
                <Play size={13} /> Play the mix from here <kbd>P</kbd>
              </button>
              <button type="button" role="menuitem" disabled={!take} onClick={() => { setMenu(null); if (take) { master.current?.pause(); player.toggle(segment.id, takeUrl(work.id, take.id)); } }}>
                <Mic2 size={13} /> Play this take alone
              </button>
              <button type="button" role="menuitem" disabled={!inMix} onClick={() => { setMenu(null); void markMoment(selected.includes(segment.id) ? selected : [segment.id]); }}
                title="Keep these passages as a moment for a short">
                <Bookmark size={13} /> Keep as a moment{selected.length > 1 && selected.includes(segment.id) ? ` (${selected.length} passages)` : ''} <kbd>M</kbd>
              </button>
              <button type="button" role="menuitem" disabled={!inMix}
                onClick={() => {
                  setMenu(null);
                  const ids = selected.includes(segment.id) ? selected : [segment.id];
                  void act(() => creatorApi.createShort(work.id, { clips: [{ part: part.id, segments: ids }] })).then((made) => { if (made) go({ tab: 'moments', short: made.short.id }); });
                }}
                title="A short of its own from these passages: shape it, add music, export it">
                <Scissors size={13} /> Make a short from {selected.length > 1 && selected.includes(segment.id) ? 'these passages' : 'this passage'}
              </button>
              {!inMix && <small>{lastCut ? 'This passage is not in the newest mix yet.' : 'There is no mix yet.'}</small>}
            </div>
          );
        })()}

        {!empty && (
          <DirectorBar
            plan={plan && <PlanCard plan={plan} part={part} names={names} busy={busy}
              onDiscard={() => setPlan(null)}
              onApply={(chosen) => { setPlan(null); void act(() => creatorApi.applyRevision(work.id, part.id, chosen)); }} />}
            count={selected.length}
            disabled={busy}
            assistantReady={assistantReady}
            onClear={() => setSelected([])}
            onRetake={() => void act(() => creatorApi.produce(work.id, part.id, { segments: selected, force: true }))}
            onNote={(note, scope, direct) => void act(() => creatorApi.revise(work.id, part.id, { note, segments: selected, scope, apply: direct }))}
          />
        )}
      </div>

      <Modal open={listening} onOpenChange={setListening} title="Listen" description="Say what you hear. Your verdicts are kept on the takes; nothing is recorded again until you ask for it.">
        {listening && <ListenQueue work={work} part={part} colours={colours} names={names} act={act} busy={busy} assistantReady={assistantReady} onClose={() => setListening(false)} />}
      </Modal>

      <aside className="cr-inspector">
        {single
          ? <SegmentInspector segment={single} work={work} part={part} colours={colours} act={act} notify={notify} busy={busy}
            player={player} canPlayFrom={!!cue?.cues.some((item) => item.segment === single.id)} onPlayFrom={() => playFrom(single.id)} />
          : selected.length > 1
            ? <BulkInspector ids={selected} work={work} part={part} act={act} />
            : <PartOverview work={work} part={part} act={act} busy={busy} editingText={editingText} setEditingText={setEditingText} go={go} notify={notify} />}
      </aside>
    </div>
  );
}

function SegmentRow({ segment, work, colour, name, selected, playing, inMix, gap, onSelect, onPlay, onSpeak, inPreview, onPlayMix, onMenu, moment, onMoment }: {
  segment: Segment; work: Work; colour?: string; name?: string; selected: boolean; playing: boolean; inMix: boolean; gap: boolean;
  onSelect: (event: { shiftKey: boolean; ctrlKey: boolean; metaKey: boolean; detail?: number }) => void; onPlay: () => void; onSpeak?: (speak: boolean | null) => void;
  inPreview?: boolean; onPlayMix?: () => void; onMenu?: (x: number, y: number) => void; moment?: { mark: MomentMark; first: boolean }; onMoment?: () => void;
}) {
  const state = segment.state.state;
  const direction = segment.direction || {};
  const take = pickedTake(segment);
  const unsure = segment.role === 'speech' && state !== 'silent' && (segment.speaker == null || ((segment.confidence ?? 1) < 0.7 && !(segment.locked || []).includes('speaker')));
  const skippedTag = segment.state.why === 'tag-rule';
  const exception = segment.role === 'tag' && !!segment.speak && work.settings.speaker_tags === 'skip' && !segment.silent;
  const reasons = take?.screen?.reasons ?? [];
  const classes = ['cr-seg', segment.role, state, selected ? 'selected' : '', inMix ? 'in-mix' : '', gap ? 'gap' : '', skippedTag || segment.silent ? 'muted' : '', inPreview ? 'in-preview' : '',
    moment ? 'in-moment' : ''].filter(Boolean).join(' ');
  return (
    <div className={classes} style={{ ['--speaker' as string]: colour ?? '#5b6370' }} onClick={(event) => onSelect(event)} role="button" tabIndex={0} data-segment={segment.id}
      onDoubleClick={(event) => { event.preventDefault(); window.getSelection()?.removeAllRanges(); onPlayMix?.(); }}
      onContextMenu={(event) => { if (!onMenu) return; event.preventDefault(); onMenu(event.clientX, event.clientY); }}
      onKeyDown={(event) => { if (event.key === 'Enter') onSelect(event); if (event.key === ' ') { event.preventDefault(); onPlay(); } }}>
      <button type="button" className="cr-seg-play" disabled={!take} title={take ? 'Play this take' : stateLabel(segment)}
        onClick={(event) => { event.stopPropagation(); onPlay(); }}>
        {state === 'pending' ? <LoaderCircle className="spin" size={14} /> : playing ? <Pause size={14} /> : take ? <Play size={14} /> : state === 'silent' ? <VolumeX size={13} /> : <i className="cr-seg-dot" />}
      </button>
      <div className="cr-seg-who">
        {segment.role === 'speech' ? <strong>{name ?? 'Who?'}</strong>
          : segment.role === 'thought' ? <strong title={segment.thought_voice === 'narrator' || (!segment.thought_voice && work.settings.thoughts === 'narrator') ? 'A thought, voiced by the narrator' : 'A thought, voiced by the character as an inner voice'}>{name ?? 'Who?'}<small className="cr-thinks">thinks</small></strong>
            : segment.role === 'stage' ? <em>stage</em> : segment.role === 'heading' ? <em>title</em> : <em>{name ?? 'narrator'}</em>}
      </div>
      <div className="cr-seg-body">
        {moment?.first && (
          <button type="button" className="cr-moment-mark" title="A moment you kept - open the Moments tab"
            onClick={(event) => { event.stopPropagation(); onMoment?.(); }}>
            <Bookmark size={11} /> {moment.mark.title}
          </button>
        )}
        <p className="cr-seg-text">{segment.text}</p>
        {segment.role !== 'stage' && state !== 'silent' && (direction.event || direction.instruct || (direction.emotion && direction.emotion !== 'neutral')) && (
          <span className={`cr-dir ${emotionFamily(direction.emotion)}`}>
            {direction.event && segment.state.event && <i className="cr-event" title="Performed by the experimental expressive method: a donor performs the line, this voice takes the performance over.">{EVENT_LABELS[direction.event]}</i>}
            <b>{direction.emotion || 'directed'}</b>
            <i className="cr-intensity" aria-label={`intensity ${direction.intensity ?? 1} of 5`}>{[1, 2, 3, 4, 5].map((step) => <u key={step} className={step <= (direction.intensity ?? 1) ? 'on' : ''} />)}</i>
            {direction.instruct && <span>{direction.instruct}</span>}
            {direction.instruct && !segment.state.directed && state !== 'unvoiced' && <small title="Light colour on narration is rendered in the narrator's own voice. Raise the intensity to 3 or edit the direction to force it.">not applied</small>}
          </span>
        )}
        {segment.spoken && <span className="cr-say">read as: {segment.spoken}</span>}
        {(segment.entry || segment.broken_off || segment.tempo) && state !== 'silent' && (
          <span className="cr-timing">
            {segment.tempo && <i title={`From this line on: ${TEMPO_HINTS[segment.tempo]} (until the next change or the end of the scene)`}>⇢ {TEMPO_LABELS[segment.tempo]} from here</i>}
            {segment.entry && <i title={ENTRY_LABELS[segment.entry].label}>↳ {ENTRY_LABELS[segment.entry].chip}</i>}
            {segment.broken_off && (pickedTake(segment)?.runon
              ? <i title="Someone cuts in: this line is performed in full flow and gives way under the voice that cuts in">runs on</i>
              : <i title="Someone cuts in: this line is performed as broken off">breaks off</i>)}
          </span>
        )}
      </div>
      <div className="cr-seg-flags">
        {skippedTag && (
          <span className="cr-flag skipped" title="An attribution: this work skips them (Cast &amp; world → Speaker names). Not in the audio.">
            skipped{onSpeak && <button type="button" onClick={(event) => { event.stopPropagation(); onSpeak(true); }} title="Read this attribution anyway">speak</button>}
          </span>
        )}
        {exception && (
          <span className="cr-flag okay" title="Heard although the work skips attributions: an exception">
            exception{onSpeak && <button type="button" onClick={(event) => { event.stopPropagation(); onSpeak(null); }} title="Follow the work's rule again">undo</button>}
          </span>
        )}
        {segment.silent && state === 'silent' && <span className="cr-flag skipped" title="Muted: not in the audio">muted</span>}
        {unsure && <span className="cr-flag warn" title={segment.alt_speaker ? `Could also be ${segment.alt_speaker}` : 'The speaker is uncertain'}><AlertTriangle size={12} /> speaker?</span>}
        {state === 'unvoiced' && segment.speaker && <span className="cr-flag warn">no voice</span>}
        {state === 'stale' && <span className="cr-flag stale"><RefreshCw size={12} /> {stateLabel(segment).toLowerCase()}</span>}
        {segment.previous_pick && state === 'ok' && <span className="cr-flag compare">new take</span>}
        {state === 'ok' && reasons.filter((reason) => reason.level !== 'ear').slice(0, 1).map((reason) => (
          <span key={reason.code} className={`cr-flag ${reason.level === 'fail' ? 'fail' : 'warn'}`} title={reasons.map((item) => item.message).join(' ')}><AlertTriangle size={12} /> {reason.message}</span>
        ))}
        {state === 'ok' && reasons.length > 0 && reasons.every((reason) => reason.level === 'ear') && <span className="cr-flag ear" title={reasons[0].message}><Ear size={12} /></span>}
      </div>
    </div>
  );
}

// ── listening queue ──────────────────────────────────────────────────────

const CONTEXT_TAIL_S = 3.5;  // how much of the passage before is played to arrive in the scene

function startRound(part: Part, wanted?: ListenMode): { mode: ListenMode; ids: string[] } {
  const mode: ListenMode = wanted ?? (listenQueue(part, 'check').length ? 'check' : 'unheard');
  return { mode, ids: listenQueue(part, mode).map((item) => item.segment.id) };
}

/** Takes one after the other, each after the end of the passage before it, with a verdict per take. */
function ListenQueue({ work, part, colours, names, act, busy, assistantReady, onClose }: {
  work: Work; part: Part; colours: Record<string, string>; names: Record<string, string>; act: Act; busy: boolean; assistantReady: boolean; onClose: () => void;
}) {
  // The list is fixed when a round starts: a verdict must not reshuffle what comes next.
  const [round, setRound] = useState(() => startRound(part));
  const [index, setIndex] = useState(0);
  const [given, setGiven] = useState<Record<string, HeardVerdict>>({});
  const [noting, setNoting] = useState(false);
  const [note, setNote] = useState('');
  const [phase, setPhase] = useState<'idle' | 'context' | 'take'>('idle');
  const audio = useRef<HTMLAudioElement | null>(null);

  const items = useMemo(() => {
    const all = new Map(listenItems(part).map((item) => [item.segment.id, item]));
    return round.ids.map((id) => all.get(id)).filter((item): item is ListenItem => !!item);
  }, [part, round]);
  const current: ListenItem | undefined = items[index];
  const currentRef = useRef(current);
  currentRef.current = current;
  const counts = useMemo(() => ({ check: listenQueue(part, 'check').length, unheard: listenQueue(part, 'unheard').length }), [part]);

  const play = useCallback((item: ListenItem, withContext: boolean) => {
    const element = audio.current ?? (audio.current = new Audio());
    const playTake = () => {
      element.onloadedmetadata = null;
      element.onended = () => setPhase('idle');
      element.src = takeUrl(work.id, item.take.id);
      setPhase('take');
      void element.play().catch(() => setPhase('idle'));
    };
    element.pause();
    if (withContext && item.context) {
      element.onloadedmetadata = () => { element.currentTime = Math.max(0, (element.duration || 0) - CONTEXT_TAIL_S); };
      element.onended = playTake;
      element.src = takeUrl(work.id, item.context.take.id);
      setPhase('context');
      void element.play().catch(playTake);
    } else {
      playTake();
    }
  }, [work.id]);
  const stop = useCallback(() => { audio.current?.pause(); setPhase('idle'); }, []);
  useEffect(() => () => { audio.current?.pause(); }, []);
  const currentKey = current ? `${current.segment.id}:${current.take.id}` : '';
  useEffect(() => {
    setNoting(false);
    setNote('');
    if (currentRef.current) play(currentRef.current, true);
    else stop();
  }, [currentKey, play, stop]);

  const give = (verdict: HeardVerdict, text = '') => {
    const item = currentRef.current;
    if (!item) return;
    setGiven((before) => ({ ...before, [item.segment.id]: verdict }));
    void act(() => creatorApi.heard(work.id, part.id, { verdicts: [{ segment: item.segment.id, take: item.take.id, verdict, note: text.trim() || undefined }] }));
    setIndex((value) => value + 1);
  };
  const restart = (mode: ListenMode) => { setRound(startRound(part, mode)); setIndex(0); setGiven({}); };

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      if (!currentRef.current || event.ctrlKey || event.metaKey || event.altKey) return;
      if (target && (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA')) return;
      const key = event.key.toLowerCase();
      if (key === 'g') give('good');
      else if (key === 'a') give('again');
      else if (key === 'w') { event.preventDefault(); setNoting(true); }
      else if (key === ' ') { event.preventDefault(); play(currentRef.current, false); }
      else if (key === 'arrowright') setIndex((value) => value + 1);
      else if (key === 'arrowleft') setIndex((value) => Math.max(0, value - 1));
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  });

  const followUp = part.counts.follow_up ?? 0;
  const tally = (verdict: HeardVerdict) => Object.values(given).filter((value) => value === verdict).length;
  const head = (
    <div className="cr-listen-head">
      <div className="segmented">
        <button type="button" className={round.mode === 'check' ? 'active' : ''} disabled={counts.check === 0 && round.mode !== 'check'} onClick={() => restart('check')}>To check {counts.check > 0 && <em>{counts.check}</em>}</button>
        <button type="button" className={round.mode === 'unheard' ? 'active' : ''} disabled={counts.unheard === 0 && round.mode !== 'unheard'} onClick={() => restart('unheard')}>Not heard yet {counts.unheard > 0 && <em>{counts.unheard}</em>}</button>
      </div>
      {current && <span>{index + 1} of {items.length} · {formatClock(listenSeconds(items.slice(index)))} left</span>}
    </div>
  );

  if (!current) {
    const heardNow = Object.keys(given).length;
    return (
      <div className="cr-listen">
        {head}
        <div className="cr-listen-done">
          {heardNow > 0
            ? <p><strong>{heardNow} heard.</strong> {tally('good')} good · {tally('again')} to record again · {tally('wrong')} with the wrong feeling.</p>
            : <p>{items.length === 0 ? (round.mode === 'check' ? 'Nothing is waiting for your ears.' : 'Everything here has been heard.') : 'That was the last one.'}</p>}
          {followUp > 0 && !assistantReady && part.segments.some((segment) => segment.state.heard === 'wrong') && (
            <Notice tone="warning">The assistant is not connected: passages with a note are recorded again as they are. Your notes stay on the takes.</Notice>
          )}
          <div className="cr-row-actions">
            {followUp > 0 && (
              <Button variant="primary" disabled={busy} onClick={() => { void act(() => creatorApi.heard(work.id, part.id, { apply: true })); onClose(); }}>
                <RefreshCw size={14} /> Record {followUp} again{part.segments.some((segment) => segment.state.heard === 'wrong') ? ' and apply your notes' : ''}
              </Button>
            )}
            {round.mode === 'check' && counts.unheard > 0 && <Button onClick={() => restart('unheard')}><Ear size={14} /> Listen to the other {counts.unheard}</Button>}
            {index > 0 && items.length > 0 && <Button variant="ghost" onClick={() => setIndex(items.length - 1)}><ArrowLeft size={14} /> Back</Button>}
            <Button variant="ghost" onClick={onClose}>Close</Button>
          </div>
        </div>
      </div>
    );
  }

  const segment = current.segment;
  const direction = segment.direction || {};
  const before = current.context;
  const speaker = (target: Segment) => (target.speaker ? names[target.speaker] : undefined) ?? 'Narrator';
  return (
    <div className="cr-listen">
      {head}
      {before && (
        <p className={`cr-listen-context ${phase === 'context' ? 'playing' : ''}`}>
          <em>{speaker(before.segment)}</em> {before.segment.text.length > 110 ? `…${before.segment.text.slice(-110)}` : before.segment.text}
        </p>
      )}
      <div className={`cr-listen-line ${phase === 'take' ? 'playing' : ''}`} style={{ ['--speaker' as string]: (segment.speaker && colours[segment.speaker]) || '#8d95a3' }}>
        <strong>{speaker(segment)}</strong>
        <p>{segment.text}</p>
        {(direction.event || direction.emotion || direction.instruct) && (
          <span className={`cr-dir ${emotionFamily(direction.emotion)}`}>
            {direction.event && segment.state.event && <i className="cr-event">{EVENT_LABELS[direction.event]}</i>}
            {direction.emotion && <b>{direction.emotion}</b>}
            {direction.instruct && <span>{direction.instruct}</span>}
          </span>
        )}
      </div>
      <div className="cr-listen-why">
        {current.why.map((reason) => <span key={reason} className="cr-flag ear"><Ear size={11} /> {reason}</span>)}
        <span className="cr-flag">{takeMethod(current.take)}</span>
        {given[segment.id] && <span className={`cr-flag heard ${given[segment.id]}`}>You: {HEARD_LABELS[given[segment.id]]}</span>}
      </div>
      <div className="cr-row-actions">
        <Button onClick={() => (phase === 'idle' ? play(current, false) : stop())}>{phase === 'idle' ? <Play size={14} /> : <Pause size={14} />} {phase === 'idle' ? 'Play again' : 'Stop'} <kbd>Space</kbd></Button>
        {before && <Button variant="ghost" onClick={() => play(current, true)}>With the line before</Button>}
      </div>
      {noting ? (
        <form className="cr-listen-note" onSubmit={(event) => { event.preventDefault(); give('wrong', note); }}>
          <input autoFocus value={note} maxLength={400} onChange={(event) => setNote(event.target.value)}
            onKeyDown={(event) => { if (event.key === 'Escape') { event.stopPropagation(); setNoting(false); } }}
            placeholder={assistantReady ? 'What should be different? "not angry, disappointed" · "slower, tired"' : 'A note for yourself (the assistant is not connected)'} />
          <Button variant="primary" type="submit"><Send size={14} /> Save and next</Button>
          <Button variant="ghost" type="button" onClick={() => setNoting(false)}>Cancel</Button>
        </form>
      ) : (
        <div className="cr-listen-verdicts">
          <Button variant="primary" onClick={() => give('good')}><Check size={15} /> Good <kbd>G</kbd></Button>
          <Button onClick={() => give('again')}><RefreshCw size={15} /> Again <kbd>A</kbd></Button>
          <Button onClick={() => setNoting(true)}><PenLine size={15} /> Wrong feeling <kbd>W</kbd></Button>
          <Button variant="ghost" onClick={() => setIndex((value) => value + 1)}>Skip <ChevronRight size={14} /></Button>
        </div>
      )}
    </div>
  );
}

function DirectorBar({ count, disabled, assistantReady, onClear, onRetake, onNote, plan }: {
  count: number; disabled: boolean; assistantReady: boolean; onClear: () => void; onRetake: () => void; plan?: ReactNode;
  onNote: (note: string, scope: 'selection' | 'scene' | 'part', direct: boolean) => void;
}) {
  const [note, setNote] = useState('');
  const [scope, setScope] = useState<'selection' | 'scene'>('selection');
  const [direct, setDirect] = useState(false);
  const effective = count === 0 ? 'part' : scope;
  const submit = () => {
    if (!note.trim()) return;
    onNote(note.trim(), effective, direct);
    setNote('');
  };
  return (
    <div className="cr-director">
      {plan}
      <div className="cr-director-scope">
        {count > 0
          ? <><Pill tone="active">{count} passage{count === 1 ? '' : 's'} selected</Pill>
            <button type="button" className={`cr-chip ${scope === 'scene' ? 'active' : ''}`} onClick={() => setScope(scope === 'scene' ? 'selection' : 'scene')} title="Let the note apply to the whole scene around the selection">whole scene</button>
            <button type="button" className="cr-chip" onClick={onRetake} disabled={disabled} title="Record the selected passages again without changing anything"><RefreshCw size={12} /> Retake</button>
            <button type="button" className="cr-chip" onClick={onClear}><X size={12} /> Clear</button></>
          : <span className="studio-hint">Nothing selected: a note applies to the whole part. Select passages to direct them precisely.</span>}
        <label className="cr-direct" title="Apply the assistant's changes and record them without showing the plan first"><input type="checkbox" checked={direct} onChange={(event) => setDirect(event.target.checked)} /> apply without review</label>
      </div>
      <div className="cr-director-input">
        <Mic2 size={16} />
        <input
          value={note}
          disabled={disabled || !assistantReady}
          placeholder={assistantReady
            ? (count ? 'Tell the director: “not angry, disappointed” · “whisper this” · “she laughs before she answers” · “this is the Hatter”' : 'A note for the whole part: “the scene should feel more threatening”')
            : 'Connect the assistant to direct in your own words. Manual edits work without it.'}
          onChange={(event) => setNote(event.target.value)}
          onKeyDown={(event) => { if (event.key === 'Enter') submit(); }}
        />
        <Button variant="primary" disabled={disabled || !note.trim() || !assistantReady} onClick={submit}><Send size={14} /> Direct</Button>
      </div>
    </div>
  );
}

function PlanCard({ plan, part, names, busy, onApply, onDiscard }: {
  plan: RevisionPlan; part: Part; names: Record<string, string>; busy: boolean; onApply: (plan: RevisionPlan) => void; onDiscard: () => void;
}) {
  const [off, setOff] = useState<string[]>([]);
  const text = (id: string) => part.segments.find((segment) => segment.id === id)?.text ?? '';
  const chosen: PlanChange[] = plan.changes.filter((change) => !off.includes(change.id));
  return (
    <div className="cr-plan">
      <div className="cr-plan-head">
        <Sparkles size={16} />
        <div>
          <strong>{plan.question && !plan.changes.length ? 'The director has a question' : 'The director proposes'}</strong>
          <p>{plan.question && !plan.changes.length ? plan.question : plan.understanding}</p>
          {plan.note && <small>Your note: “{plan.note}”</small>}
        </div>
      </div>
      {plan.changes.length > 0 && (
        <ul>
          {plan.changes.map((change) => (
            <li key={change.id} className={off.includes(change.id) ? 'off' : ''}>
              <label>
                <input type="checkbox" checked={!off.includes(change.id)} onChange={() => setOff((current) => (current.includes(change.id) ? current.filter((id) => id !== change.id) : [...current, change.id]))} />
                <span className="cr-plan-text">{text(change.id)}</span>
              </label>
              <span className="cr-plan-change">{describeChange(change, names)}</span>
            </li>
          ))}
        </ul>
      )}
      {plan.scene && <p className="cr-plan-extra">Scene: {[plan.scene.mood, plan.scene.direction].filter(Boolean).join(' · ')}</p>}
      {plan.telling && <p className="cr-plan-extra">The whole {partNoun('other')} is told {TELLING_LABELS[plan.telling].label.toLowerCase()} from now on.</p>}
      {plan.new_characters?.map((character) => (
        <p key={character.name} className="cr-plan-extra new">New in the cast: <strong>{character.name}</strong>{character.description ? ` - ${character.description}` : ''}</p>
      ))}
      {plan.characters?.map((character) => (
        <p key={character.id} className="cr-plan-extra">
          {names[character.id] ?? character.id} from now on:{' '}
          {[character.delivery || character.description,
            character.accent !== undefined ? (character.accent ? `speaks with ${character.accent} (kept in every directed take)` : 'no particular accent') : '',
            character.voice?.use ? `the voice “${character.voice.use}”` : '',
            character.voice?.design ? `new voice candidates to hear: ${character.voice.design}` : ''].filter(Boolean).join(' · ')}
        </p>
      ))}
      {plan.rule && <p className="cr-plan-extra rule">A standing rule for the whole book: “{plan.rule}”</p>}
      <div className="cr-row-actions">
        <Button variant="ghost" onClick={onDiscard}>Discard</Button>
        {(plan.changes.length > 0 || (plan.characters?.length ?? 0) > 0 || plan.rule) && (
          <Button variant="primary" disabled={busy || (plan.changes.length > 0 && chosen.length === 0)} onClick={() => onApply({ ...plan, changes: chosen })}>
            <Check size={14} /> {chosen.length ? `Apply and record ${chosen.length} passage${chosen.length === 1 ? '' : 's'}` : 'Apply'}
          </Button>
        )}
      </div>
      {plan.changes.length > 0 && <p className="studio-hint">Only these passages are recorded again. Their current takes are kept, so you can compare and go back.</p>}
    </div>
  );
}

function PartOverview({ work, part, act, busy, editingText, setEditingText, go, notify }: {
  work: Work; part: Part; act: Act; busy: boolean; editingText: boolean; setEditingText: (value: boolean) => void; go: (next: Partial<Route>) => void;
  notify: (message: string) => void;
}) {
  const [note, setNote] = useState('');
  const [text, setText] = useState(part.text);
  const [removing, setRemoving] = useState(false);
  useEffect(() => setText(part.text), [part.text]);
  return (
    <div className="cr-panel">
      <span className="eyebrow">This {partNoun(work.kind)}</span>
      {part.summary ? <p>{part.summary}</p> : <p className="cr-muted">Not interpreted yet.</p>}
      {part.arc && <p className="cr-muted"><strong>Arc.</strong> {part.arc}</p>}
      {part.segments.some((segment) => segment.role === 'narration') && (
        <Field label="How it is told" hint={part.telling
          ? `${TELLING_LABELS[part.telling as Telling].hint}${part.telling_why && !part.telling_locked ? ` The director chose it: ${part.telling_why}` : ''} A change takes effect when you interpret again.`
          : 'Decided by the director when the text is interpreted.'}>
          <div className="segmented cr-telling">
            {(Object.keys(TELLING_LABELS) as Telling[]).map((telling) => (
              <button key={telling} type="button" className={part.telling === telling ? 'active' : ''} disabled={busy}
                onClick={() => void act(() => creatorApi.updatePart(work.id, part.id, { telling }))}>{TELLING_LABELS[telling].label}</button>
            ))}
          </div>
        </Field>
      )}
      {(part.intake || part.origin === 'imported') && <IntakePanel work={work} part={part} act={act} busy={busy} />}
      {part.coverage && (part.coverage.ok
        ? <p className="cr-check ok"><Check size={13} /> Every word of the text is in exactly one passage.</p>
        : <p className="cr-check bad"><AlertTriangle size={13} /> Part of the text is not covered: “{part.coverage.missing[0]}”</p>)}
      <div className="cr-panel-actions">
        <Field label="Interpret again" hint="Speakers and directions you changed yourself are kept.">
          <input value={note} placeholder="optional note: “the narrator is ironic”" onChange={(event) => setNote(event.target.value)} />
        </Field>
        <Button disabled={busy} onClick={() => void act(() => creatorApi.interpret(work.id, part.id, note)).then(() => setNote(''))}><Sparkles size={14} /> Interpret</Button>
        {part.origin === 'written' && (
          <Button disabled={busy || !note.trim()} title="Write the script again with this note. The cast is kept; the audio is produced anew."
            onClick={() => { if (window.confirm('Write this part again? The current script and its takes stay in Versions (a safety point is made first).')) void act(() => creatorApi.rewrite(work.id, part.id, { note })).then(() => setNote('')); }}>
            <PenLine size={14} /> Rewrite with this note
          </Button>
        )}
      </div>
      <details className="cr-details" open={editingText} onToggle={(event) => setEditingText((event.target as HTMLDetailsElement).open)}>
        <summary>{part.text_locked ? 'Source text (protected)' : 'Edit the text'}</summary>
        <textarea className="cr-source" value={text} rows={12} readOnly={part.text_locked} onChange={(event) => setText(event.target.value)} />
        {part.text_locked
          ? <Button variant="ghost" onClick={() => { if (window.confirm('Unlock the wording of this imported text for editing?')) void act(() => creatorApi.updatePart(work.id, part.id, { text_locked: false })); }}><Lock size={13} /> Unlock the wording</Button>
          : <Button disabled={text === part.text || busy} onClick={() => void act(() => creatorApi.updatePart(work.id, part.id, { text }))}>Save text</Button>}
      </details>
      <div className="cr-panel-foot">
        <Button variant="ghost" onClick={() => void act(() => creatorApi.openFolder(work.id))}><FolderOpen size={14} /> Open the work folder</Button>
        <Button variant="ghost" disabled={busy} onClick={() => setRemoving(true)}><Trash2 size={14} /> Remove this {partNoun(work.kind)}…</Button>
      </div>
      <DeleteDialog open={removing} work={work} part={part} act={act} onClose={() => setRemoving(false)} notify={notify}
        onDone={() => { setRemoving(false); go({ part: null }); }} />
    </div>
  );
}

function IntakePanel({ work, part, act, busy }: { work: Work; part: Part; act: Act; busy: boolean }) {
  const [note, setNote] = useState('');
  const intake = part.intake;
  const review = (intake?.items ?? []).filter((item) => !item.sure || item.kept);
  const toggle = (key: string) => {
    const keep = intake?.keep ?? [];
    void act(() => creatorApi.tidy(work.id, part.id, { keep: keep.includes(key) ? keep.filter((item) => item !== key) : [...keep, key] }));
  };
  return (
    <details className="cr-details cr-intake" open={review.length > 0 && !part.segments.length}>
      <summary>
        Imported text{intake && Object.keys(intake.summary).length ? ` · tidied${review.filter((item) => !item.kept).length ? ` · ${review.filter((item) => !item.kept).length} to check` : ''}` : ''}
      </summary>
      {intake && Object.keys(intake.summary).length > 0
        ? <p className="cr-muted">{intakeSummary(intake)}. {intake.by === 'assistant' ? 'Rules written by the assistant' : 'Built-in rules'}; no word was changed.</p>
        : <p className="cr-muted">The text was read as pasted.</p>}
      {intake?.notes && <p className="cr-muted">{intake.notes}</p>}
      {review.length > 0 && (
        <ul className="cr-intake-items">
          {review.map((item) => (
            <li key={item.key} className={item.kept ? 'kept' : ''}>
              <span>
                {item.op === 'drop_lines'
                  ? <>{item.kept ? 'Kept' : 'Removed'} the line <q>{item.before}</q>{item.why ? <small> ({item.why})</small> : null}</>
                  : <><q>{item.before.replace('⏎', '')}</q> → <q>{item.after}</q></>}
                <small>{item.context}</small>
              </span>
              <Button variant="ghost" disabled={busy} onClick={() => toggle(item.key)}>
                {item.op === 'drop_lines' ? (item.kept ? 'Remove it' : 'Keep it') : `Use “${item.alternative}”`}
              </Button>
            </li>
          ))}
        </ul>
      )}
      {intake && intake.rejected.length > 0 && (
        <p className="cr-muted">{intake.rejected.length} rule{intake.rejected.length === 1 ? ' was' : 's were'} not applied because {intake.rejected.length === 1 ? 'it' : 'they'} would have changed words: {intake.rejected[0].reason}.</p>
      )}
      <Field label="Tidy again" hint="Describe what is off, e.g. “speakers are in square brackets”, “every page starts with the book title”. The words themselves never change.">
        <input value={note} placeholder="optional note for the assistant" onChange={(event) => setNote(event.target.value)} />
      </Field>
      <div className="cr-row-actions">
        <Button disabled={busy} onClick={() => void act(() => creatorApi.tidy(work.id, part.id, { note, keep: [] })).then(() => setNote(''))}><Sparkles size={14} /> Tidy</Button>
      </div>
      {part.source && part.source !== part.text && (
        <details className="cr-details">
          <summary>As pasted</summary>
          <textarea className="cr-source" value={part.source} rows={10} readOnly />
        </details>
      )}
    </details>
  );
}

function BulkInspector({ ids, work, part, act }: { ids: string[]; work: Work; part: Part; act: Act }) {
  const update = (patch: Record<string, unknown>) => void act(() => creatorApi.updateSegments(work.id, part.id, ids, patch));
  return (
    <div className="cr-panel">
      <span className="eyebrow">{ids.length} passages selected</span>
      <Field label="Give them to">
        <select value="" onChange={(event) => { if (event.target.value) update({ speaker: event.target.value }); }}>
          <option value="">Choose a speaker…</option>
          {work.characters.map((character) => <option key={character.id} value={character.id}>{character.name}</option>)}
        </select>
      </Field>
      <div className="cr-panel-actions">
        <Button onClick={() => update({ silent: true })}><VolumeX size={14} /> Do not voice</Button>
        <Button onClick={() => update({ silent: false })}>Voice again</Button>
      </div>
      <p className="studio-hint">Use the director bar below for a note in your own words, or “Retake” to record them again unchanged.</p>
    </div>
  );
}

function SegmentInspector({ segment, work, part, colours, act, notify, busy, player, canPlayFrom, onPlayFrom }: {
  segment: Segment; work: Work; part: Part; colours: Record<string, string>; act: Act; notify: (message: string) => void; busy: boolean;
  player: ReturnType<typeof usePlayer>; canPlayFrom: boolean; onPlayFrom: () => void;
}) {
  const direction = segment.direction || {};
  const [instruct, setInstruct] = useState(direction.instruct || '');
  const [emotion, setEmotion] = useState(direction.emotion || '');
  const [spoken, setSpoken] = useState(segment.spoken || '');
  const [text, setText] = useState(segment.text);
  const [splitting, setSplitting] = useState(false);
  useEffect(() => {
    setInstruct(segment.direction?.instruct || '');
    setEmotion(segment.direction?.emotion || '');
    setSpoken(segment.spoken || '');
    setText(segment.text);
    setSplitting(false);
  }, [segment.id, segment.direction?.instruct, segment.direction?.emotion, segment.spoken, segment.text]);
  const update = (patch: Record<string, unknown>) => act(() => creatorApi.updateSegments(work.id, part.id, [segment.id], patch));
  const takes = segment.takes.slice().reverse();
  const index = part.segments.findIndex((item) => item.id === segment.id);
  const words = segment.text.split(/(\s+)/);
  return (
    <div className="cr-panel">
      <span className="eyebrow">Passage · {stateLabel(segment)}</span>
      {part.text_locked
        ? <p className="cr-quote" style={{ borderColor: segment.speaker ? colours[segment.speaker] : undefined }}>{segment.text}</p>
        : <textarea className="cr-quote-edit" value={text} rows={3} onChange={(event) => setText(event.target.value)} onBlur={() => { if (text.trim() && text.trim() !== segment.text) void update({ text }); }} />}

      {segment.role !== 'stage' && (
        <Field label="Speaker">
          <select value={segment.speaker ?? ''} onChange={(event) => void update({ speaker: event.target.value || null })}>
            <option value="">Nobody yet</option>
            {work.characters.map((character) => <option key={character.id} value={character.id}>{character.name}{character.id === segment.alt_speaker ? ' (also possible)' : ''}</option>)}
          </select>
        </Field>
      )}
      {['speech', 'thought', 'narration', 'tag'].includes(segment.role) && (
        <div className="cr-form-grid two">
          <Field label="What it is" hint="Speech is said aloud; a thought is thought (voiced by the character as an inner voice, or by the narrator); narration and attributions belong to the narrator.">
            <select value={segment.role} onChange={(event) => void update({ role: event.target.value, ...(event.target.value === 'thought' || event.target.value === 'speech' ? { speaker: segment.speaker } : {}) })}>
              <option value="speech">Speech</option>
              <option value="thought">A thought</option>
              <option value="narration">Narration</option>
              <option value="tag">Attribution (“said she”)</option>
            </select>
          </Field>
          {segment.role === 'thought' && (
            <Field label="Voiced by" hint={`The work's default: ${work.settings.thoughts === 'narrator' ? 'the narrator' : 'the character'}.`}>
              <select value={segment.thought_voice ?? ''} onChange={(event) => void update({ thought_voice: event.target.value || null })}>
                <option value="">As the work decides</option>
                <option value="character">The character, inward</option>
                <option value="narrator">The narrator</option>
              </select>
            </Field>
          )}
          {segment.role === 'tag' && work.settings.speaker_tags === 'skip' && (
            <Field label="Heard" hint="This work skips attributions. An exception reads this one anyway.">
              <select value={segment.speak ? 'yes' : ''} onChange={(event) => void update({ speak: event.target.value === 'yes' ? true : null, ...(event.target.value === 'yes' ? { silent: false } : {}) })}>
                <option value="">No - as the rule says</option>
                <option value="yes">Yes - an exception</option>
              </select>
            </Field>
          )}
        </div>
      )}
      {segment.role === 'speech' && (segment.confidence ?? 1) < 0.7 && !(segment.locked || []).includes('speaker') && (
        <Button onClick={() => void update({ confirm_speaker: true })}><Check size={14} /> The speaker is right</Button>
      )}

      {segment.role !== 'stage' && (
        <>
          <div className="cr-form-grid two">
            <Field label="Feeling"><input value={emotion} placeholder="neutral" onChange={(event) => setEmotion(event.target.value)} onBlur={() => { if (emotion !== (direction.emotion || '')) void update({ direction: { emotion } }); }} /></Field>
            <Field label={`Intensity ${direction.intensity ?? 1} / 5`}>
              <input type="range" min={1} max={5} step={1} value={direction.intensity ?? 1} onChange={(event) => void update({ direction: { intensity: Number(event.target.value) } })} />
            </Field>
          </div>
          {segment.role === 'speech' && (
            <Field label="Event (experimental)" hint="A real whisper, a laugh before the line, or crying. A donor voice performs the line and this voice takes the performance over: slower, and always worth a listen.">
              <select value={direction.event ?? ''} onChange={(event) => void update({ direction: { event: event.target.value || null } })}>
                <option value="">None</option>
                <option value="whisper">Whispered</option>
                <option value="laugh">With a laugh</option>
                <option value="cry">Crying</option>
              </select>
            </Field>
          )}
          {segment.role === 'speech' && index > 0 && (
            <div className="cr-form-grid two">
              <Field label="Comes in" hint="How this line follows the one before. Cutting in makes the line before break off.">
                <select value={segment.entry ?? ''} onChange={(event) => void update({ entry: event.target.value || null })}>
                  <option value="">After a natural pause</option>
                  {(Object.keys(ENTRY_LABELS) as Entry[]).map((entry) => <option key={entry} value={entry}>{ENTRY_LABELS[entry].label}</option>)}
                </select>
              </Field>
              {segment.entry && (
                <Field label={ENTRY_LABELS[segment.entry].unit}>
                  <input type="number" min={0} max={2500} step={20} value={segment.entry_ms ?? ''} placeholder={ENTRY_LABELS[segment.entry].ms === null ? 'automatic' : String(ENTRY_LABELS[segment.entry].ms)}
                    onChange={(event) => void update({ entry_ms: event.target.value === '' ? null : Number(event.target.value) })} />
                </Field>
              )}
            </div>
          )}
          {segment.role === 'speech' && (
            <Field label="Tempo from here" hint="Only where the exchange changes gear inside a scene: from this line on people answer each other at this tempo, until the next change or the end of the scene.">
              <select value={segment.tempo ?? ''} onChange={(event) => void update({ tempo: event.target.value || null })}>
                <option value="">As the scene</option>
                {(Object.keys(TEMPO_LABELS) as Tempo[]).map((tempo) => <option key={tempo} value={tempo}>{TEMPO_LABELS[tempo]}: {TEMPO_HINTS[tempo]}</option>)}
              </select>
            </Field>
          )}
          <Field label="Direction for the voice" hint={segment.state.directed
            ? 'English, one or two short sentences: the feeling first, then pace, loudness, pitch.'
            : 'Empty or light: rendered faithfully in the voice’s natural tone. Write a direction to shape the delivery.'}>
            <textarea value={instruct} rows={3} placeholder="e.g. Disappointed and quiet, slower, the voice sinking at the end." onChange={(event) => setInstruct(event.target.value)}
              onBlur={() => { if (instruct !== (direction.instruct || '')) void update({ direction: { instruct } }); }} />
          </Field>
          <details className="cr-details">
            <summary>Reading, pause, splitting</summary>
            <Field label="Read as" hint="Only how it is spoken (a name, a number, an abbreviation). The text itself does not change.">
              <input value={spoken} placeholder={segment.spoken_text} onChange={(event) => setSpoken(event.target.value)} onBlur={() => { if (spoken !== (segment.spoken || '')) void update({ spoken }); }} />
            </Field>
            {segment.speaker && (() => {
              const accent = work.characters.find((item) => item.id === segment.speaker)?.accent;
              return (
                <Field label="Accent in this line" hint={accent ? `The character speaks with ${accent}. Write another accent for an imitation, or "none".` : 'Only for an imitation or a deliberate change of accent.'}>
                  <input key={`accent-${segment.id}`} defaultValue={direction.accent ?? ''} placeholder={accent || 'as the character'}
                    onBlur={(event) => {
                      const value = event.target.value.trim();
                      if (value !== (direction.accent ?? '')) void update({ direction: { accent: value === '' ? null : value.toLowerCase() === 'none' ? '' : value } });
                    }} />
                </Field>
              );
            })()}
            <Field label="Pause before (ms)" hint="Empty: decided from the text's structure.">
              <input type="number" min={0} max={6000} step={50} value={segment.gap_ms ?? ''} placeholder="automatic"
                onChange={(event) => void update({ gap_ms: event.target.value === '' ? null : Number(event.target.value) })} />
            </Field>
            <div className="cr-row-actions">
              <Button onClick={() => setSplitting(!splitting)}><Scissors size={14} /> Split into two beats</Button>
              {index < part.segments.length - 1 && <Button onClick={() => void act(() => creatorApi.mergeSegment(work.id, part.id, segment.id))}>Join with the next</Button>}
              <Button onClick={() => void update({ silent: !segment.silent })}><VolumeX size={14} /> {segment.silent ? 'Voice it' : 'Do not voice'}</Button>
            </div>
            {splitting && (
              <p className="cr-split">Click the word the second beat starts with:{' '}
                {words.map((word, position) => {
                  const offset = words.slice(0, position).join('').length;
                  return /\S/.test(word) && offset > 0
                    ? <button key={`${position}-${word}`} type="button" onClick={() => void act(() => creatorApi.splitSegment(work.id, part.id, segment.id, offset))}>{word}</button>
                    : <span key={`${position}-${word}`}>{word}</span>;
                })}
              </p>
            )}
          </details>
        </>
      )}

      <div className="cr-takes-head">
        <span className="eyebrow">Takes</span>
        <div className="cr-row-actions">
          {canPlayFrom && <Button variant="ghost" onClick={onPlayFrom} title="The chapter mix from this passage, with music, sound and timing (P)"><Play size={13} /> Play the mix from here</Button>}
          <Button disabled={busy || segment.state.state === 'unvoiced' || segment.state.state === 'silent'} onClick={() => void act(() => creatorApi.produce(work.id, part.id, { segments: [segment.id], force: segment.state.state === 'ok' }))}>
            <RefreshCw size={13} /> {segment.state.state === 'ok' ? 'Another take' : 'Record'}
          </Button>
        </div>
      </div>
      {takes.length === 0 && <p className="cr-muted">{segment.state.state === 'unvoiced' ? 'This speaker has no voice yet.' : 'Not recorded yet.'}</p>}
      <ul className="cr-takes">
        {takes.map((take) => <TakeItem key={take.id} take={take} segment={segment} workId={work.id} player={player}
          onUse={() => void update({ pick: take.id }).then(() => notify('This take is used. Update the mix to hear it in context.'))} />)}
      </ul>
      {segment.previous_pick && (
        <div className="cr-compare">
          <span>Compare the new take with the one before.</span>
          <div className="cr-row-actions">
            <Button onClick={() => void update({ pick: segment.previous_pick })}><Undo2 size={13} /> Back to the previous take</Button>
            <Button variant="ghost" onClick={() => void update({ settle: true })}>Keep the new one</Button>
          </div>
        </div>
      )}
    </div>
  );
}

function TakeItem({ take, segment, workId, player, onUse }: { take: Take; segment: Segment; workId: string; player: ReturnType<typeof usePlayer>; onUse: () => void }) {
  const picked = segment.pick === take.id;
  const previous = segment.previous_pick === take.id;
  const key = `take-${take.id}`;
  const reasons = take.screen?.reasons ?? [];
  const why = { first: 'first pass', update: 'after a change', retake: 'retake', revise: 'after your note', 'auto-retake': 'automatic retake', recast: 'new voice' }[take.reason ?? ''] ?? take.reason;
  return (
    <li className={`cr-take ${picked ? 'picked' : ''} ${take.status}`}>
      <button type="button" className="cr-seg-play" disabled={take.status !== 'ok'} onClick={() => player.toggle(key, takeUrl(workId, take.id))}>
        {take.status === 'pending' ? <LoaderCircle className="spin" size={14} /> : player.playing === key ? <Pause size={14} /> : <Play size={14} />}
      </button>
      <div>
        <strong>{picked ? 'In use' : previous ? 'Previous' : take.status === 'failed' ? 'Failed' : take.status === 'pending' ? 'Rendering' : 'Take'}
          <small>{take.duration ? ` · ${take.duration.toFixed(1)} s` : ''} · {takeMethod(take)}{why ? ` · ${why}` : ''}</small></strong>
        {take.instruct && <span className="cr-take-instruct">{take.instruct}</span>}
        {take.status === 'failed' && <span className="cr-flag fail">{take.error}</span>}
        {reasons.map((reason) => <span key={reason.code} className={`cr-flag ${reason.level}`}>{reason.level === 'ear' ? <Ear size={11} /> : <AlertTriangle size={11} />} {reason.message}</span>)}
        {take.status === 'ok' && reasons.length === 0 && <span className="cr-flag okay"><Check size={11} /> Passed the automatic checks{take.screen?.words_checked === false ? ' (words not checked)' : ''}</span>}
        {take.heard && <span className={`cr-flag heard ${take.heard.verdict}`} title={take.heard.note || undefined}><Ear size={11} /> You: {HEARD_LABELS[take.heard.verdict]}{take.heard.note ? ` — ${take.heard.note}` : ''}</span>}
      </div>
      {!picked && take.status === 'ok' && <Button variant="ghost" onClick={onUse}>Use</Button>}
    </li>
  );
}

// ── cast ─────────────────────────────────────────────────────────────────

function CastTab({ work, colours, act, notify, busy, assistantReady, partId }: {
  work: Work; colours: Record<string, string>; act: Act; notify: (message: string) => void; busy: boolean; assistantReady: boolean; partId: string | null;
}) {
  const [voices, setVoices] = useState<SavedVoice[]>([]);
  const [picking, setPicking] = useState<Character | null>(null);
  const [adding, setAdding] = useState('');
  const [note, setNote] = useState('');
  const player = usePlayer();
  const [earlier, setEarlier] = useState<Record<string, EarlierVoice[]>>({});
  const loadVoices = useCallback(() => creatorApi.voices().then((result) => setVoices(result.voices)).catch(() => setVoices([])), []);
  useEffect(() => { void loadVoices(); }, [loadVoices, work.updated_at]);
  useEffect(() => { creatorApi.earlierVoices(work.id).then((result) => setEarlier(result.voices)).catch(() => setEarlier({})); }, [work.id, work.updated_at]);
  const collection = work.book?.form === 'collection';
  const [allTales, setAllTales] = useState(false);
  // a collection: the cast of the tale that is open (and the storyteller); every tale has a cast of its own
  const inTale = collection && !allTales && partId ? work.characters.filter((character) => !character.story || character.story === partId) : work.characters;
  // a novel: people of chapters nobody prepared yet are cast when their chapter is prepared, not now
  const [showLater, setShowLater] = useState(false);
  const later = laterInTheBook(work);
  const shown = showLater ? inTale : inTale.filter((character) => !later.has(character.id));
  const proposedNow = shown.filter((character) => character.voice?.status === 'proposed');
  const open = inTale.filter((character) => !character.voice?.profile_id && !later.has(character.id));
  const saveBible = (key: string, value: string) => void act(() => creatorApi.updateWork(work.id, { bible: { [key]: value } }));
  const pickingNow = picking ? work.characters.find((character) => character.id === picking.id) ?? null : null;
  return (
    <div className="cr-cast-layout">
      <section className="cr-cast">
        <div className="cr-section-head">
          <div><h2>Cast</h2><p>Who speaks, who they are, and which voice plays them. Voices stay with their characters across every {partNoun(work.kind)}.</p></div>
          <div className="cr-row-actions">
            {collection && <label className="cr-check-row"><input type="checkbox" checked={allTales} onChange={(event) => setAllTales(event.target.checked)} /> Every tale</label>}
            {proposedNow.length > 0 && (
              <Button disabled={busy} title="The proposed voices become the cast: they are kept for every later chapter, and nothing is designed again for them."
                onClick={() => void act(() => creatorApi.approveCast(work.id))}>
                <Check size={15} /> Keep all {proposedNow.length} proposed
              </Button>
            )}
            {open.length > 0 && (
              <>
                <input className="cr-cast-note" value={note} placeholder="casting wish (optional)" onChange={(event) => setNote(event.target.value)} />
                <Button variant="primary" disabled={busy} onClick={() => void act(() => creatorApi.cast(work.id, { note }))}>
                  <WandSparkles size={15} /> Cast {open.length} open voice{open.length === 1 ? '' : 's'}
                </Button>
              </>
            )}
          </div>
        </div>
        {!assistantReady && open.length > 0 && <Notice>Without the assistant, new voices are designed from each character's notes. Choose saved voices by hand for more control.</Notice>}
        <div className="cr-cast-grid">
          {shown.map((character) => (
            <CharacterCard key={character.id} character={character} work={work} colour={colours[character.id]} act={act} busy={busy} player={player} onPick={() => setPicking(character)}
              earlier={earlier[character.id] ?? []} notify={notify} />
          ))}
          {later.size > 0 && (
            <button type="button" className="cr-character later" onClick={() => setShowLater(!showLater)}
              title="People of chapters that are not prepared yet. They get a voice when their chapter is prepared - nobody is designed before the chapter that needs them.">
              <strong>{showLater ? 'Hide' : 'Show'} {later.size} people later in the book</strong>
              <small>{showLater ? 'They are cast when their chapter is prepared.' : [...later].slice(0, 6).map((id) => work.characters.find((c) => c.id === id)?.name).join(' · ')}</small>
            </button>
          )}
          <div className="cr-character add">
            <strong>Someone is missing?</strong>
            <input value={adding} placeholder="Name of the character" onChange={(event) => setAdding(event.target.value)} />
            <Button disabled={!adding.trim()} onClick={() => void act(() => creatorApi.addCharacter(work.id, { name: adding })).then(() => setAdding(''))}><Plus size={14} /> Add</Button>
          </div>
        </div>
      </section>

      <section className="cr-world">
        <div className="cr-section-head"><div><h2>World</h2><p>What the assistant knows about this work. It reads this before every interpretation, every script and every note.</p></div></div>
        {([
          ['premise', 'Premise', 'What the work is about.'],
          ['style', 'Tone and style', 'How it should feel and sound.'],
          ['narration', 'Narration', 'Who tells it, and how.'],
          ['format', 'Format', 'For a recurring show: concept, segments, running jokes, how an episode opens and ends.'],
          ['notes', 'Your notes', 'Anything the director and the writer should always respect.'],
        ] as const).map(([key, label, hint]) => (
          <Field key={key} label={label} hint={hint}>
            <InlineText multiline value={work.bible[key] || ''} onSave={(value) => saveBible(key, value)} />
          </Field>
        ))}
        <div className="cr-form-grid two">
          <Field label="Speaker tags" hint="“…,” said Alice. Skipping them suits an audio play; the text itself stays untouched.">
            <select value={work.settings.speaker_tags ?? 'keep'} onChange={(event) => void act(() => creatorApi.updateWork(work.id, { settings: { speaker_tags: event.target.value } }))}>
              <option value="keep">Read by the narrator</option>
              <option value="skip">Skip (the voices tell who speaks)</option>
            </select>
          </Field>
          <Field label="Pauses" hint="Between passages, paragraphs and scenes.">
            <select value={String(work.settings.pace ?? 1)} onChange={(event) => void act(() => creatorApi.updateWork(work.id, { settings: { pace: Number(event.target.value) } }))}>
              <option value="0.75">Tight</option><option value="1">Natural</option><option value="1.3">Roomy</option>
            </select>
          </Field>
          <Field label="Rendering" hint="Fast is experimental: about twice the speed, a first pass that can drop a word. Every take is checked against the text and retaken on the proven path if a word is in doubt.">
            <select value={work.settings.render ?? 'safe'} onChange={(event) => void act(() => creatorApi.updateWork(work.id, { settings: { render: event.target.value } }))}>
              <option value="safe">Careful (proven path)</option>
              <option value="fast">Fast (experimental)</option>
            </select>
          </Field>
          <Field label="Whisper, laugh, crying" hint="Experimental: where the text or your note asks for one, a donor voice performs the line and the cast voice takes the performance over.">
            <select value={work.settings.expressive ?? 'on'} onChange={(event) => void act(() => creatorApi.updateWork(work.id, { settings: { expressive: event.target.value } }))}>
              <option value="on">Perform them (experimental)</option>
              <option value="off">Off: direct them as ordinary speech</option>
            </select>
          </Field>
          <Field label="Thoughts" hint="Who voices what a character thinks. A single passage can decide otherwise (Script → select it → What it is).">
            <select value={work.settings.thoughts ?? 'character'} onChange={(event) => void act(() => creatorApi.updateWork(work.id, { settings: { thoughts: event.target.value } }))}>
              <option value="character">The character, as an inner voice</option>
              <option value="narrator">The narrator</option>
            </select>
          </Field>
          <Field label="Accents" hint="A character's accent is said again in every directed take, where the voice would otherwise lose it. Takes without direction carry it from the voice itself.">
            <select value={work.settings.accent_hold ?? 'on'} onChange={(event) => void act(() => creatorApi.updateWork(work.id, { settings: { accent_hold: event.target.value } }))}>
              <option value="on">Keep each character's accent</option>
              <option value="off">Off</option>
            </select>
          </Field>
          <Field label="Timing" hint="Natural: every pause is the silence you hear, and it follows the scene: quick in a quarrel, room after a weighty line, a held moment where one is directed; a line someone interrupts is performed in full flow. Classic is the earlier way (pauses between the edges of the takes). Switching makes a new mix from the same takes; only interrupted lines are recorded again with the next Produce.">
            <select value={dialogueTiming(work)} onChange={(event) => void act(() => creatorApi.updateWork(work.id, { settings: { dialogue: event.target.value } }))}>
              <option value="natural">Natural</option>
              <option value="classic">Classic (the earlier way)</option>
            </select>
          </Field>
        </div>
        {work.parts.some((entry) => entry.summary) && (
          <div className="cr-memory">
            <span className="eyebrow">What happened so far</span>
            {work.parts.filter((entry) => entry.summary).map((entry) => <p key={entry.id}><strong>{entry.title}.</strong> {entry.summary}</p>)}
          </div>
        )}
      </section>

      <Modal open={!!pickingNow} onOpenChange={(value) => { if (!value) { setPicking(null); player.stop(); } }} title={pickingNow ? `A voice for ${pickingNow.name}` : ''}
        description="Choose a saved voice or design a new one. Passages already recorded with another voice are marked and re-recorded when you produce.">
        {pickingNow && <VoicePicker character={pickingNow} work={work} voices={voices} act={act} notify={notify} busy={busy} player={player} onDone={() => { setPicking(null); player.stop(); void loadVoices(); }} />}
      </Modal>
    </div>
  );
}

function CharacterCard({ character, work, colour, act, busy, player, onPick, earlier, notify }: {
  character: Character; work: Work; colour: string; act: Act; busy: boolean; player: ReturnType<typeof usePlayer>; onPick: () => void;
  earlier: EarlierVoice[]; notify: (message: string) => void;
}) {
  const voice = character.voice;
  const update = (patch: Record<string, unknown>) => void act(() => creatorApi.updateCharacter(work.id, character.id, patch));
  const sample = voice?.generation_id ?? voice?.candidates?.find((candidate) => candidate.profile_id === voice.profile_id)?.id;
  const playVoice = async () => {
    const key = `voice-${character.id}`;
    if (sample) { player.toggle(key, takeUrl(work.id, sample)); return; }
    if (!voice?.profile_id) return;
    try {
      const response = await fetch(`/api/profiles/${encodeURIComponent(voice.profile_id)}/samples`);
      const samples = (await response.json()) as Array<{ id: string }>;
      if (samples[0]) player.toggle(key, `/api/samples/${encodeURIComponent(samples[0].id)}`);
    } catch { /* no sample to play */ }
  };
  return (
    <div className="cr-character" style={{ ['--speaker' as string]: colour }}>
      <div className="cr-character-head">
        <i className="cr-avatar">{character.name.slice(0, 1).toUpperCase()}</i>
        <div>
          <InlineText value={character.name} className="cr-character-name" onSave={(name) => update({ name })} />
          <select className="cr-role" value={character.role} onChange={(event) => update({ role: event.target.value })}>
            <option value="narrator">narrator</option><option value="character">character</option><option value="host">host</option><option value="guest">guest</option>
          </select>
        </div>
      </div>
      <div className={`cr-voice ${voice?.profile_id ? voice.status : 'open'}`}>
        {voice?.profile_id ? (
          <>
            <button type="button" className="cr-seg-play" onClick={() => void playVoice()} title="Hear this voice">{player.playing === `voice-${character.id}` ? <Pause size={14} /> : <Play size={14} />}</button>
            <div>
              <strong>{voice.profile_name}</strong>
              <small>{voice.source === 'designed' ? 'designed for this role' : voice.kind === 'preset' ? 'built-in speaker' : 'saved voice'}{voice.status === 'proposed' ? ' · proposed' : ''}</small>
              {voice.why && <small className="cr-why">{voice.why}</small>}
            </div>
          </>
        ) : <div><strong>No voice yet</strong><small>{voice?.candidates?.length ? 'Candidates are waiting for your ears.' : 'Cast it, or choose one yourself.'}</small></div>}
        <div className="cr-voice-actions">
          {voice?.status === 'proposed' && <Button variant="primary" onClick={() => update({ voice: { confirm: true } })}><Check size={13} /> Keep</Button>}
          <Button disabled={busy} onClick={onPick}>{voice?.profile_id ? 'Change' : 'Choose'}</Button>
        </div>
      </div>
      {earlier.length > 0 && (
        <div className="cr-earlier-voices">
          <span>Earlier</span>
          {earlier.map((entry) => (
            <button key={entry.profile_id} type="button" className="cr-chip" disabled={busy}
              title={`Bring back ${entry.profile_name ?? 'this voice'} (${entry.label ? `${entry.label}, ` : ''}${relativeTime(entry.at)}). Only the voice changes; lines it already spoke with the same direction need no new take.`}
              onClick={() => void act(() => creatorApi.restore(work.id, { ...(entry.version ? { version: entry.version } : { step: entry.step }), aspects: [`voice:${character.id}`] }))
                .then((result) => { if (result) notify(restoreMessage(result.report, `${character.name} speaks with ${entry.profile_name ?? 'the earlier voice'} again`)); })}>
              <Undo2 size={11} /> {entry.profile_name ?? 'earlier voice'}
            </button>
          ))}
        </div>
      )}
      <Field label="Who they are"><InlineText multiline value={character.description} placeholder="Temperament, role in the story." onSave={(description) => update({ description })} /></Field>
      <Field label="How they speak"><InlineText multiline value={character.delivery} placeholder="One sentence a director would give." onSave={(delivery) => update({ delivery })} /></Field>
      <Field label="Accent or dialect" hint="Kept in every directed take (a faithful take keeps the accent of the voice's own recording). Leave empty for none.">
        <InlineText value={character.accent ?? ''} placeholder="e.g. British English, Received Pronunciation" onSave={(accent) => update({ accent })} />
      </Field>
      {(character.arc?.length ?? 0) > 0 && (
        <details className="cr-details" open>
          <summary>Across the book</summary>
          {character.arc!.map((entry) => (
            <p key={entry.part} className="cr-history"><strong>{work.parts.find((p) => p.id === entry.part)?.title ?? entry.part}.</strong> {entry.note}</p>
          ))}
        </details>
      )}
      <Field label={`Expressive range · ${character.range >= 0.8 ? 'full' : character.range >= 0.6 ? 'restrained' : 'flat'}`} hint="How far this character's voice moves with emotion. A deliberately flat character stays flat even in strong moments.">
        <input type="range" min={0.2} max={1} step={0.1} value={character.range} onChange={(event) => update({ range: Number(event.target.value) })} />
      </Field>
      {character.history.length > 0 && (
        <details className="cr-details">
          <summary>Development ({character.history.length})</summary>
          {character.history.map((entry, index) => (
            <p key={`${entry.part}-${index}`} className="cr-history"><strong>{entry.part_title || entry.part}.</strong> {entry.note} <q>{entry.evidence}</q></p>
          ))}
        </details>
      )}
      {character.evidence && <p className="cr-evidence">First seen: <q>{character.evidence}</q></p>}
    </div>
  );
}

function VoicePicker({ character, work, voices, act, notify, busy, player, onDone }: {
  character: Character; work: Work; voices: SavedVoice[]; act: Act; notify: (message: string) => void; busy: boolean; player: ReturnType<typeof usePlayer>; onDone: () => void;
}) {
  const [query, setQuery] = useState('');
  const [allLanguages, setAllLanguages] = useState(false);
  const [brief, setBrief] = useState(character.voice?.brief || character.voice_brief || '');
  const [wish, setWish] = useState('');
  const candidates = (character.voice?.candidates ?? []).slice().reverse();
  const shown = voices
    .filter((voice) => allLanguages || voice.language === work.language)
    .filter((voice) => !query.trim() || `${voice.name} ${voice.description}`.toLowerCase().includes(query.toLowerCase()));
  const playSaved = async (voice: SavedVoice) => {
    try {
      const response = await fetch(`/api/profiles/${encodeURIComponent(voice.id)}/samples`);
      const samples = (await response.json()) as Array<{ id: string }>;
      if (samples[0]) player.toggle(`saved-${voice.id}`, `/api/samples/${encodeURIComponent(samples[0].id)}`);
      else notify('This voice has no reference sample to play.');
    } catch { notify('The sample could not be loaded.'); }
  };
  return (
    <div className="cr-modal-body cr-picker">
      <div className="cr-picker-col">
        <span className="eyebrow">Saved voices</span>
        <input value={query} placeholder="Search by name or description" onChange={(event) => setQuery(event.target.value)} />
        <label className="cr-direct"><input type="checkbox" checked={allLanguages} onChange={(event) => setAllLanguages(event.target.checked)} /> show all languages</label>
        <ul className="cr-voice-list">
          {shown.map((voice) => (
            <li key={voice.id} className={character.voice?.profile_id === voice.id ? 'current' : ''}>
              <button type="button" className="cr-seg-play" onClick={() => void playSaved(voice)}>{player.playing === `saved-${voice.id}` ? <Pause size={14} /> : <Play size={14} />}</button>
              <div>
                <strong>{voice.name}</strong>
                <small>{voice.kind}{voice.language !== work.language ? ` · ${voice.language}` : ''}{voice.cast_as.length ? ` · plays ${voice.cast_as.join(', ')}` : ''}</small>
                {voice.description && <small className="cr-why">{voice.description}</small>}
              </div>
              <Button aria-label={`Use the saved voice ${voice.name}`} onClick={() => void act(() => creatorApi.updateCharacter(work.id, character.id, { voice: { profile_id: voice.id } })).then(onDone)}>Use</Button>
            </li>
          ))}
          {shown.length === 0 && <li className="cr-muted">No saved voice matches.</li>}
        </ul>
        <p className="studio-hint">Clone a voice from a recording in <a href="#/voices">Voices</a>, or grow one in the <a href="#/lab">Voice Lab</a>. Voices you keep there appear in this list.</p>
      </div>
      <div className="cr-picker-col">
        <span className="eyebrow">Design a new voice</span>
        <Field label="Voice description" hint="English works best: who speaks, then pitch and texture, then pace and temperament.">
          <textarea rows={5} value={brief} onChange={(event) => setBrief(event.target.value)} placeholder="A woman in her fifties, about 55, native English speaker. Low, slightly husky voice…" />
        </Field>
        <Field label="Or just a wish" hint="The assistant writes the description for you.">
          <input value={wish} placeholder="“older and drier” · “a warm radio voice”" onChange={(event) => setWish(event.target.value)} />
        </Field>
        <Button variant="primary" disabled={busy} onClick={() => void act(() => creatorApi.voiceCandidates(work.id, character.id, { brief, note: wish }))}>
          {busy ? <LoaderCircle className="spin" size={14} /> : <WandSparkles size={14} />} Design two candidates
        </Button>
        {candidates.length > 0 && <span className="eyebrow">Candidates</span>}
        <ul className="cr-voice-list">
          {candidates.map((candidate) => (
            <li key={candidate.id} className={candidate.profile_id && candidate.profile_id === character.voice?.profile_id ? 'current' : ''}>
              <button type="button" className="cr-seg-play" disabled={candidate.status !== 'ok'} onClick={() => player.toggle(`cand-${candidate.id}`, takeUrl(work.id, candidate.id))}>
                {player.playing === `cand-${candidate.id}` ? <Pause size={14} /> : <Play size={14} />}
              </button>
              <div>
                <strong>{candidate.profile_id && candidate.profile_id === character.voice?.profile_id ? 'In use' : 'Candidate'}<small>{candidate.duration ? ` · ${candidate.duration.toFixed(0)} s` : ''}</small></strong>
                {candidate.screen?.reasons.map((reason) => <small key={reason.code} className="cr-flag warn">{reason.message}</small>)}
                {candidate.brief && <small className="cr-why">{candidate.brief}</small>}
              </div>
              {candidate.status === 'ok' && candidate.screen?.level !== 'fail' && !(candidate.profile_id && candidate.profile_id === character.voice?.profile_id) && (
                <Button aria-label={`Use this candidate (${candidate.duration ? candidate.duration.toFixed(0) : '?'} s)`} onClick={() => void act(() => creatorApi.keepVoiceCandidate(work.id, character.id, candidate.id)).then(onDone)}>Use</Button>
              )}
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}

// ── export ───────────────────────────────────────────────────────────────

const EXPORTS: Array<[string, string, string]> = [
  ['mp3', 'MP3', 'The finished piece, ready to publish.'],
  ['wav', 'WAV', 'The finished piece, uncompressed.'],
  ['manifest', 'Production data (JSON)', 'Every passage with speaker, text, direction, times and take: for pipelines.'],
  ['srt', 'Subtitles (SRT)', 'Captions in time with the audio.'],
  ['vtt', 'Subtitles (WebVTT)', 'The same captions for the web.'],
  ['transcript', 'Transcript', 'Who says what, with time marks.'],
  ['stems', 'Raw takes (ZIP)', 'Every take as its own WAV plus the manifest, to remix elsewhere. With music or sound: the voices, the music and the sound as separate files too.'],
  ['credits', 'Sound credits', 'The recordings this mix uses and the credit each licence asks for. Written by itself whenever a credit is required.'],
];

// ── music ────────────────────────────────────────────────────────────────

/** Every passage as an option, grouped by scene: a section may begin anywhere, not only at scene borders. */
function passageOptions(part: Part, only?: (segment: Segment) => boolean): ReactNode {
  return part.scenes.map((scene, index) => {
    const inside = part.segments.filter((segment) => segment.scene === scene.id && segment.role !== 'stage' && (!only || only(segment)));
    if (!inside.length) return null;
    return (
      <optgroup key={scene.id} label={`${index + 1}. ${scene.title || 'Scene'}`}>
        {inside.map((segment) => (
          <option key={segment.id} value={segment.id}>{segment.text.replace(/\s+/g, ' ').slice(0, 48)}{segment.text.length > 48 ? '…' : ''}</option>
        ))}
      </optgroup>
    );
  });
}

const opening = (part: Part, segmentId: string) => {
  const text = part.segments.find((segment) => segment.id === segmentId)?.text.replace(/\s+/g, ' ') ?? '';
  return text.length > 44 ? `${text.slice(0, 44)}…` : text;
};

/** The music of a part in three layers: the idea, sections (what the music does where, and why) and themes (the
 * pieces the author generates or imports). Changing any of them makes a new mix from the same takes. */
function MusicTab({ work, part, act, notify, busy, assistantReady, go }: {
  work: Work; part: Part; act: Act; notify: (message: string) => void; busy: boolean; assistantReady: boolean; go: (next: Partial<Route>) => void;
}) {
  const [note, setNote] = useState('');
  const score = part.score;
  const tracks = work.music ?? [];
  const lastCut = part.cuts[part.cuts.length - 1];
  const edit = (payload: Record<string, unknown>) => void act(() => creatorApi.updateScore(work.id, part.id, payload));
  const importInto = (file: File | undefined, theme?: ScoreTheme) => {
    if (!file) return;
    void act(() => creatorApi.importMusic(work.id, file, theme ? { theme: theme.id, part: part.id } : {}))
      .then((result) => { if (result) notify(`“${result.track.title}” is in this work's music${theme ? ` and plays as “${theme.name}”` : ''}.`); });
  };
  if (!part.segments.length) return <p className="cr-empty">Interpret the text first: the music follows its passages.</p>;
  const level = score ? MIX_LEVELS.reduce((best, entry) => (Math.abs(entry[0] - score.mix.level_db) < Math.abs(best[0] - score.mix.level_db) ? entry : best)) : MIX_LEVELS[1];
  return (
    <div className="cr-export cr-music">
      <section className="studio-card">
        <div className="cr-section-head">
          <div>
            <h2>Music for “{part.title}”</h2>
            <p>The director lays the music out in <strong>sections</strong> (what the music does where, and why) and <strong>themes</strong> (the pieces you generate or import). Change either at any time: the mix above follows in seconds, no voice is recorded again.</p>
          </div>
        </div>
        <div className="cr-row-actions cr-music-idea">
          <Field label="Musical idea" className="cr-wide" hint={assistantReady ? 'From the interpretation: the dramaturgy, the sections and a family of themes with prompts for a music generator (Gemini and others).' : 'Connect the assistant for a musical idea; sections and themes can always be laid out by hand.'}>
            <input value={note} placeholder="optional: “one theme throughout”, “sparse piano only”, “no music under the dialogue”" onChange={(event) => setNote(event.target.value)} disabled={!assistantReady} />
          </Field>
          <Button disabled={busy || !assistantReady} onClick={() => void act(() => creatorApi.scoreIdea(work.id, part.id, note)).then(() => setNote(''))}>
            <Sparkles size={14} /> {score?.sections.length ? 'New idea' : 'Develop a musical idea'}
          </Button>
          {part.score_previous && <Button variant="ghost" disabled={busy} onClick={() => edit({ restore: true })}><Undo2 size={14} /> Previous idea</Button>}
        </div>
        {score?.idea && <p className="cr-music-concept"><Music size={14} /> {score.idea}</p>}
        {!score?.sections.length && (
          <div className="cr-row-actions">
            <Button disabled={busy} onClick={() => edit({ add_theme: { name: 'Theme' }, quick: 'one' })}><Plus size={14} /> One theme for the whole {partNoun(work.kind)}</Button>
          </div>
        )}
      </section>

      {score && score.sections.length > 0 && (
        <>
          <section className="studio-card">
            <div className="cr-section-head"><div><h2>Under the voices</h2><p>For the whole {partNoun(work.kind)}. Each theme and each section can be quieter or louder on top of it.</p></div></div>
            <div className="cr-row-actions cr-mix-row">
              <label className="cr-check-row strong">
                <input type="checkbox" checked={score.mix.duck} onChange={(event) => edit({ mix: { duck: event.target.checked } })} />
                Lower the music while someone speaks, let it rise in the pauses
              </label>
              <MixLevel value={score.mix.level_db} label={level[1]} onCommit={(value) => edit({ mix: { level_db: value } })} />
            </div>
            <div className="cr-row-actions cr-quick">
              <span className="cr-muted">Try another layout - the sections stay:</span>
              <Button variant="ghost" disabled={busy} onClick={() => edit({ quick: 'one' })}>One theme throughout</Button>
              <Button variant="ghost" disabled={busy} onClick={() => edit({ quick: 'each' })}>A theme per section</Button>
              {score.proposed && <Button variant="ghost" disabled={busy} onClick={() => edit({ quick: 'proposed' })}>As the director proposed</Button>}
              <Button variant="ghost" disabled={busy} onClick={() => edit({ quick: 'none' })}>No music</Button>
            </div>
          </section>

          <section className="studio-card">
            <div className="cr-section-head"><div><h2>Sections</h2><p>Each lasts until the next one begins. The script shows where they start.</p></div></div>
            <ol className="cr-sections">
              {score.sections.map((section, index) => (
                <SectionRow key={section.id} section={section} index={index} part={part} score={score} busy={busy}
                  update={(patch) => edit({ section: section.id, patch })} edit={edit} />
              ))}
            </ol>
          </section>

          <section className="studio-card">
            <div className="cr-section-head">
              <div><h2>Themes</h2><p>The pieces of music. Generate one from its prompt, or import your own; a theme can play in several sections.</p></div>
              <Button variant="ghost" disabled={busy} onClick={() => edit({ add_theme: {} })}><Plus size={14} /> Add a theme</Button>
            </div>
            <div className="cr-cues">
              {score.themes.map((theme) => (
                <ThemeCard key={theme.id} theme={theme} work={work} score={score} tracks={tracks} busy={busy} notify={notify}
                  update={(patch) => edit({ theme: theme.id, patch })} remove={() => edit({ remove_theme: theme.id })}
                  importFile={(file) => importInto(file, theme)} />
              ))}
              {score.themes.length === 0 && <p className="cr-muted">No themes yet.</p>}
            </div>
            {lastCut && <div className="cr-row-actions"><Button variant="ghost" onClick={() => go({ tab: 'export' })}><Download size={14} /> Export</Button></div>}
          </section>
        </>
      )}

      <section className="studio-card">
        <div className="cr-section-head">
          <div><h2>Music of this work</h2><p>Tracks stay with the work: a show keeps its theme from episode to episode.</p></div>
          <label className="studio-button cr-file-button"><FileAudio size={14} /> Import a track<input type="file" accept="audio/*" onChange={(event) => { importInto(event.target.files?.[0]); event.target.value = ''; }} /></label>
        </div>
        {tracks.length === 0 && <p className="cr-muted">No tracks yet. Import a file you generated (Gemini, another tool) or one of your own.</p>}
        <ul className="cr-tracks">
          {tracks.map((track) => {
            const used = !!score?.themes.some((theme) => theme.track === track.id);
            return (
              <li key={track.id}>
                <div className="cr-track-head">
                  <InlineText value={track.title} className="cr-track-title" onSave={(title) => void act(() => creatorApi.updateMusic(work.id, track.id, { title }))} />
                  <span className="cr-muted">{formatClock(track.duration_s)}{used ? ' · in this part' : ''}</span>
                  <Button variant="ghost" disabled={busy || used} title={used ? 'Take it out of the theme first' : 'Remove from the work'}
                    onClick={() => { if (window.confirm(`Remove “${track.title}” from this work's music? The file stays, so earlier versions can still use it.`)) void act(() => creatorApi.deleteMusic(work.id, track.id)); }}><Trash2 size={13} /></Button>
                </div>
                <audio controls preload="none" src={musicUrl(work.id, track.id)} />
                {(track.theme_name || track.concept || track.prompt) && (
                  <small className="cr-muted">{track.theme_name ? `Made as “${track.theme_name}”. ` : ''}{track.concept || track.prompt}</small>
                )}
              </li>
            );
          })}
        </ul>
      </section>
    </div>
  );
}

/** The music's level under the voices, in dB relative to the speech: a fine slider that writes when it is let go
 * (not on every step), with the coarse name next to it. */
function MixLevel({ value, label, onCommit }: { value: number; label: string; onCommit: (value: number) => void }) {
  const [draft, setDraft] = useState(value);
  useEffect(() => setDraft(value), [value]);
  const commit = () => { if (draft !== value) onCommit(draft); };
  return (
    <label className="cr-mix-level">
      <span>Music level</span>
      <input type="range" min={-32} max={-6} step={1} value={draft} aria-label="Music level under the voices"
        onChange={(event) => setDraft(Number(event.target.value))} onPointerUp={commit} onKeyUp={commit} onBlur={commit} />
      <strong>{draft} dB</strong>
      <small>{draft === value ? label.toLowerCase() : ''}</small>
    </label>
  );
}

function SectionRow({ section, index, part, score, busy, update, edit }: {
  section: ScoreSection; index: number; part: Part; score: Score; busy: boolean;
  update: (patch: Record<string, unknown>) => void; edit: (payload: Record<string, unknown>) => void;
}) {
  const theme = score.themes.find((item) => item.id === section.theme);
  const order = part.segments.map((segment) => segment.id);
  const inside = (segment: Segment) => order.indexOf(segment.id) > order.indexOf(section.from) && order.indexOf(segment.id) <= order.indexOf(section.to ?? section.from);
  return (
    <li className={`cr-section ${section.music ? 'on' : 'off'}`}>
      <label className="cr-switch" title={section.music ? 'Music plays here' : 'No music here'}>
        <input type="checkbox" checked={section.music} disabled={busy} onChange={(event) => update({ music: event.target.checked })} />
        <span>{section.music ? <Music size={13} /> : <VolumeX size={13} />}</span>
      </label>
      <div className="cr-section-body">
        <div className="cr-section-title">
          <span className="cr-section-number">{index + 1}</span>
          <InlineText value={section.title} placeholder={section.music ? 'Section' : 'Without music'} className="cr-section-name" onSave={(title) => update({ title })} />
          <span className="cr-muted">from “{opening(part, section.from)}” · {formatClock(section.seconds ?? 0)}</span>
        </div>
        <InlineText value={section.function} placeholder={section.music ? 'What the music does here' : 'Why there is no music here'} className="cr-section-function" multiline onSave={(fn) => update({ function: fn })} />
        <div className="cr-row-actions">
          <select value={section.music ? section.theme ?? '' : ''} disabled={busy} onChange={(event) => update(event.target.value ? { theme: event.target.value } : { music: false })}>
            <option value="">No music</option>
            {score.themes.map((item) => <option key={item.id} value={item.id}>♪ {item.name}{item.track ? '' : ' (no track yet)'}</option>)}
            <option value="new">♪ A new theme…</option>
          </select>
          {section.music && (
            <select value={section.level} disabled={busy} onChange={(event) => update({ level: event.target.value })} title="This section relative to the part's level">
              {(Object.keys(SECTION_LEVEL_LABELS) as SectionLevel[]).map((value) => <option key={value} value={value}>{SECTION_LEVEL_LABELS[value]}</option>)}
            </select>
          )}
          {section.music && theme && !theme.track && <span className="cr-flag warn">waiting for a track</span>}
        </div>
        <details className="cr-details">
          <summary>Where it begins, timing</summary>
          <div className="cr-form-grid four">
            {index > 0 && (
              <Field label="Begins with">
                <select value={section.from} onChange={(event) => update({ from: event.target.value })}>{passageOptions(part)}</select>
              </Field>
            )}
            <Field label="Music alone before (s)"><input type="number" min={0} max={20} step={0.5} value={section.lead_in_s} onChange={(event) => update({ lead_in_s: Number(event.target.value) })} /></Field>
            <Field label="Music after the last words (s)"><input type="number" min={0} max={20} step={0.5} value={section.tail_s} onChange={(event) => update({ tail_s: Number(event.target.value) })} /></Field>
            <Field label="Fade in (s)"><input type="number" min={0} max={15} step={0.5} value={section.fade_s} onChange={(event) => update({ fade_s: Number(event.target.value) })} /></Field>
          </div>
          <div className="cr-row-actions">
            {part.segments.some(inside) && (
              <select value="" onChange={(event) => { if (event.target.value) edit({ split: { section: section.id, at: event.target.value } }); }}>
                <option value="">Split this section at…</option>
                {passageOptions(part, inside)}
              </select>
            )}
            {index > 0 && <Button variant="ghost" disabled={busy} onClick={() => edit({ merge: section.id })}>Join with the section before</Button>}
          </div>
        </details>
      </div>
    </li>
  );
}

function ThemeCard({ theme, work, score, tracks, busy, notify, update, remove, importFile }: {
  theme: ScoreTheme; work: Work; score: Score; tracks: NonNullable<Work['music']>; busy: boolean; notify: (message: string) => void;
  update: (patch: Record<string, unknown>) => void; remove: () => void; importFile: (file: File | undefined) => void;
}) {
  const [prompt, setPrompt] = useState(theme.prompt);
  const [concept, setConcept] = useState(theme.concept);
  useEffect(() => setPrompt(theme.prompt), [theme.prompt]);
  useEffect(() => setConcept(theme.concept), [theme.concept]);
  const track = tracks.find((item) => item.id === theme.track);
  const sections = score.sections.filter((section) => (theme.sections ?? []).includes(section.id));
  return (
    <div className={`cr-cue ${theme.track ? '' : 'waiting'}`}>
      <div className="cr-cue-head">
        <Music size={14} />
        <InlineText value={theme.name} className="cr-track-title" onSave={(name) => update({ name })} />
        <span className="cr-muted">
          {sections.length
            ? `plays in ${sections.map((section) => section.title || `section ${score.sections.indexOf(section) + 1}`).join(', ')} · needs about ${formatClock(theme.seconds ?? 0)}`
            : 'not used at the moment'}
        </span>
        <Button variant="ghost" disabled={busy} onClick={remove} title="Remove this theme (its sections go without music)"><X size={14} /></Button>
      </div>
      <textarea className="cr-concept" rows={2} value={concept} placeholder="Why this music, and how it relates to the other themes"
        onChange={(event) => setConcept(event.target.value)} onBlur={() => { if (concept !== theme.concept) update({ concept }); }} />
      <div className="cr-cue-track">
        <select value={theme.track ?? ''} onChange={(event) => update({ track: event.target.value || null })}>
          <option value="">{tracks.length ? 'Waiting for a track…' : 'No track yet'}</option>
          {tracks.map((item) => <option key={item.id} value={item.id}>{item.title} · {formatClock(item.duration_s)}</option>)}
        </select>
        <label className="studio-button cr-file-button"><FileAudio size={14} /> Import for this theme<input type="file" accept="audio/*" onChange={(event) => { importFile(event.target.files?.[0]); event.target.value = ''; }} /></label>
        {track && <audio controls preload="none" src={musicUrl(work.id, track.id)} />}
        <select value={theme.level ?? 'normal'} disabled={busy} title="This theme relative to the music level of the part"
          onChange={(event) => update({ level: event.target.value })}>
          {(Object.keys(SECTION_LEVEL_LABELS) as SectionLevel[]).map((value) => <option key={value} value={value}>{SECTION_LEVEL_LABELS[value]}</option>)}
        </select>
      </div>
      <Field label="Prompt for a music generator" hint="A shorter track is looped with a crossfade.">
        <textarea rows={3} value={prompt} onChange={(event) => setPrompt(event.target.value)} onBlur={() => { if (prompt !== theme.prompt) update({ prompt }); }}
          placeholder="e.g. Warm folk underscore, 80 BPM, fingerpicked guitar and soft cello, instrumental, no vocals, sparse and steady under a voice." />
      </Field>
      <div className="cr-row-actions">
        <Button variant="ghost" disabled={!prompt} onClick={() => {
          const text = theme.seconds ? `${prompt} Length: about ${formatClock(theme.seconds)}.` : prompt;
          void navigator.clipboard?.writeText(text).then(() => notify('Prompt copied (with the length it needs). Generate the track, then import it for this theme.'));
        }}><Copy size={13} /> Copy the prompt</Button>
      </div>
    </div>
  );
}

function ExportTab({ work, part, act, notify, jobs }: { work: Work; part: Part; act: Act; notify: (message: string) => void; jobs: CreatorJob[] }) {
  const newest = part.cuts[part.cuts.length - 1];
  // the newest mix by default; an earlier one stays reachable (render variants of it, fetch its old files)
  const [cutId, setCutId] = useState<string | null>(null);
  const shown = part.cuts.find((cut) => cut.id === cutId) ?? newest;
  const earlier = shown && newest && shown.id !== newest.id;
  const [files, setFiles] = useState<ExportFile[]>([]);
  const [history, setHistory] = useState<CutWithFiles[]>([]);
  const [chosen, setChosen] = useState<string[]>(['mp3']);
  const [kbps, setKbps] = useState(192);
  const [format, setFormat] = useState('landscape');
  const [working, setWorking] = useState(false);
  const videoJob = jobs.filter((job) => job.kind === 'video' && job.part_id === part.id).sort((a, b) => b.started_at.localeCompare(a.started_at))[0];
  const load = useCallback(() => {
    if (!shown) return;
    creatorApi.cut(work.id, part.id, shown.id).then((result) => setFiles(result.files)).catch(() => setFiles([]));
    creatorApi.cuts(work.id, part.id).then((result) => setHistory(result.cuts)).catch(() => setHistory([]));
  }, [work.id, part.id, shown?.id]);
  useEffect(() => { load(); }, [load, videoJob?.status]);
  if (!shown || !newest) return <p className="cr-empty">Produce this {partNoun(work.kind)} first. The finished mix and everything around it is exported from here.</p>;
  const current = part.cut_current && part.complete;
  const label = (id: string) => `Mix ${id.replace('c', '#')}`;
  const run = async (formats: string[], download: boolean) => {
    setWorking(true);
    const result = await act(() => creatorApi.exportFiles(work.id, part.id, formats, kbps, shown.id));
    setWorking(false);
    if (!result) return;
    setFiles(result.all);
    load();
    if (download && result.files[0]) window.location.assign(cutFileUrl(work.id, part.id, result.cut, result.files[0].name, true));
    else notify(`${result.files.length} file${result.files.length === 1 ? '' : 's'} ready.`);
  };
  // earlier mixes that something was exported from: their files stay one click away, grouped by mix
  const exported = history.filter((cut) => cut.id !== shown.id && cut.files.length > 0);
  return (
    <div className="cr-export">
      <section className="studio-card">
        <div className="cr-section-head">
          <div>
            <h2>{part.title}</h2>
            <p>{label(shown.id)} · {formatClock(shown.duration)} · {shown.segments} takes · {new Date(shown.at).toLocaleString()}</p>
          </div>
          <div className="cr-row-actions">
            {part.cuts.length > 1 && (
              <Field label="Version">
                <select value={shown.id} onChange={(event) => setCutId(event.target.value === newest.id ? null : event.target.value)}>
                  {[...part.cuts].reverse().map((cut) => {
                    const made = history.find((item) => item.id === cut.id)?.files ?? [];
                    const kinds = [...new Set(made.map((file) => file.kind.toUpperCase()))].join(', ');
                    return (
                      <option key={cut.id} value={cut.id}>
                        {label(cut.id)}{cut.id === newest.id ? ' · newest' : ''} · {new Date(cut.at).toLocaleString([], { dateStyle: 'short', timeStyle: 'short' })}{kinds ? ` · ${kinds}` : ''}
                      </option>
                    );
                  })}
                </select>
              </Field>
            )}
            <Button variant="primary" disabled={working} onClick={() => void run(['mp3'], true)}>{working ? <LoaderCircle className="spin" size={15} /> : <FileAudio size={15} />} Download MP3</Button>
          </div>
        </div>
        {earlier
          ? (
            <Notice tone="warning">
              This is an earlier mix. Files and videos made here describe exactly this version; your current work is not changed.{' '}
              <button type="button" className="cr-link" onClick={() => setCutId(null)}>Back to the newest mix</button>
            </Notice>
          )
          : !current && <Notice tone="warning">This mix does not include your latest changes. Render and mix again in the Script tab to export the current state.</Notice>}
        <audio key={shown.id} controls preload="metadata" src={cutFileUrl(work.id, part.id, shown.id, 'master.wav')} className="cr-export-audio" />
      </section>

      <section className="studio-card">
        <div className="cr-section-head"><div><h2>More from this mix</h2><p>All files describe exactly this mix. A retake makes a new mix; earlier ones stay as they were.</p></div></div>
        <div className="cr-export-grid">
          {EXPORTS.map(([id, name, what]) => (
            <label key={id} className={`cr-export-option ${chosen.includes(id) ? 'on' : ''}`}>
              <input type="checkbox" checked={chosen.includes(id)} onChange={() => setChosen((items) => (items.includes(id) ? items.filter((item) => item !== id) : [...items, id]))} />
              <span><strong>{name}</strong><small>{what}</small></span>
            </label>
          ))}
        </div>
        <div className="cr-row-actions">
          <Field label="MP3 quality"><select value={kbps} onChange={(event) => setKbps(Number(event.target.value))}>{[128, 192, 256, 320].map((value) => <option key={value} value={value}>{value} kbit/s</option>)}</select></Field>
          <Button disabled={working || chosen.length === 0} onClick={() => void run(chosen, false)}><Download size={14} /> Prepare {chosen.length} file{chosen.length === 1 ? '' : 's'}</Button>
          <Button variant="ghost" onClick={() => void act(() => creatorApi.openFolder(work.id, part.id))}><FolderOpen size={14} /> Open the folder</Button>
        </div>
        <FileList work={work} part={part} cut={shown.id} files={files} onDeleted={load} />
      </section>

      <section className="studio-card">
        <div className="cr-section-head"><div><h2>Video</h2><p>A captioned, audio-reactive video of this mix, with the speakers on stage. Drawn by several processes at once; you can keep working meanwhile.</p></div></div>
        <div className="cr-row-actions">
          <Field label="Format">
            <select value={format} onChange={(event) => setFormat(event.target.value)}>
              <option value="landscape">Landscape 16:9</option><option value="short">Short 9:16</option><option value="square">Square 1:1</option>
            </select>
          </Field>
          <Button disabled={videoJob?.status === 'running'} onClick={() => void act(() => creatorApi.exportVideo(work.id, part.id, format, shown.id))}>
            {videoJob?.status === 'running' ? <LoaderCircle className="spin" size={14} /> : <Clapperboard size={14} />} Render video
          </Button>
          {videoJob?.status === 'running' && <Button variant="ghost" onClick={() => void act(() => creatorApi.cancelJob(videoJob.id))}><X size={14} /> Stop</Button>}
        </div>
        {videoJob?.status === 'running' && <p className="studio-hint">{videoJob.message}</p>}
        <VideoLine work={work} part={part} at={shown.at} act={act} />
        {work.characters.some((character) => character.voice?.kind === 'cloned') && <p className="studio-hint">This production uses cloned voices. Keep a visible note when you publish it.</p>}
      </section>

      {exported.length > 0 && (
        <details className="studio-card cr-earlier">
          <summary><strong>Files from earlier mixes</strong> <span>{exported.length} mix{exported.length === 1 ? '' : 'es'} with exports</span></summary>
          {exported.map((cut) => (
            <div key={cut.id} className="cr-earlier-mix">
              <div className="cr-earlier-head">
                <span>{label(cut.id)} · {new Date(cut.at).toLocaleString()} · {formatClock(cut.duration)}</span>
                <button type="button" className="cr-link" onClick={() => setCutId(cut.id === newest.id ? null : cut.id)}>Open this mix</button>
              </div>
              <FileList work={work} part={part} cut={cut.id} files={cut.files} onDeleted={load} />
            </div>
          ))}
        </details>
      )}
    </div>
  );
}

function FileList({ work, part, cut, files, onDeleted }: { work: Work; part: Part; cut: string; files: ExportFile[]; onDeleted?: () => void }) {
  if (files.length === 0) return null;
  const remove = async (file: ExportFile) => {
    if (!window.confirm(`Delete “${file.name}”? The mix, its other files and every version stay.`)) return;
    try {
      await creatorApi.deleteExport(work.id, part.id, cut, file.name);
    } catch { /* already gone */ }
    onDeleted?.();
  };
  return (
    <ul className="cr-files">
      {files.map((file) => (
        <li key={file.name}>
          <a href={cutFileUrl(work.id, part.id, cut, file.name, true)}><Download size={13} /> {file.name}</a>
          <span>{file.kind} · {formatBytes(file.bytes)}</span>
          {onDeleted && <button type="button" className="cr-file-delete" title="Delete this file" aria-label={`Delete ${file.name}`} onClick={() => void remove(file)}><Trash2 size={12} /></button>}
        </li>
      ))}
    </ul>
  );
}

/** The small print in a video: the Studio-wide default, or this work's own line. Saved when the field is left. */
function VideoLine({ work, part, at, act }: { work: Work; part: Part; at: string; act: Act }) {
  const [defaults, setDefaults] = useState<CreatorSettings | null>(null);
  const [defaultLine, setDefaultLine] = useState('');
  const ownSaved = work.settings.disclosure ?? '';
  const [own, setOwn] = useState(ownSaved.trim() !== '');
  const [ownLine, setOwnLine] = useState(ownSaved);
  useEffect(() => {
    creatorApi.settings().then((result) => { setDefaults(result); setDefaultLine(result.settings.video_line); }).catch(() => setDefaults(null));
  }, []);
  useEffect(() => { setOwn(ownSaved.trim() !== ''); setOwnLine(ownSaved); }, [ownSaved]);
  const template = own ? ownLine : defaultLine;
  const saveOwn = (value: string) => { if (value !== ownSaved) void act(() => creatorApi.updateWork(work.id, { settings: { disclosure: value } })); };
  const saveDefault = async () => {
    if (!defaults || defaultLine === defaults.settings.video_line) return;
    const result = await act(() => creatorApi.updateSettings({ video_line: defaultLine }));
    if (result) { setDefaults(result); setDefaultLine(result.settings.video_line); }
  };
  const toggle = (on: boolean) => {
    setOwn(on);
    if (on) {
      const start = ownLine.trim() || defaultLine;
      setOwnLine(start);
      saveOwn(start);
    } else {
      saveOwn('');
    }
  };
  return (
    <div className="cr-video-line">
      <label className="cr-check-row">
        <input type="checkbox" checked={own} onChange={(event) => toggle(event.target.checked)} />
        Own line for this work (instead of the default)
      </label>
      {own
        ? <Field label="Line on screen for this work" className="cr-wide"><input value={ownLine} maxLength={200} onChange={(event) => setOwnLine(event.target.value)} onBlur={() => saveOwn(ownLine.trim())} /></Field>
        : <Field label="Default line for all works" className="cr-wide"><input value={defaultLine} maxLength={200} disabled={!defaults} onChange={(event) => setDefaultLine(event.target.value)} onBlur={() => void saveDefault()} placeholder={defaults?.builtin.video_line} /></Field>}
      <p className="studio-hint">
        Shown as <strong>{videoLinePreview(template || defaults?.builtin.video_line || '', at, work.language, work.title, part.title) || '(nothing)'}</strong>.
        {' '}<code>{'{date}'}</code> is the mix's date, <code>{'{work}'}</code> and <code>{'{part}'}</code> the titles. The file itself always notes that the voices are AI-generated.
      </p>
    </div>
  );
}

// ── versions (ADR-0014) ──────────────────────────────────────────────────

const VERSION_ICONS = { saved: Bookmark, auto: ShieldCheck, export: Download, initial: CopyPlus } as const;

/** The safety net beside the work: undo for the last step, versions for whole states, and per version what differs
 * from now - each difference can be brought back on its own. Restoring never deletes anything. */
function VersionsPanel({ work, partId, busy, stamp, act, notify, onRestored, onUndo, canUndo, undoTitle, onClose }: {
  work: Work; partId: string | null; busy: boolean; stamp: number; act: Act; notify: (message: string) => void; onRestored: () => void;
  onUndo: () => void; canUndo: boolean; undoTitle: string; onClose: () => void;
}) {
  const [view, setView] = useState<HistoryView | null>(null);
  const [name, setName] = useState('');
  const [openId, setOpenId] = useState<string | null>(null);
  const [diff, setDiff] = useState<VersionDiff | null>(null);
  const [unfolded, setUnfolded] = useState<Set<string>>(new Set());
  const load = useCallback(() => creatorApi.history(work.id).then(setView).catch((error: Error) => notify(error.message)), [work.id, notify]);
  useEffect(() => { void load(); }, [load, stamp]);
  useEffect(() => {
    if (!openId) { setDiff(null); return; }
    creatorApi.versionDiff(work.id, openId).then(setDiff).catch((error: Error) => { notify(error.message); setDiff(null); });
  }, [openId, work.id, notify, stamp]);
  const changed = async (operation: () => Promise<HistoryView>) => {
    const result = await act(operation);
    if (result) setView(result);
    return result;
  };
  const restore = async (version: Version, aspects?: string[]) => {
    const result = await act(() => creatorApi.restore(work.id, { version: version.id, ...(aspects ? { aspects } : {}) }));
    if (!result) return;
    notify(restoreMessage(result.report, result.label ?? `Restored “${versionTitle(version)}”`));
    onRestored();
  };
  const save = async () => {
    const result = await changed(() => creatorApi.saveVersion(work.id, { name, part: partId ?? undefined }));
    if (result) { setName(''); notify('Version saved.'); }
  };
  const rows = view ? foldVersions(view.versions) : [];
  return (
    <aside className="cr-versions" aria-label="Versions">
      <div className="cr-versions-head">
        <div><h2>Versions</h2><p>Every change can be undone. Versions keep whole states of this work: the ones you save, and safety points made before big changes. Restoring never deletes anything.</p></div>
        <button type="button" className="cr-icon-button" aria-label="Close" onClick={onClose}><X size={16} /></button>
      </div>
      <div className="cr-versions-save">
        <input value={name} placeholder="Name (optional), e.g. “Before the new narrator”" onChange={(event) => setName(event.target.value)}
          onKeyDown={(event) => { if (event.key === 'Enter') void save(); }} />
        <Button variant="primary" onClick={() => void save()}><Bookmark size={14} /> Save this version</Button>
      </div>
      <div className="cr-version now">
        <div className="cr-version-head">
          <i className="cr-version-kind now"><PenLine size={13} /></i>
          <div>
            <strong>Now</strong>
            <small>{view?.steps.length ? `${view.steps.length} recent change${view.steps.length === 1 ? '' : 's'} · last: ${view.steps[0].label}, ${relativeTime(view.steps[0].until)}` : 'No changes yet'}</small>
          </div>
          <Button variant="ghost" disabled={!canUndo} title={undoTitle} onClick={onUndo}><Undo2 size={13} /> Undo</Button>
        </div>
        {view && view.steps.length > 1 && (
          <details className="cr-details cr-steps">
            <summary>Recent changes</summary>
            <ol>{view.steps.slice(0, 12).map((step) => <li key={step.id}>{step.label}{step.count > 1 ? ` (${step.count}×)` : ''}<span>{relativeTime(step.until)}</span></li>)}</ol>
          </details>
        )}
      </div>
      {!view && <div className="cr-loading"><LoaderCircle className="spin" size={16} /> Loading versions…</div>}
      {view && view.versions.length === 0 && <p className="cr-empty">No versions yet. Your first change keeps the state before it; save one yourself whenever something sounds right.</p>}
      {rows.map((row) => {
        if (row.kind === 'folded' && !unfolded.has(row.versions[0].id)) {
          return (
            <button key={row.versions[0].id} type="button" className="cr-version-folded" onClick={() => setUnfolded((set) => new Set(set).add(row.versions[0].id))}>
              <ShieldCheck size={13} /> {row.versions.length} safety points · {relativeTime(row.versions[row.versions.length - 1].at)} – {relativeTime(row.versions[0].at)}
            </button>
          );
        }
        const versions = row.kind === 'one' ? [row.version] : row.versions;
        return versions.map((version) => (
          <VersionCard key={version.id} version={version} work={work} busy={busy} open={openId === version.id} diff={openId === version.id ? diff : null}
            onToggle={() => setOpenId((id) => (id === version.id ? null : version.id))} onRestore={(aspects) => void restore(version, aspects)}
            onRename={(value) => void changed(() => creatorApi.updateVersion(work.id, version.id, { name: value }))}
            onPin={() => void changed(() => creatorApi.updateVersion(work.id, version.id, { pinned: !version.pinned }))}
            onDelete={() => {
              if (!window.confirm(`Delete the version “${versionTitle(version)}”? Your working state and every other version stay; its mix and files are not deleted now.`)) return;
              void changed(() => creatorApi.deleteVersion(work.id, version.id));
            }} />
        ));
      })}
    </aside>
  );
}

function VersionCard({ version, work, busy, open, diff, onToggle, onRestore, onRename, onPin, onDelete }: {
  version: Version; work: Work; busy: boolean; open: boolean; diff: VersionDiff | null; onToggle: () => void; onRestore: (aspects?: string[]) => void;
  onRename: (name: string) => void; onPin: () => void; onDelete: () => void;
}) {
  const [renaming, setRenaming] = useState(false);
  const Icon = VERSION_ICONS[version.kind] ?? ShieldCheck;
  const mixes = version.mixes.map((mix) => {
    const kinds = [...new Set(mix.files.map((file) => file.kind.toUpperCase()))].join(', ');
    return `${work.parts.length > 1 && mix.part_title ? `${mix.part_title}: ` : ''}mix ${mix.cut.replace('c', '#')}${kinds ? ` · ${kinds}` : ''}${mix.exists ? '' : ' (removed)'}`;
  });
  return (
    <div className={`cr-version ${version.current ? 'current' : ''} ${open ? 'open' : ''}`}>
      <div className="cr-version-head">
        <i className={`cr-version-kind ${version.kind}`}><Icon size={13} /></i>
        <div>
          {renaming
            ? <input className="cr-inline" autoFocus defaultValue={version.name} placeholder="Name this version"
              onBlur={(event) => { setRenaming(false); if (event.target.value.trim() !== version.name) onRename(event.target.value); }}
              onKeyDown={(event) => { if (event.key === 'Enter') (event.target as HTMLInputElement).blur(); if (event.key === 'Escape') setRenaming(false); }} />
            : <strong onDoubleClick={() => setRenaming(true)}>{versionTitle(version)}{version.pinned && <Pin size={11} className="cr-pinned" />}{version.current && <span className="cr-now">= now</span>}</strong>}
          <small>{relativeTime(version.at)} · {VERSION_KINDS[version.kind]}{version.name && version.label !== version.name && version.kind !== 'saved' ? ` · ${version.label}` : ''}</small>
          {mixes.map((line) => <small key={line} className="cr-version-mix">{line}</small>)}
        </div>
      </div>
      <div className="cr-version-actions">
        <Button disabled={busy || version.current} title={busy ? 'Wait until the running job is done' : 'Make this the working state again (your current state is kept as a version)'}
          onClick={() => onRestore()}><Undo2 size={13} /> Restore</Button>
        <Button variant="ghost" onClick={onToggle}>{open ? 'Hide' : 'What differs'}</Button>
        <span className="cr-version-tools">
          <button type="button" className="cr-icon-button" title="Rename" aria-label="Rename" onClick={() => setRenaming(true)}><PenLine size={13} /></button>
          <button type="button" className={`cr-icon-button ${version.pinned ? 'on' : ''}`} title={version.pinned ? 'Unpin (allows deleting)' : 'Pin: protect from deleting'} aria-label="Pin" onClick={onPin}><Pin size={13} /></button>
          <button type="button" className="cr-icon-button" disabled={version.pinned} title={version.pinned ? 'Pinned versions cannot be deleted' : 'Delete this version'} aria-label="Delete version" onClick={onDelete}><Trash2 size={13} /></button>
        </span>
      </div>
      {open && <DiffList diff={diff} busy={busy} onBring={(keys) => onRestore(keys)} />}
    </div>
  );
}

function DiffList({ diff, busy, onBring }: { diff: VersionDiff | null; busy: boolean; onBring: (keys: string[]) => void }) {
  const [showPassages, setShowPassages] = useState<Set<string>>(new Set());
  if (!diff) return <div className="cr-loading"><LoaderCircle className="spin" size={14} /> Comparing…</div>;
  if (diff.same) return <p className="cr-muted cr-diff-empty">Same as your working state.</p>;
  const groups = groupDiff(diff.items);
  const toggle = (part: string) => setShowPassages((set) => {
    const next = new Set(set);
    if (next.has(part)) next.delete(part); else next.add(part);
    return next;
  });
  const row = (item: DiffItem) => (
    <li key={item.key} className="cr-diff-item">
      <div><strong>{item.title}</strong><span><em>then</em> {item.then || '—'} <em>now</em> {item.now || '—'}</span></div>
      <Button variant="ghost" disabled={busy} title="Bring back only this; everything else stays as it is now" onClick={() => onBring([item.key])}>Bring back</Button>
    </li>
  );
  return (
    <div className="cr-diff">
      {groups.cast.length > 0 && <><span className="eyebrow">Cast</span><ul>{groups.cast.map(row)}</ul></>}
      {groups.work.length > 0 && <><span className="eyebrow">Work</span><ul>{groups.work.map(row)}</ul></>}
      {groups.parts.map((group) => (
        <div key={group.part}>
          <span className="eyebrow">{group.title}</span>
          <ul>
            {group.items.map(row)}
            {group.segments.length > 0 && (
              <li className="cr-diff-item">
                <div>
                  <strong>{group.segments.length} passage{group.segments.length === 1 ? '' : 's'} differ</strong>
                  <span>{[...new Set(group.segments.flatMap((item) => item.fields ?? []))].join(', ')}{' '}
                    <button type="button" className="cr-link" onClick={() => toggle(group.part)}>{showPassages.has(group.part) ? 'hide' : 'show'}</button>
                  </span>
                </div>
                <Button variant="ghost" disabled={busy} onClick={() => onBring(group.segments.map((item) => item.key))}>Bring back all</Button>
              </li>
            )}
          </ul>
          {showPassages.has(group.part) && <ul className="cr-diff-passages">{group.segments.map(row)}</ul>}
        </div>
      ))}
      {(diff.kept.parts.length > 0 || diff.kept.characters.length > 0) && (
        <p className="cr-muted">Kept either way: {[...diff.kept.parts, ...diff.kept.characters].join(', ')} (added since).</p>
      )}
    </div>
  );
}

/** A deliberate copy: an independent work from the current state, every take and the current mix included. */
function DuplicateDialog({ open, work, partId, onClose, onDone, notify }: {
  open: boolean; work: Work; partId: string | null; onClose: () => void; onDone: (work: string) => void; notify: (message: string) => void;
}) {
  const noun = partNoun(work.kind);
  const current = work.parts.find((entry) => entry.id === partId);
  const [title, setTitle] = useState('');
  const [only, setOnly] = useState(false);
  const [working, setWorking] = useState(false);
  useEffect(() => { if (open) { setTitle(`${work.title} (copy)`); setOnly(false); } }, [open, work.title]);
  const run = async () => {
    setWorking(true);
    try {
      const result = await creatorApi.duplicateWork(work.id, { title, ...(only && current ? { parts: [current.id] } : {}) });
      notify(`“${result.work.title}” is ready: same cast, every take, the current mix. Change it freely; the original stays as it is.`);
      onDone(result.work_id);
    } catch (error) {
      notify((error as Error).message);
    } finally {
      setWorking(false);
    }
  };
  return (
    <Modal open={open} onOpenChange={(value) => { if (!value) onClose(); }} title={`Duplicate “${work.title}”`}
      description="A new, independent work: the cast, the world, the music, every take and the current mix come along; nothing is rendered again. Recast it, direct it differently, delete either one - the other stays. Its version history starts fresh.">
      <div className="cr-modal-body">
        <Field label="Title of the copy"><input value={title} onChange={(event) => setTitle(event.target.value)} /></Field>
        {work.parts.length > 1 && current && (
          <div className="segmented">
            <button type="button" className={!only ? 'active' : ''} onClick={() => setOnly(false)}>All {work.parts.length} {noun}s</button>
            <button type="button" className={only ? 'active' : ''} onClick={() => setOnly(true)}>Only “{current.title}”</button>
          </div>
        )}
        <p className="studio-hint">Files are shared on disk where Windows allows it (hard links): the copy costs almost no space, and deleting the original never touches it.</p>
        <div className="cr-row-actions">
          <Button variant="primary" disabled={working || !title.trim()} onClick={() => void run()}>{working ? <LoaderCircle className="spin" size={14} /> : <CopyPlus size={14} />} Duplicate</Button>
          <Button variant="ghost" onClick={onClose}>Cancel</Button>
        </div>
      </div>
    </Modal>
  );
}

/** Deleting a work or an episode says exactly what goes and what stays, and keeps exported files unless asked. */
function DeleteDialog({ open, work, part, act, onClose, onDone, notify }: {
  open: boolean; work: Work; part: Part | null; act?: Act; onClose: () => void; onDone: () => void; notify: (message: string) => void;
}) {
  const [inventory, setInventory] = useState<Inventory | null>(null);
  const [exports, setExports] = useState<'keep' | 'delete'>('keep');
  const [forget, setForget] = useState(false);
  const [sure, setSure] = useState(false);
  const [working, setWorking] = useState(false);
  const tell = useRef(notify);
  tell.current = notify;
  useEffect(() => {  // only when the dialog opens: a re-render must not reset the user's choices
    if (!open) return;
    setInventory(null); setExports('keep'); setForget(false); setSure(false);
    creatorApi.inventory(work.id, part?.id).then(setInventory).catch((error: Error) => tell.current(error.message));
  }, [open, work.id, part?.id]);
  const noun = partNoun(work.kind);
  const final = !part || forget;  // nothing keeps a copy: ask once more
  const run = async () => {
    setWorking(true);
    try {
      const result = part
        ? await (act ? act(() => creatorApi.purgePart(work.id, part.id, { exports, versions: forget })) : creatorApi.purgePart(work.id, part.id, { exports, versions: forget }))
        : await creatorApi.purgeWork(work.id, exports);
      if (!result) return;
      const kept = result.kept_exports ? ` Exported files are in ${result.kept_exports}.` : '';
      notify(`${part ? `“${part.title}” was removed` : `“${work.title}” was deleted`}; ${formatBytes(result.freed_bytes)} freed.${kept}`);
      onDone();
    } catch (error) {
      notify((error as Error).message);
    } finally {
      setWorking(false);
    }
  };
  return (
    <Modal open={open} onOpenChange={(value) => { if (!value) onClose(); }} title={part ? `Remove “${part.title}”?` : `Delete “${work.title}”?`}
      description={part ? `The ${noun}'s script, its mixes and its place in this work go. The cast and the other ${noun}s stay.` : 'The whole work goes: every episode, take, mix, version and music file in it. Saved voices stay in Voices.'}>
      <div className="cr-modal-body">
        {!inventory ? <div className="cr-loading"><LoaderCircle className="spin" size={16} /> Counting what is there…</div> : (
          <>
            <ul className="cr-inventory">
              {!part && <li><strong>{inventory.parts.length}</strong> {noun}{inventory.parts.length === 1 ? '' : 's'}</li>}
              <li><strong>{inventory.takes.count}</strong> takes · {formatBytes(inventory.takes.bytes)}{part && !forget && inventory.in_versions ? ` · they stay while versions hold this ${noun}` : ''}</li>
              <li><strong>{inventory.mixes.count}</strong> mix{inventory.mixes.count === 1 ? '' : 'es'} · {formatBytes(inventory.mixes.bytes)}</li>
              {!part && <li><strong>{inventory.versions}</strong> version{inventory.versions === 1 ? '' : 's'}{inventory.music?.count ? ` · ${inventory.music.count} music track${inventory.music.count === 1 ? '' : 's'}` : ''}</li>}
              <li><strong>{inventory.exports.length}</strong> exported file{inventory.exports.length === 1 ? '' : 's'}{inventory.exports.length ? ` · ${formatBytes(inventory.exports_bytes)}` : ''}</li>
            </ul>
            {inventory.exports.length > 0 && (
              <Field label="Exported files" hint={inventory.exports.slice(0, 4).map((file) => file.name).join(', ') + (inventory.exports.length > 4 ? ` and ${inventory.exports.length - 4} more` : '')}>
                <div className="segmented">
                  <button type="button" className={exports === 'keep' ? 'active' : ''} onClick={() => setExports('keep')}>Keep them (moved to a folder)</button>
                  <button type="button" className={exports === 'delete' ? 'active' : ''} onClick={() => setExports('delete')}>Delete them too</button>
                </div>
              </Field>
            )}
            {part && inventory.in_versions && (
              <label className="cr-check-option">
                <input type="checkbox" checked={forget} onChange={(event) => setForget(event.target.checked)} />
                <span>Also remove it from saved versions and the undo history. Frees its takes ({formatBytes(inventory.takes.bytes)}); it can no longer be brought back.</span>
              </label>
            )}
            {part && !forget && <p className="studio-hint">A safety version keeps the script and its takes: Versions → What differs → Bring back.</p>}
            {final && (
              <label className="cr-check-option danger">
                <input type="checkbox" checked={sure} onChange={(event) => setSure(event.target.checked)} />
                <span>I understand that this cannot be undone.</span>
              </label>
            )}
          </>
        )}
        <div className="cr-row-actions">
          <Button variant="danger" disabled={working || !inventory || (final && !sure)} onClick={() => void run()}>
            {working ? <LoaderCircle className="spin" size={14} /> : <Trash2 size={14} />} {part ? `Remove this ${noun}` : 'Delete for good'}
          </Button>
          <Button variant="ghost" onClick={onClose}>Cancel</Button>
        </div>
      </div>
    </Modal>
  );
}
