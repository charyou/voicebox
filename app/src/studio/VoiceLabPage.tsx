import {
  ArrowRight,
  AudioLines,
  Check,
  CircleDot,
  Dices,
  Dna,
  Ear,
  GitBranch,
  Heart,
  LoaderCircle,
  MessageSquareText,
  Pin,
  Play,
  Plus,
  RefreshCw,
  Save,
  Scale,
  Shuffle,
  SlidersHorizontal,
  Sparkles,
  ThumbsDown,
  Trash2,
  TriangleAlert,
  Wand2,
} from 'lucide-react';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { audioUrl, labStore, studioApi, studioFeatureAvailability, voiceDesignSupported } from './api';
import type { AssistStatus, VoiceboxServerCapabilities } from './api';
import { Button, Field, Modal, Notice, Pill } from './components';
import { deliveryPresets } from './delivery';
import { shortlistExperiment } from './research';
import type { MethodEvidence } from './research';
import type { Generation, ModelStatus, Profile, SpeakerSpaceStatus, VoiceAnalysis } from './types';
import { defaultDesignLine, referenceFit, suggestVoiceName, transcriptVerdict, wordErrorRate } from './voiceDesign';
import { estimateSeconds } from './voiceIdeas';
import {
  allTakes,
  buildCastingPrompt,
  buildDirectorPrompt,
  buildMoveRequests,
  emptySession,
  findTake,
  LAB_METHODS,
  lineage,
  localPlan,
  MATURITY_LABEL,
  methodAvailable,
  parseCasting,
  parseDirectorPlan,
  randomSeed,
  recipeSummary,
  takeCode,
  titleFromIdea,
  WISH_CHIPS,
} from './voiceLab';
import type { LabCapabilities, LabMethodId, LabMove, LabRound, LabSession, LabTake } from './voiceLab';
import './lab.css';

const LANGUAGES = ['de', 'en', 'fr', 'es', 'it', 'pt', 'zh', 'ja', 'ko', 'ru'];
const PENDING = new Set(['loading_model', 'generating']);
const SESSION_KEY = 'voicebox-studio-lab-session';
const IDEA_PLACEHOLDER = 'e.g. An older Bavarian science storyteller with dry humour — slow, warm, a little gravel, explains black holes like a craftsman explains his workshop.';

type Props = {
  profiles: Profile[];
  models: ModelStatus[] | null;
  capabilities: VoiceboxServerCapabilities | null;
  notify: (message: string) => void;
  refresh: () => Promise<void>;
};

type Plan = { understanding: string; moves: LabMove[]; script: string | null; useScript: boolean; source: string; wish: string };

function roundId(): string {
  return `r-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 6)}`;
}

function MaturityBadge({ method }: { method: LabMethodId }) {
  const info = LAB_METHODS[method];
  if (!info) return null;
  return <span className={`maturity ${info.maturity}`} title={info.research}>{MATURITY_LABEL[info.maturity]}</span>;
}

function EvidenceLine({ evidence }: { evidence?: MethodEvidence }) {
  if (!evidence || !evidence.judgments) return <small className="vl-evidence none">No listening evidence yet</small>;
  return <small className="vl-evidence">Listening: {evidence.judgments} judgements · {evidence.positive} positive · {evidence.negative} negative</small>;
}

export function VoiceLabPage({ profiles, models, capabilities, notify, refresh }: Props) {
  const available = studioFeatureAvailability(capabilities);
  const caps: LabCapabilities = useMemo(() => ({
    recipes: available.speakerRecipes,
    hybrid: available.hybridEngine && Boolean(models?.some((model) => model.model_name === 'qwen-hybrid-1.7B' && model.downloaded)),
    designer: voiceDesignSupported(capabilities, models),
  }), [available.speakerRecipes, available.hybridEngine, capabilities, models]);

  const [sessions, setSessions] = useState<Array<{ id: string; title: string; updated_at?: string; takes: number }>>([]);
  const [session, setSession] = useState<LabSession | null>(null);
  const [storeError, setStoreError] = useState<string | null>(null);
  const [generations, setGenerations] = useState<Record<string, Generation>>({});
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [assist, setAssist] = useState<AssistStatus | null>(null);
  const [evidence, setEvidence] = useState<Record<string, MethodEvidence>>({});
  const [space, setSpace] = useState<SpeakerSpaceStatus | null>(null);
  const [analysis, setAnalysis] = useState<Record<string, VoiceAnalysis | { error: string }>>({});
  const [wish, setWish] = useState('');
  const [plan, setPlan] = useState<Plan | null>(null);
  const [busy, setBusy] = useState<null | 'cast' | 'plan' | 'render' | 'space'>(null);
  const [idea, setIdea] = useState('');
  const [language, setLanguage] = useState('de');
  const [castCount, setCastCount] = useState(4);
  const [variation, setVariation] = useState<'close' | 'distinct' | 'wild'>('distinct');
  const [castEngine, setCastEngine] = useState<'describe' | 'hybrid-design' | 'discover'>('describe');
  const [keeping, setKeeping] = useState<LabTake | null>(null);
  const [reactions, setReactions] = useState<Record<string, Record<string, string | number>>>({});
  const saveChain = useRef<Promise<unknown>>(Promise.resolve());
  // Latest session snapshot and server revision, read by the serialised save
  // chain (state updaters stay pure; saves never run inside them).
  const sessionRef = useRef<LabSession | null>(null);
  const revisionRef = useRef<number | undefined>(undefined);
  useEffect(() => { sessionRef.current = session; }, [session]);

  const chatgpt = Boolean(assist?.chatgpt.signed_in);

  // ── loading ────────────────────────────────────────────────────────────
  const loadSessions = useCallback(async () => {
    try {
      setSessions((await labStore.sessions()).sessions);
      setStoreError(null);
    } catch (error) {
      setStoreError(error instanceof Error ? error.message : 'The Lab store is unavailable.');
    }
  }, []);

  const openSession = useCallback(async (id: string) => {
    try {
      const loaded = await labStore.session(id);
      revisionRef.current = loaded.revision;
      sessionRef.current = loaded;
      setSession(loaded);
      setSelectedId(null);
      setPlan(null);
      try { localStorage.setItem(SESSION_KEY, id); } catch { /* preference only */ }
    } catch (error) {
      notify(error instanceof Error ? error.message : 'Session could not be opened.');
    }
  }, [notify]);

  useEffect(() => {
    void loadSessions();
    studioApi.assistStatus().then(setAssist).catch(() => setAssist(null));
    labStore.evidence().then((result) => setEvidence(result.methods)).catch(() => undefined);
    let stored: string | null = null;
    try { stored = localStorage.getItem(SESSION_KEY); } catch { /* ignore */ }
    if (stored) void openSession(stored);
  }, [loadSessions, openSession]);

  useEffect(() => {
    if (!available.speakerRecipes) return;
    studioApi.speakerSpace().then(setSpace).catch(() => setSpace(null));
  }, [available.speakerRecipes]);

  const takes = useMemo(() => (session ? allTakes(session) : []), [session]);
  const anyPending = takes.some((take) => !generations[take.generation_id] || PENDING.has(generations[take.generation_id].status));

  const loadGenerations = useCallback(async () => {
    if (!session?.draft_profile_id) return;
    try {
      const page = await studioApi.profileHistory(session.draft_profile_id, 100);
      setGenerations((current) => {
        const next = { ...current };
        for (const item of page.items) next[item.id] = item;
        return next;
      });
    } catch { /* offline: keep last known */ }
  }, [session?.draft_profile_id]);

  useEffect(() => { void loadGenerations(); }, [loadGenerations]);
  useEffect(() => {
    if (!anyPending) return;
    const timer = window.setInterval(() => void loadGenerations(), 1600);
    return () => window.clearInterval(timer);
  }, [anyPending, loadGenerations]);

  // ── persistence (serialised; the store guards revisions) ──────────────
  const persist = useCallback((next: LabSession) => {
    sessionRef.current = next;
    setSession(next);
    saveChain.current = saveChain.current.then(async () => {
      try {
        const saved = await labStore.saveSession({ ...next, revision: revisionRef.current ?? next.revision });
        revisionRef.current = saved.revision;
        setSession((current) => (current && current.id === saved.id ? { ...current, revision: saved.revision, updated_at: saved.updated_at, created_at: saved.created_at } : current));
      } catch (error) {
        notify(error instanceof Error ? `Session not saved: ${error.message}` : 'Session not saved.');
        try {
          const reloaded = await labStore.session(next.id);
          revisionRef.current = reloaded.revision;
          sessionRef.current = reloaded;
          setSession(reloaded);
        } catch { /* keep local */ }
      }
    });
    return saveChain.current;
  }, [notify]);

  const update = useCallback((mutate: (current: LabSession) => LabSession) => {
    const current = sessionRef.current;
    if (!current) return;
    void persist(mutate(current));
  }, [persist]);

  // ── feedback into Research (product use = research evidence) ──────────
  const react = useCallback(async (take: LabTake, events: Array<{ kind: 'rating' | 'flag' | 'comment'; criterion?: string; value?: string | number; comment?: string }>) => {
    if (!session) return;
    await saveChain.current; // the synthetic experiment needs the saved round
    try {
      await labStore.feedback(`lab-${session.id}`, events.map((event) => ({
        ...event, take_id: take.generation_id,
        ...(event.kind === 'rating' ? { trial_id: `t-${take.generation_id}` } : {}),
        context: { method: take.method, session: session.id },
      })));
      setReactions((current) => ({
        ...current,
        [take.generation_id]: { ...(current[take.generation_id] || {}), ...Object.fromEntries(events.map((event) => [event.criterion || String(event.value), event.value ?? 1])) },
      }));
    } catch (error) {
      notify(error instanceof Error ? error.message : 'Reaction not saved.');
    }
  }, [notify, session]);

  // ── rendering ───────────────────────────────────────────────────────────
  const ensureDraft = useCallback(async (current: LabSession): Promise<LabSession> => {
    if (current.draft_profile_id && profiles.some((profile) => profile.id === current.draft_profile_id)) return current;
    if (current.draft_profile_id) return current; // profile list may lag behind a fresh draft
    const draft = await studioApi.createDesignDraft(
      `Voice Lab · ${titleFromIdea(current.idea || current.title).slice(0, 50)} · ${Math.floor(Math.random() * 9000 + 1000)}`,
      current.language,
      (current.idea || current.title || 'A new voice').slice(0, 2000),
    );
    return { ...current, draft_profile_id: draft.id };
  }, [profiles]);

  const render = useCallback(async (base: LabSession, moves: LabMove[], round: Omit<LabRound, 'id' | 'at' | 'takes'>, parent: LabTake | null) => {
    setBusy('render');
    try {
      const withDraft = await ensureDraft(base);
      const requests = buildMoveRequests(moves, {
        draftProfileId: withDraft.draft_profile_id!,
        script: withDraft.script,
        language: withDraft.language,
        parent,
        parentBrief: parent?.instruct || withDraft.idea,
      }, (id) => findTake(withDraft, id));
      if (!requests.length) { notify('Nothing to render: check the moves (descriptions, deliveries, selected take).'); return; }
      const newTakes: LabTake[] = [];
      for (const request of requests) {
        const response = await studioApi.labTakes({ engine: request.engine, items: request.items, seed: randomSeed() });
        response.generations.forEach((generation, index) => {
          newTakes.push({ ...request.meta[index], generation_id: generation.id });
          setGenerations((current) => ({ ...current, [generation.id]: generation }));
        });
      }
      const next: LabSession = {
        ...withDraft,
        rounds: [{ ...round, id: roundId(), at: new Date().toISOString(), takes: newTakes }, ...withDraft.rounds],
      };
      await persist(next);
      void loadSessions();
      notify(`Rendering ${newTakes.length} take${newTakes.length === 1 ? '' : 's'}…`);
      await refresh();
    } catch (error) {
      notify(error instanceof Error ? error.message : 'Rendering failed to start.');
    } finally {
      setBusy(null);
    }
  }, [ensureDraft, loadSessions, notify, persist, refresh]);

  // ── start: cast candidates ──────────────────────────────────────────────
  const startCast = async () => {
    const cleanIdea = idea.trim();
    if (!cleanIdea && castEngine !== 'discover') return notify('Describe the voice you imagine first.');
    setBusy('cast');
    try {
      let script = defaultDesignLine(language);
      let moves: LabMove[] = [];
      let source = 'manual';
      let title = titleFromIdea(cleanIdea || 'Discovered voices');
      if (castEngine === 'discover') {
        moves = Array.from({ length: castCount }, (_, index) => ({
          method: 'discover' as const, label: `New voice ${index + 1}`, enabled: true,
          sample: { seed: randomSeed(), spread: index < 3 ? 1 : 1.6 },
        }));
        source = 'speaker space';
      } else {
        const guide = (await studioApi.engineGuide('qwen3-tts-voice-design')) || '';
        const request = { idea: cleanIdea, language, count: castCount, variation, guide };
        let casting = null;
        try {
          const prompt = buildCastingPrompt(request);
          const result = await studioApi.assistComplete({ system: prompt.system, input: prompt.prompt, purpose: 'voice-lab-casting', maxTokens: 1800 });
          casting = parseCasting(result.text, request);
          source = result.provider === 'chatgpt' ? `ChatGPT${result.model ? ` (${result.model})` : ''}` : 'local Qwen3';
        } catch { /* fall back below */ }
        if (!casting) {
          const ideas = await studioApi.voiceIdeas({ idea: cleanIdea, language, count: castCount, variation, expressiveness: 'balanced', styles: [], target: 'both' }, 'auto');
          casting = { title, script: ideas.ideas[0]?.script || script, candidates: ideas.ideas.map((item) => ({ label: item.title, brief: item.instruct, concept: item.concept })) };
          source = ideas.provider === 'library' ? 'curated idea library (no assistant)' : ideas.provider;
        }
        script = casting.script;
        title = casting.title || title;
        moves = casting.candidates.map((candidate) => ({
          method: castEngine, label: candidate.label, brief: candidate.brief, why: candidate.concept, enabled: true,
        }));
      }
      const fresh: LabSession = { ...emptySession(cleanIdea, language, script), title, scripts: [{ text: script, source, at: new Date().toISOString() }] };
      revisionRef.current = undefined;
      sessionRef.current = fresh;
      setSession(fresh);
      try { localStorage.setItem(SESSION_KEY, fresh.id); } catch { /* ignore */ }
      await render(fresh, moves, { kind: 'cast', source, understanding: castEngine === 'discover' ? 'New speakers drawn from the speaker space.' : `Cast by ${source}.` }, null);
    } catch (error) {
      notify(error instanceof Error ? error.message : 'Casting failed.');
    } finally {
      setBusy(null);
    }
  };

  // ── wishes: director plan ─────────────────────────────────────────────
  const selected = session ? findTake(session, selectedId) : null;

  const askDirector = async (wishText = wish) => {
    if (!session) return;
    const cleanWish = wishText.trim();
    if (!cleanWish) return notify('Say what should change.');
    setBusy('plan');
    try {
      const [designGuide, deliveryGuide] = await Promise.all([
        studioApi.engineGuide('qwen3-tts-voice-design'),
        studioApi.engineGuide('qwen3-tts-custom-voice-delivery'),
      ]);
      let parsed: ReturnType<typeof parseDirectorPlan> | null = null;
      let source = 'simple planner';
      try {
        const prompt = buildDirectorPrompt({
          idea: session.idea, language: session.language, wish: cleanWish, script: session.script, parent: selected, caps,
          evidence, designGuide: designGuide || undefined, deliveryGuide: deliveryGuide || undefined,
        });
        const result = await studioApi.assistComplete({ system: prompt.system, input: prompt.prompt, purpose: 'voice-lab-director', maxTokens: 1600 });
        parsed = parseDirectorPlan(result.text, caps, Boolean(selected));
        source = result.provider === 'chatgpt' ? `ChatGPT${result.model ? ` (${result.model})` : ''}` : 'local Qwen3';
        if (!parsed.moves.length) parsed = null;
      } catch { /* fall back */ }
      if (!parsed) {
        const fallback = localPlan(cleanWish, selected, caps);
        parsed = { ...fallback, script: null };
        source = 'simple planner';
      }
      setPlan({ ...parsed, useScript: Boolean(parsed.script), source, wish: cleanWish });
    } finally {
      setBusy(null);
    }
  };

  const manualMove = (method: LabMethodId) => {
    if (!session) return;
    const parentBrief = selected?.instruct || session.idea;
    const presets = deliveryPresets(true).filter((item) => ['warm', 'excited', 'ironic'].includes(item.id));
    const moves: LabMove[] = method === 'direct' || method === 'hybrid-direct'
      ? presets.map((item) => ({ method, label: item.label, delivery: item.instruct, enabled: true }))
      : method === 'nudge'
        ? [{ method, label: 'Younger', moves: { age: -1 }, enabled: true }, { method, label: 'Older', moves: { age: 1 }, enabled: true }]
        : method === 'discover'
          ? [1, 1, 1.6].map((spread, index) => ({ method, label: `New voice ${index + 1}`, sample: { seed: randomSeed(), spread }, enabled: true }))
          : method === 'blend'
            ? [{ method, label: 'Blend 50/50', blendWith: session.shortlist.find((id) => id !== selected?.generation_id) || allTakes(session).find((take) => take.generation_id !== selected?.generation_id)?.generation_id, blendWeight: 0.5, enabled: true }]
            : method === 'anchored'
              ? [{ method, label: 'Same person, but…', brief: `The same voice, but …. ${parentBrief}`.slice(0, 1500), enabled: true }]
              : method === 'variations'
                ? [1, 2, 3].map((index) => ({ method, label: `Same brief · take ${index}`, brief: parentBrief, enabled: true, why: 'VoiceDesign casts a new person per take; edit the brief for directed variety.' }))
                : [{ method, label: LAB_METHODS[method].label, brief: parentBrief, enabled: true }];
    setPlan({ understanding: `Manual: ${LAB_METHODS[method].verb}. Edit the moves, then render.`, moves, script: null, useScript: false, source: 'manual', wish: LAB_METHODS[method].verb });
  };

  const renderPlan = async () => {
    if (!session || !plan) return;
    const base = plan.useScript && plan.script
      ? { ...session, script: plan.script, scripts: [...session.scripts, { text: plan.script, source: plan.source, at: new Date().toISOString() }] }
      : session;
    const kinds = new Set(plan.moves.filter((move) => move.enabled).map((move) => move.method));
    await render(base, plan.moves, {
      kind: kinds.size === 1 ? [...kinds][0] : 'mixed', wish: plan.wish, understanding: plan.understanding, source: plan.source,
    }, selected);
    setPlan(null);
    setWish('');
  };

  const learnSpace = async () => {
    setBusy('space');
    try {
      setSpace(await studioApi.rebuildSpeakerSpace());
      notify('Speaker space learned from your voices.');
    } catch (error) {
      notify(error instanceof Error ? error.message : 'Speaker space could not be learned.');
    } finally {
      setBusy(null);
    }
  };

  const analyze = useCallback(async (take: LabTake) => {
    if (!available.voiceAnalysis || analysis[take.generation_id]) return;
    try {
      const result = await studioApi.voiceAnalysis(take.generation_id);
      setAnalysis((current) => ({ ...current, [take.generation_id]: result }));
    } catch (error) {
      setAnalysis((current) => ({ ...current, [take.generation_id]: { error: error instanceof Error ? error.message : 'Analysis failed' } }));
    }
  }, [analysis, available.voiceAnalysis]);

  useEffect(() => {
    if (selected && generations[selected.generation_id]?.status === 'completed') void analyze(selected);
  }, [analyze, generations, selected]);

  const compareShortlist = async () => {
    if (!session || session.shortlist.length < 2) return notify('Pin at least two takes to compare them blind.');
    try {
      const manifest = shortlistExperiment(session, session.shortlist, (id) => takeCode(session, id));
      await labStore.createExperiment(manifest);
      window.location.hash = `/research?experiment=${encodeURIComponent(manifest.id)}`;
    } catch (error) {
      notify(error instanceof Error ? error.message : 'Comparison could not be created.');
    }
  };

  const togglePin = (take: LabTake) => {
    update((current) => ({
      ...current,
      shortlist: current.shortlist.includes(take.generation_id)
        ? current.shortlist.filter((id) => id !== take.generation_id)
        : [...current.shortlist, take.generation_id].slice(-6),
    }));
  };

  const deleteSession = async (id: string) => {
    if (!window.confirm('Remove this Voice Lab session from the list? Its takes stay in History; saved voices are not affected.')) return;
    try {
      await labStore.deleteSession(id);
      if (session?.id === id) { setSession(null); try { localStorage.removeItem(SESSION_KEY); } catch { /* ignore */ } }
      await loadSessions();
    } catch (error) {
      notify(error instanceof Error ? error.message : 'Could not remove the session.');
    }
  };

  // ── views ───────────────────────────────────────────────────────────────
  if (!capabilities) {
    return <Notice tone="warning">Connect to a Voicebox server to use the Voice Lab.</Notice>;
  }
  if (!available.tensorBatch) {
    return <Notice tone="warning">The Voice Lab needs a Voicebox server with tensor batches (Voicebox enhanced).</Notice>;
  }

  const code = (id: string) => (session ? takeCode(session, id) : '?');

  return (
    <div className="voice-lab">
      <header className="vl-header">
        <div className="vl-title">
          <span className="eyebrow"><Dna size={12} /> Voice Lab · Designer Beta</span>
          {session ? (
            <input className="vl-title-input" value={session.title} maxLength={160} aria-label="Session title"
              onChange={(event) => setSession({ ...session, title: event.target.value })}
              onBlur={() => session && void persist(session)} />
          ) : <h1>Grow a voice, take by take.</h1>}
          {session?.idea && <p className="vl-idea">{session.idea}</p>}
        </div>
        <div className="vl-status">
          <span className={`vl-chip ${chatgpt ? 'ok' : 'warn'}`} title={chatgpt ? 'Plans and casting by ChatGPT' : 'Without ChatGPT the Lab uses a simple keyword planner and the curated idea library.'}>
            <Sparkles size={12} /> {chatgpt ? 'ChatGPT director' : 'Simple planner (connect ChatGPT in Design)'}
          </span>
          {available.speakerRecipes && (
            <span className={`vl-chip ${space?.available ? 'ok' : 'warn'}`} title={space?.available ? `Axes: ${space.axes.join(', ') || 'none'} · learned ${space.built_at || ''}` : space?.last_error || 'Not learned yet'}>
              <CircleDot size={12} /> {space?.available ? `Speaker space · ${space.vectors} voices` : 'Speaker space not learned'}
              <button type="button" onClick={learnSpace} disabled={busy === 'space'} aria-label="Learn speaker space">{busy === 'space' ? <LoaderCircle className="spin" size={11} /> : <RefreshCw size={11} />}</button>
            </span>
          )}
          {available.hybridEngine && <span className={`vl-chip ${caps.hybrid ? 'ok' : ''}`} title="Merged CustomVoice/VoiceDesign engine (needs both checkpoints)"><Shuffle size={12} /> Hybrid {caps.hybrid ? 'ready' : 'needs CustomVoice + VoiceDesign'}</span>}
          {session && <Button variant="ghost" onClick={() => { setSession(null); setSelectedId(null); setPlan(null); }}><Plus size={14} /> New voice</Button>}
        </div>
      </header>

      {storeError && <Notice tone="warning">{storeError}</Notice>}

      {!session ? (
        <div className="vl-start">
          <section className="studio-card vl-cast">
            <h2><Wand2 size={18} /> What voice do you imagine?</h2>
            <p className="muted-copy">Say it in your own words. The director writes model-ready briefs and one audition script; you hear {castCount} candidates and grow the one you like.</p>
            <textarea className="vl-idea-input" value={idea} onChange={(event) => setIdea(event.target.value)} placeholder={IDEA_PLACEHOLDER} maxLength={1500} />
            <div className="vl-cast-controls">
              <div className="segmented" role="radiogroup" aria-label="Start method">
                <button type="button" className={castEngine === 'describe' ? 'active' : ''} onClick={() => setCastEngine('describe')}>Describe <MaturityBadge method="describe" /></button>
                {caps.hybrid && <button type="button" className={castEngine === 'hybrid-design' ? 'active' : ''} onClick={() => setCastEngine('hybrid-design')}>Hybrid <MaturityBadge method="hybrid-design" /></button>}
                {caps.recipes && <button type="button" className={castEngine === 'discover' ? 'active' : ''} onClick={() => setCastEngine('discover')}>Discover <MaturityBadge method="discover" /></button>}
              </div>
              <div className="segmented" role="radiogroup" aria-label="How different">
                {(['close', 'distinct', 'wild'] as const).map((value) => <button key={value} type="button" className={variation === value ? 'active' : ''} onClick={() => setVariation(value)}>{value === 'close' ? 'Similar' : value === 'distinct' ? 'Distinct' : 'Wild'}</button>)}
              </div>
              <div className="segmented" aria-label="Candidates">{[2, 3, 4].map((value) => <button key={value} type="button" className={castCount === value ? 'active' : ''} onClick={() => setCastCount(value)}>{value}</button>)}</div>
              <select value={language} onChange={(event) => setLanguage(event.target.value)} aria-label="Language">{LANGUAGES.map((code_) => <option key={code_} value={code_}>{code_}</option>)}</select>
            </div>
            <p className="vl-method-note">{LAB_METHODS[castEngine].description}</p>
            <Button variant="primary" className="vl-cast-button" onClick={startCast} disabled={busy !== null || (castEngine === 'describe' && !caps.designer)}>
              {busy ? <LoaderCircle className="spin" size={17} /> : <Sparkles size={17} />} {castEngine === 'discover' ? `Discover ${castCount} voices` : `Cast ${castCount} candidates`}
            </Button>
            {castEngine === 'discover' && !space?.available && <small className="vl-warning">The speaker space is learned automatically on first use (CPU, a few seconds).</small>}
          </section>
          <section className="vl-sessions">
            <span className="eyebrow">Recent sessions</span>
            {sessions.length ? sessions.map((item) => (
              <div key={item.id} className="vl-session-row">
                <button type="button" onClick={() => void openSession(item.id)}><strong>{item.title}</strong><span>{item.takes} takes · {item.updated_at ? new Date(item.updated_at).toLocaleString() : ''}</span></button>
                <button type="button" className="icon-button" aria-label={`Remove ${item.title}`} onClick={() => void deleteSession(item.id)}><Trash2 size={13} /></button>
              </div>
            )) : <p className="empty-copy">Your sessions appear here. Takes stay in History; sessions keep how each voice came about.</p>}
            <div className="vl-methods-overview">
              <span className="eyebrow">Methods in the Lab</span>
              {Object.values(LAB_METHODS).map((method) => (
                <div key={method.id} className="vl-method-row" title={method.research}>
                  <strong>{method.label}</strong><MaturityBadge method={method.id} />
                  <EvidenceLine evidence={evidence[method.id]} />
                </div>
              ))}
            </div>
          </section>
        </div>
      ) : (
        <div className="vl-workspace">
          <aside className="vl-director">
            <section className="studio-card vl-wish">
              <span className="eyebrow">{selected ? `Refine ${code(selected.generation_id)}` : 'Select a take to refine it'}</span>
              <textarea value={wish} onChange={(event) => setWish(event.target.value)} rows={3} maxLength={600}
                placeholder={selected ? '„Etwas jünger, aber genauso trocken“ · „weniger Dialekt“ · „diesen Sprecher mit anderer Delivery“' : 'Pick a take on the stage first'}
                disabled={!selected} onKeyDown={(event) => { if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) void askDirector(); }} />
              <div className="vl-wish-chips">
                {WISH_CHIPS.map((chip) => <button key={chip.label} type="button" disabled={!selected || busy !== null} onClick={() => { setWish(chip.wish); void askDirector(chip.wish); }}>{chip.label}</button>)}
              </div>
              <Button variant="primary" onClick={() => void askDirector()} disabled={!selected || !wish.trim() || busy !== null}>
                {busy === 'plan' ? <LoaderCircle className="spin" size={15} /> : <Wand2 size={15} />} {chatgpt ? 'Ask the director' : 'Plan (simple)'}
              </Button>
              <div className="vl-palette">
                <span className="eyebrow"><SlidersHorizontal size={11} /> Or pick a method</span>
                <div>
                  {(['variations', 'redescribe', 'anchored', 'nudge', 'direct', 'blend', 'discover', 'hybrid-direct'] as LabMethodId[]).map((id) => {
                    const state = methodAvailable(LAB_METHODS[id], caps, Boolean(selected));
                    return <button key={id} type="button" disabled={!state.ok || busy !== null} title={state.reason || LAB_METHODS[id].description} onClick={() => manualMove(id)}>{LAB_METHODS[id].label}<MaturityBadge method={id} /></button>;
                  })}
                </div>
              </div>
            </section>

            {plan && <PlanEditor plan={plan} setPlan={setPlan} session={session} selected={selected} onRender={renderPlan} busy={busy === 'render'} evidence={evidence} code={code} />}

            <section className="studio-card vl-script">
              <span className="eyebrow">Audition script · every take speaks it</span>
              <textarea rows={5} value={session.script} onChange={(event) => setSession({ ...session, script: event.target.value })}
                onBlur={() => persist({ ...session, scripts: session.scripts[session.scripts.length - 1]?.text === session.script ? session.scripts : [...session.scripts, { text: session.script, source: 'edited', at: new Date().toISOString() }] })} />
              <small>≈ {Math.round(estimateSeconds(session.script, session.language, selected?.instruct || session.idea))} s · keep 20–30 s so a take can become a saved voice · {session.scripts.length} version{session.scripts.length === 1 ? '' : 's'} kept</small>
            </section>
          </aside>

          <section className="vl-stage">
            {session.rounds.length === 0 && <div className="empty-result"><Sparkles size={30} /><strong>No takes yet</strong></div>}
            {session.rounds.map((round, roundIndex) => (
              <div key={round.id} className="vl-round">
                <div className="vl-round-head">
                  <span className="vl-round-letter">{String.fromCharCode(65 + ((session.rounds.length - 1 - roundIndex) % 26))}</span>
                  <div>
                    <strong>{round.wish ? `“${round.wish}”` : round.kind === 'cast' ? 'Casting' : LAB_METHODS[round.kind as LabMethodId]?.verb || 'Round'}</strong>
                    <span>{round.understanding || round.source}{round.source && round.understanding ? ` · ${round.source}` : ''}</span>
                  </div>
                  <time>{new Date(round.at).toLocaleTimeString()}</time>
                </div>
                <div className="vl-take-grid">
                  {round.takes.map((take) => (
                    <TakeCard key={take.generation_id} take={take} generation={generations[take.generation_id]} code={code(take.generation_id)}
                      parentCode={take.parent_ids.map(code).join(' + ')} selected={selectedId === take.generation_id}
                      pinned={session.shortlist.includes(take.generation_id)} kept={session.kept.some((item) => item.generation_id === take.generation_id)}
                      reactions={reactions[take.generation_id] || {}}
                      onSelect={() => setSelectedId(take.generation_id)} onPin={() => togglePin(take)}
                      onReact={(events) => void react(take, events)} />
                  ))}
                </div>
              </div>
            ))}
          </section>

          <aside className="vl-inspector">
            {selected ? (
              <Inspector take={selected} generation={generations[selected.generation_id]} session={session} code={code}
                analysis={analysis[selected.generation_id]} evidence={evidence[selected.method]}
                onKeep={() => setKeeping(selected)} onPin={() => togglePin(selected)} pinned={session.shortlist.includes(selected.generation_id)}
                onReact={(events) => void react(selected, events)} onSelect={setSelectedId} />
            ) : <div className="vl-inspector-empty"><Ear size={26} /><p>Select a take to see how it was made, check it automatically and keep it as a voice.</p></div>}
            <div className="studio-card vl-shortlist">
              <span className="eyebrow"><Pin size={11} /> Shortlist · {session.shortlist.length}/6</span>
              <div>{session.shortlist.map((id) => <button key={id} type="button" onClick={() => setSelectedId(id)}>{code(id)}</button>)}</div>
              <Button variant="ghost" onClick={() => void compareShortlist()} disabled={session.shortlist.length < 2}><Scale size={14} /> Compare blind in Research</Button>
            </div>
          </aside>
        </div>
      )}

      <KeepDialog take={keeping} session={session} profiles={profiles} onClose={() => setKeeping(null)} notify={notify}
        onKept={async (take, profile) => {
          update((current) => ({ ...current, kept: [...current.kept, { generation_id: take.generation_id, profile_id: profile.id, name: profile.name }] }));
          await refresh();
        }} />
    </div>
  );
}

function TakeCard({ take, generation, code, parentCode, selected, pinned, kept, reactions, onSelect, onPin, onReact }: {
  take: LabTake; generation?: Generation; code: string; parentCode: string; selected: boolean; pinned: boolean; kept: boolean;
  reactions: Record<string, string | number>;
  onSelect: () => void; onPin: () => void;
  onReact: (events: Array<{ kind: 'rating' | 'flag'; criterion?: string; value?: string | number }>) => void;
}) {
  const status = generation?.status || 'generating';
  const pending = PENDING.has(status);
  const method = LAB_METHODS[take.method];
  return (
    <article className={`vl-take ${selected ? 'selected' : ''} ${status}`} onClick={onSelect}>
      <div className="vl-take-head">
        <span className="vl-code">{code}</span>
        <div><strong>{take.label}</strong><span>{method?.label}{parentCode ? ` · from ${parentCode}` : ''}</span></div>
        <MaturityBadge method={take.method} />
      </div>
      {status === 'completed' && <audio controls preload="none" src={audioUrl(take.generation_id)} onClick={(event) => event.stopPropagation()} />}
      {pending && <div className="vl-take-pending"><LoaderCircle className="spin" size={14} /> {status === 'loading_model' ? `Loading ${method?.engine === 'qwen_hybrid' ? 'Hybrid' : method?.engine === 'qwen_custom_voice' ? 'CustomVoice' : 'VoiceDesign'}…` : 'Rendering…'}<i /></div>}
      {status === 'failed' && <p className="vl-take-error"><TriangleAlert size={13} /> {generation?.error || 'Failed'}</p>}
      {status === 'completed' && (
        <div className="vl-take-actions" onClick={(event) => event.stopPropagation()}>
          <button type="button" className={reactions.favorite ? 'on' : ''} title="Love it (also recorded as research evidence)" onClick={() => onReact([{ kind: 'flag', value: 'favorite' }, { kind: 'rating', criterion: 'fit', value: 5 }])}><Heart size={13} /></button>
          <button type="button" className={reactions.reject ? 'on' : ''} title="Not it" onClick={() => onReact([{ kind: 'flag', value: 'reject' }, { kind: 'rating', criterion: 'fit', value: 1 }])}><ThumbsDown size={13} /></button>
          {take.identity_of && <span className="vl-same">Same person?
            {([['Yes', 5], ['Partly', 3], ['No', 1]] as const).map(([label, value]) => (
              <button key={label} type="button" className={reactions.identity === value ? 'on' : ''} onClick={() => onReact([{ kind: 'rating', criterion: 'identity', value }])}>{label}</button>
            ))}
          </span>}
          <button type="button" className={`pin ${pinned ? 'on' : ''}`} title="Shortlist" onClick={onPin}><Pin size={13} /></button>
          {kept && <Pill tone="success">kept</Pill>}
          {generation?.duration ? <small>{generation.duration.toFixed(1)} s</small> : null}
        </div>
      )}
    </article>
  );
}

function PlanEditor({ plan, setPlan, session, selected, onRender, busy, evidence, code }: {
  plan: Plan; setPlan: (plan: Plan | null) => void; session: LabSession; selected: LabTake | null;
  onRender: () => void; busy: boolean; evidence: Record<string, MethodEvidence>; code: (id: string) => string;
}) {
  const setMove = (index: number, patch: Partial<LabMove>) => setPlan({ ...plan, moves: plan.moves.map((move, position) => position === index ? { ...move, ...patch } : move) });
  const enabled = plan.moves.filter((move) => move.enabled).length;
  const others = allTakes(session).filter((take) => take.generation_id !== selected?.generation_id);
  return (
    <section className="studio-card vl-plan">
      <div className="vl-plan-head"><span className="eyebrow"><GitBranch size={11} /> Plan · {plan.source}</span><button type="button" className="icon-button" aria-label="Discard plan" onClick={() => setPlan(null)}>×</button></div>
      {plan.understanding && <p className="vl-understanding">{plan.understanding}</p>}
      {plan.moves.map((move, index) => {
        const method = LAB_METHODS[move.method];
        return (
          <div key={`${move.method}-${index}`} className={`vl-move ${move.enabled ? '' : 'off'}`}>
            <label className="vl-move-head">
              <input type="checkbox" checked={move.enabled} onChange={(event) => setMove(index, { enabled: event.target.checked })} />
              <input className="vl-move-label" value={move.label} onChange={(event) => setMove(index, { label: event.target.value })} />
              <span className="vl-move-method">{method.label}</span><MaturityBadge method={move.method} />
            </label>
            {move.why && <small className="vl-move-why">{move.why}</small>}
            {move.brief !== undefined && <textarea rows={3} value={move.brief} onChange={(event) => setMove(index, { brief: event.target.value })} aria-label="Voice description (English)" />}
            {(move.method === 'direct' || move.method === 'hybrid-direct' || move.delivery !== undefined) && move.method !== 'anchored' && move.brief === undefined && (
              <textarea rows={2} value={move.delivery || ''} placeholder="Delivery direction (English), optional for Nudge" onChange={(event) => setMove(index, { delivery: event.target.value })} aria-label="Delivery direction" />
            )}
            {move.method === 'nudge' && <div className="vl-sliders">
              {(['age', 'gender'] as const).map((axis) => (
                <label key={axis}><span>{axis === 'age' ? 'Age' : 'Gender'} <b>{(move.moves?.[axis] ?? 0) > 0 ? '+' : ''}{(move.moves?.[axis] ?? 0).toFixed(1)}</b></span>
                  <input type="range" min={-2} max={2} step={0.1} value={move.moves?.[axis] ?? 0} onChange={(event) => setMove(index, { moves: { ...move.moves, [axis]: Number(event.target.value) } })} />
                  <small>{axis === 'age' ? 'younger ← → older' : 'male ← → female'}</small>
                </label>
              ))}
            </div>}
            {move.method === 'blend' && <div className="vl-blend">
              <select value={move.blendWith || ''} onChange={(event) => setMove(index, { blendWith: event.target.value })} aria-label="Blend with">
                <option value="">Blend with…</option>
                {others.map((take) => <option key={take.generation_id} value={take.generation_id}>{code(take.generation_id)} · {take.label}</option>)}
              </select>
              <label><span>{Math.round((1 - (move.blendWeight ?? 0.5)) * 100)}% {selected ? code(selected.generation_id) : ''} · {Math.round((move.blendWeight ?? 0.5) * 100)}% other</span>
                <input type="range" min={0.1} max={0.9} step={0.05} value={move.blendWeight ?? 0.5} onChange={(event) => setMove(index, { blendWeight: Number(event.target.value) })} /></label>
            </div>}
            {move.method === 'discover' && move.sample && <div className="vl-blend">
              <label><span>Spread {move.sample.spread ?? 1}σ</span><input type="range" min={0.5} max={2.5} step={0.1} value={move.sample.spread ?? 1} onChange={(event) => setMove(index, { sample: { ...move.sample!, spread: Number(event.target.value) } })} /></label>
              <select value={move.sample.gender || ''} onChange={(event) => setMove(index, { sample: { ...move.sample!, gender: (event.target.value || undefined) as 'f' | 'm' | undefined } })} aria-label="Gender side">
                <option value="">any gender</option><option value="f">female side</option><option value="m">male side</option>
              </select>
              <button type="button" className="icon-button" aria-label="New seed" onClick={() => setMove(index, { sample: { ...move.sample!, seed: randomSeed() } })}><Dices size={13} /></button>
            </div>}
            <EvidenceLine evidence={evidence[move.method]} />
          </div>
        );
      })}
      {plan.script && <label className="vl-plan-script"><input type="checkbox" checked={plan.useScript} onChange={(event) => setPlan({ ...plan, useScript: event.target.checked })} /> Use the director’s new script<em>“{plan.script.slice(0, 160)}{plan.script.length > 160 ? '…' : ''}”</em></label>}
      <Button variant="primary" onClick={onRender} disabled={busy || !enabled}>{busy ? <LoaderCircle className="spin" size={15} /> : <Play size={15} />} Render {enabled} take{enabled === 1 ? '' : 's'}</Button>
      <small className="vl-plan-hint">Different engines render one after another; the first take of an engine may load its model (≈30 s).</small>
    </section>
  );
}

function Inspector({ take, generation, session, code, analysis, evidence, onKeep, onPin, pinned, onReact, onSelect }: {
  take: LabTake; generation?: Generation; session: LabSession; code: (id: string) => string;
  analysis?: VoiceAnalysis | { error: string }; evidence?: MethodEvidence;
  onKeep: () => void; onPin: () => void; pinned: boolean;
  onReact: (events: Array<{ kind: 'comment' | 'flag'; value?: string; comment?: string }>) => void;
  onSelect: (id: string) => void;
}) {
  const [note, setNote] = useState('');
  const method = LAB_METHODS[take.method];
  const chain = lineage(session, take.generation_id);
  const fit = referenceFit(generation?.duration);
  const result = analysis && !('error' in analysis) ? analysis : null;
  return (
    <div className="studio-card vl-inspect">
      <div className="vl-inspect-head"><span className="vl-code big">{code(take.generation_id)}</span><div><strong>{take.label}</strong><span>{method.verb}</span></div><MaturityBadge method={take.method} /></div>
      {generation?.status === 'completed' && <audio controls preload="metadata" src={audioUrl(take.generation_id)} />}
      <div className="vl-lineage">{chain.map((item, index) => (
        <span key={item.generation_id}>{index > 0 && <ArrowRight size={11} />}<button type="button" className={item.generation_id === take.generation_id ? 'current' : ''} onClick={() => onSelect(item.generation_id)}>{code(item.generation_id)}</button></span>
      ))}</div>
      <dl className="vl-facts">
        <dt>Method</dt><dd>{method.description}</dd>
        {take.instruct && <><dt>{method.engine === 'qwen_custom_voice' ? 'Delivery' : 'Description'}</dt><dd className="vl-brief">{take.instruct}</dd></>}
        <dt>Voice recipe</dt><dd>{recipeSummary(take.recipe, code)}</dd>
        <dt>Engine</dt><dd>{method.engine.replace('qwen_', 'Qwen ').replace('_', ' ')}{generation?.duration ? ` · ${generation.duration.toFixed(1)} s` : ''}</dd>
        <dt>Research</dt><dd>{method.research}<br /><EvidenceLine evidence={evidence} /></dd>
      </dl>
      {result && <div className="vl-analysis">
        <span className="eyebrow">Automated check · estimate</span>
        {result.gender && <p className={result.gender.flip_suspected ? 'warn' : ''}>
          {result.gender.flip_suspected ? <TriangleAlert size={13} /> : <Check size={13} />}
          Sounds {result.gender.side === 'f' ? 'female' : 'male'}{result.gender.confidence === 'low' ? ' (uncertain)' : ''}
          {result.gender.described ? ` · described ${result.gender.described === 'f' ? 'female' : 'male'}` : ''}{result.gender.flip_suspected ? ' — possible gender flip' : ''}
        </p>}
        {result.identity?.map((item) => <p key={item.to}><AudioLines size={13} /> Identity vs {item.to.startsWith('generation:') ? code(item.to.slice(11)) : item.label}: <b>{item.similarity.toFixed(2)}</b> {item.similarity > 0.6 ? '(likely same voice)' : item.similarity > 0.35 ? '(related)' : '(different)'}</p>)}
        {!result.space?.available && <small>Learn the speaker space for gender and identity estimates.</small>}
      </div>}
      {analysis && 'error' in analysis && <small className="vl-warning">{analysis.error}</small>}
      {generation?.status === 'completed' && fit !== 'good' && <small className="vl-warning">{fit === 'too-long' ? 'Longer than 30 s: shorten the script before keeping.' : fit === 'too-short' ? 'Too short to become a voice.' : 'Usable, but 20–30 s make the best reference.'}</small>}
      <div className="vl-inspect-actions">
        <Button variant="primary" onClick={onKeep} disabled={generation?.status !== 'completed' || fit === 'too-short' || fit === 'too-long'}><Save size={14} /> Keep as voice</Button>
        <Button variant="ghost" onClick={onPin}><Pin size={14} /> {pinned ? 'Unpin' : 'Shortlist'}</Button>
      </div>
      <div className="vl-note">
        <MessageSquareText size={13} />
        <input value={note} maxLength={600} onChange={(event) => setNote(event.target.value)} placeholder="Note for research (“metallic at 0:08”)" />
        <button type="button" disabled={!note.trim()} onClick={() => { onReact([{ kind: 'comment', comment: note.trim() }]); setNote(''); }}>Save</button>
      </div>
      <div className="vl-flags">
        <button type="button" onClick={() => onReact([{ kind: 'flag', value: 'interesting' }])}>✦ Interesting for research</button>
        <button type="button" onClick={() => onReact([{ kind: 'flag', value: 'problem' }])}>⚠ Problem take</button>
      </div>
    </div>
  );
}

function KeepDialog({ take, session, profiles, onClose, onKept, notify }: {
  take: LabTake | null; session: LabSession | null; profiles: Profile[]; onClose: () => void;
  onKept: (take: LabTake, profile: Profile) => Promise<void>; notify: (message: string) => void;
}) {
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [check, setCheck] = useState<{ status: 'idle' | 'checking' | 'done' | 'error'; wer?: number; heard?: string; message?: string }>({ status: 'idle' });
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState<Profile | null>(null);
  const profilesRef = useRef(profiles);
  profilesRef.current = profiles;
  const takeId = take?.generation_id;

  useEffect(() => {
    if (!take || !session) return;
    setSaved(null);
    setName(suggestVoiceName(take.instruct || session.idea || session.title, profilesRef.current.map((profile) => profile.name)));
    setDescription(`${session.title}${take.instruct ? ` — ${take.instruct}` : ''}`.slice(0, 500));
    setCheck({ status: 'checking' });
    studioApi.transcribeGeneration(take.generation_id, session.language).then((result) => {
      setCheck({ status: 'done', wer: wordErrorRate(take.text, result.text), heard: result.text });
    }).catch((error: unknown) => setCheck({ status: 'error', message: error instanceof Error ? error.message : 'Check failed' }));
    // Only a different take restarts the check (profiles refresh every few seconds).
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [takeId]);

  if (!take || !session) return null;
  const verdict = check.status === 'done' ? transcriptVerdict(check.wer || 0) : null;
  const keep = async () => {
    setSaving(true);
    try {
      const profile = await studioApi.saveTakeAsVoice({ generationId: take.generation_id, name: name.trim(), description: description.trim(), language: session.language });
      setSaved(profile);
      await onKept(take, profile);
      notify(`“${profile.name}” is saved and ready in Create, Batch, Podcast and MCP.`);
    } catch (error) {
      notify(error instanceof Error ? error.message : 'The voice could not be saved.');
    } finally {
      setSaving(false);
    }
  };
  return (
    <Modal open={Boolean(take)} onOpenChange={(open) => { if (!open) onClose(); }} title={saved ? `“${saved.name}” is ready` : 'Keep this voice'}
      description={saved ? 'A regular voice now: faithful in Create/Batch/Podcast, directable with “Directed”. Its Voice Lab lineage and recipe are kept as provenance.' : 'The exact audio and script become the reference of a reusable voice.'}>
      {!saved ? <div className="keep-form">
        <audio controls preload="none" src={audioUrl(take.generation_id)} />
        <Field label="Voice name"><input value={name} maxLength={100} onChange={(event) => setName(event.target.value)} autoFocus /></Field>
        <Field label="Description"><textarea rows={3} value={description} maxLength={500} onChange={(event) => setDescription(event.target.value)} /></Field>
        <div className={`take-verify ${check.status === 'done' ? verdict : check.status}`}>
          {check.status === 'checking' && <><LoaderCircle className="spin" size={14} /> Checking that every word of the script is spoken…</>}
          {check.status === 'done' && verdict === 'match' && <><Check size={14} /> Speaks the script as written — a clean reference.</>}
          {check.status === 'done' && verdict === 'minor' && <><Check size={14} /> Small recognition differences ({Math.round((check.wer || 0) * 100)} %). Usually fine.</>}
          {check.status === 'done' && verdict === 'mismatch' && <span>Words seem to differ ({Math.round((check.wer || 0) * 100)} %). Heard: “{check.heard}”. A mismatching transcript weakens the voice.</span>}
          {check.status === 'error' && <span>Could not verify ({check.message}). You can still save.</span>}
        </div>
        <div className="form-actions"><Button variant="primary" onClick={keep} disabled={saving || !name.trim()}>{saving ? <LoaderCircle className="spin" size={15} /> : <Heart size={15} />} {verdict === 'mismatch' ? 'Save anyway' : 'Save voice'}</Button></div>
      </div> : <div className="form-actions">
        <Button variant="primary" onClick={() => { localStorage.setItem('voicebox-studio-create-voice-id', JSON.stringify(saved.id)); window.location.hash = '/create'; }}><ArrowRight size={15} /> Use in Create</Button>
        <Button onClick={onClose}>Back to the Lab</Button>
      </div>}
    </Modal>
  );
}
