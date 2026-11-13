import {
  ArrowRight,
  AudioWaveform,
  Check,
  Download,
  Heart,
  LoaderCircle,
  Play,
  Plus,
  RefreshCw,
  RotateCcw,
  Sparkles,
  Trash2,
  Undo2,
  WandSparkles,
} from 'lucide-react';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { audioUrl, studioApi, studioFeatureAvailability, voiceDesignSupported } from './api';
import type { AssistProvider, AssistStatus, VoiceboxResearchMode, VoiceboxServerCapabilities } from './api';
import { Button, Disclosure, Field, Modal, Notice, SectionTitle } from './components';
import type { Generation, ModelStatus, Profile } from './types';
import {
  briefHasPhrase,
  defaultDesignLine,
  draftName,
  groupDesignRounds,
  isDesignDraft,
  MAX_BRIEF_CHARS,
  MAX_DESIGN_LINE_CHARS,
  referenceFit,
  referenceFitMessage,
  suggestVoiceName,
  takeLabel,
  toggleTrait,
  traitGroups,
  transcriptVerdict,
  wordErrorRate,
  VOICE_DESIGN_MODEL,
  voiceDesignModel,
} from './voiceDesign';
import type { TranscriptVerdict } from './voiceDesign';

const LANGUAGES = ['de', 'en', 'fr', 'es', 'it', 'pt', 'zh', 'ja', 'ko', 'ru'];
const PENDING = new Set(['loading_model', 'generating']);

function usePersistent<T>(key: string, initial: T): [T, (value: T) => void] {
  const [value, setValue] = useState<T>(() => {
    try {
      const stored = localStorage.getItem(key);
      return stored ? (JSON.parse(stored) as T) : initial;
    } catch {
      return initial;
    }
  });
  const update = useCallback((next: T) => {
    setValue(next);
    try { localStorage.setItem(key, JSON.stringify(next)); } catch { /* storage is a convenience */ }
  }, [key]);
  return [value, update];
}

function randomSeed(): number {
  return Math.floor(Math.random() * 2_000_000_000);
}

function formatSeconds(value?: number | null): string {
  return value == null ? '—' : `${value.toFixed(1)} s`;
}

type Props = {
  profiles: Profile[];
  models: ModelStatus[] | null;
  capabilities: VoiceboxServerCapabilities | null;
  notify: (message: string) => void;
  refresh: () => Promise<void>;
  refreshModels: () => Promise<void>;
};

function TakeCard({ take, index, onKeep }: { take: Generation; index: number; onKeep: (take: Generation) => void }) {
  const pending = PENDING.has(take.status);
  const fit = referenceFit(take.duration);
  const fallbacks = (take.runtime_events || []).filter((event) => event.toLowerCase().includes('fallback'));
  return (
    <article className={`take-card ${take.status}`}>
      <div className="take-head">
        <span className="take-letter">{takeLabel(index)}</span>
        <div>
          <strong>Take {takeLabel(index)}</strong>
          <span>{take.status === 'completed' ? formatSeconds(take.duration) : take.status === 'failed' ? 'Failed' : take.status === 'loading_model' ? 'Loading VoiceDesign…' : 'Designing…'}</span>
        </div>
        {pending && <LoaderCircle className="spin" size={16} />}
      </div>
      {take.status === 'completed' && <audio controls preload="none" src={audioUrl(take.id)} />}
      {pending && <div className="take-progress"><i /></div>}
      {take.error && <p className="take-error">{take.error}</p>}
      {take.status === 'completed' && fit !== 'good' && <p className={`take-fit ${fit}`}>{referenceFitMessage(fit)}</p>}
      {fallbacks.length > 0 && <p className="take-fit long">Accelerated path fell back to safe mode for this take.</p>}
      {take.status === 'completed' && (
        <Button variant="primary" className="take-keep" disabled={fit === 'too-short' || fit === 'too-long'} onClick={() => onKeep(take)}>
          <Heart size={15} /> Keep this voice
        </Button>
      )}
    </article>
  );
}

export function DesignPage({ profiles, models, capabilities, notify, refresh, refreshModels }: Props) {
  const available = studioFeatureAvailability(capabilities);
  const supported = voiceDesignSupported(capabilities, models);
  const model = voiceDesignModel(models);
  const [brief, setBrief] = usePersistent('voicebox-studio-design-brief', '');
  const [language, setLanguage] = usePersistent('voicebox-studio-design-language', 'de');
  const [line, setLine] = usePersistent('voicebox-studio-design-line', defaultDesignLine('de'));
  const [count, setCount] = usePersistent('voicebox-studio-design-count', 3);
  // Graph B4 is the measured default for design takes (LEARNINGS L-2026-11-01/03,
  // ADR-0003); designTakes() falls back to upstream if the server lacks it.
  const [mode, setMode] = usePersistent<VoiceboxResearchMode>('voicebox-studio-design-mode-v2', 'graph');
  const [draftId, setDraftId] = usePersistent<string | null>('voicebox-studio-design-draft', null);
  const [takes, setTakes] = useState<Generation[]>([]);
  const [pending, setPending] = useState(false);
  const [refining, setRefining] = useState(false);
  const [previousBrief, setPreviousBrief] = useState<string | null>(null);
  const [keeping, setKeeping] = useState<Generation | null>(null);
  const [saveName, setSaveName] = useState('');
  const [saveDescription, setSaveDescription] = useState('');
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState<Profile | null>(null);
  const [tryText, setTryText] = useState('');
  const [tryGeneration, setTryGeneration] = useState<Generation | null>(null);
  const lineTouched = useRef(false);
  const [verification, setVerification] = useState<{
    takeId: string | null; status: 'idle' | 'checking' | 'done' | 'error';
    wer?: number; heard?: string; verdict?: TranscriptVerdict; message?: string;
  }>({ takeId: null, status: 'idle' });
  const [assist, setAssist] = useState<AssistStatus | null>(null);
  const [assistProvider, setAssistProvider] = usePersistent<AssistProvider>('voicebox-studio-assist-provider', 'auto');
  const [lastAssist, setLastAssist] = useState<string | null>(null);

  const loadAssist = useCallback(async () => {
    try { setAssist(await studioApi.assistStatus()); } catch { setAssist(null); }
  }, []);
  useEffect(() => { void loadAssist(); }, [loadAssist]);
  useEffect(() => {
    if (!assist?.chatgpt.sign_in_pending) return;
    const timer = window.setInterval(() => void loadAssist(), 2000);
    return () => window.clearInterval(timer);
  }, [assist?.chatgpt.sign_in_pending, loadAssist]);
  const chatgptConnected = Boolean(assist?.chatgpt.signed_in);
  const effectiveProvider: 'chatgpt' | 'local' = assistProvider === 'local' || !chatgptConnected ? 'local' : 'chatgpt';

  const connectChatGPT = async () => {
    try {
      const result = await studioApi.assistSignIn();
      if (!result.opened) window.open(result.authorize_url, '_blank', 'noopener');
      notify('Finish signing in to ChatGPT in your browser. Studio connects automatically.');
      await loadAssist();
    } catch (error) {
      notify(error instanceof Error ? error.message : 'ChatGPT sign-in could not start.');
    }
  };

  const draft = profiles.find((profile) => profile.id === draftId && isDesignDraft(profile)) || null;
  const drafts = useMemo(() => profiles.filter(isDesignDraft).slice(0, 8), [profiles]);
  const rounds = useMemo(() => groupDesignRounds(takes), [takes]);
  const anyPending = takes.some((take) => PENDING.has(take.status));

  // Forget a stored draft only when the server no longer has it. A draft created
  // moments ago is not in the parent's profile list until its next refresh.
  const createdDrafts = useRef(new Set<string>());
  useEffect(() => {
    if (!draftId || !profiles.length) return;
    if (profiles.some((profile) => profile.id === draftId)) {
      createdDrafts.current.delete(draftId);
    } else if (!createdDrafts.current.has(draftId)) {
      setDraftId(null);
    }
  }, [draftId, profiles, setDraftId]);

  const loadTakes = useCallback(async () => {
    if (!draftId) { setTakes([]); return; }
    try {
      setTakes((await studioApi.profileHistory(draftId)).items);
    } catch { /* offline: keep the last known takes */ }
  }, [draftId]);

  useEffect(() => { void loadTakes(); }, [loadTakes]);
  useEffect(() => {
    if (!anyPending) return;
    const timer = window.setInterval(() => void loadTakes(), 1500);
    return () => window.clearInterval(timer);
  }, [anyPending, loadTakes]);
  useEffect(() => {
    if (!tryGeneration || !PENDING.has(tryGeneration.status)) return;
    const timer = window.setInterval(() => {
      studioApi.generation(tryGeneration.id).then(setTryGeneration).catch(() => undefined);
    }, 1500);
    return () => window.clearInterval(timer);
  }, [tryGeneration]);

  const changeLanguage = (next: string) => {
    if (!lineTouched.current || line.trim() === defaultDesignLine(language)) setLine(defaultDesignLine(next));
    setLanguage(next);
  };

  const refine = async () => {
    if (!brief.trim()) return notify('Write a few words about the voice first.');
    setRefining(true);
    try {
      const refined = await studioApi.refineBrief(brief, language, effectiveProvider === 'local' ? 'local' : 'auto');
      setPreviousBrief(brief);
      setBrief(refined.text);
      setLastAssist(refined.provider === 'chatgpt' ? `Polished by ChatGPT${refined.model ? ` (${refined.model})` : ''}` : 'Polished by the local Qwen3 model');
      notify(refined.provider === 'chatgpt' ? 'Description polished with ChatGPT.' : 'Description polished locally. Nothing left this computer.');
    } catch (error) {
      notify(error instanceof Error ? error.message : 'The description could not be polished.');
      void loadAssist();
    } finally {
      setRefining(false);
    }
  };

  const design = async () => {
    const cleanBrief = brief.trim();
    const cleanLine = line.trim();
    if (!cleanBrief) return notify('Describe the voice you want first.');
    if (!cleanLine) return notify('Add a short test line for the voice to speak.');
    if (cleanLine.length > MAX_DESIGN_LINE_CHARS) return notify(`Keep the test line under ${MAX_DESIGN_LINE_CHARS} characters so it can become a reference.`);
    setPending(true);
    try {
      let target = draft;
      if (!target) {
        target = await studioApi.createDesignDraft(draftName(cleanBrief, profiles.map((profile) => profile.name)), language, cleanBrief);
        createdDrafts.current.add(target.id);
        setDraftId(target.id);
      } else if ((target.design_prompt || '') !== cleanBrief || target.language !== language) {
        target = await studioApi.updateDesignBrief(target, cleanBrief, language);
      }
      const response = await studioApi.designTakes({
        profileId: target.id, text: cleanLine, language, brief: cleanBrief, count, seed: randomSeed(), mode,
      });
      setTakes((current) => [...response.generations, ...current.filter((item) => !response.generations.some((next) => next.id === item.id))]);
      notify(model?.loaded ? `Designing ${count} voices…` : `Loading VoiceDesign, then designing ${count} voices…`);
      await refresh();
    } catch (error) {
      notify(error instanceof Error ? error.message : 'Voice design failed to start.');
    } finally {
      setPending(false);
    }
  };

  const openKeep = (take: Generation) => {
    setKeeping(take);
    setSaved(null);
    setTryGeneration(null);
    setVerification({ takeId: take.id, status: 'checking' });
    studioApi.transcribeGeneration(take.id, take.language).then((result) => {
      if (!result?.text) throw new Error('The speech recognizer is still loading. Try again in a moment.');
      const wer = wordErrorRate(take.text, result.text);
      setVerification((current) => current.takeId === take.id
        ? { takeId: take.id, status: 'done', wer, heard: result.text, verdict: transcriptVerdict(wer) }
        : current);
    }).catch((error: unknown) => {
      setVerification((current) => current.takeId === take.id
        ? { takeId: take.id, status: 'error', message: error instanceof Error ? error.message : 'Verification failed.' }
        : current);
    });
    setSaveName(suggestVoiceName(take.instruct || brief, profiles.map((profile) => profile.name)));
    setSaveDescription((take.instruct || brief).slice(0, 500));
    setTryText(language === 'de'
      ? 'Und genau so klinge ich jetzt mit jedem neuen Text – egal ob Podcast, Hörbuch oder kurze Ansage.'
      : 'And this is how I sound with any new text now – a podcast, an audiobook, or a short announcement.');
  };

  const keep = async () => {
    if (!keeping || !saveName.trim()) return;
    setSaving(true);
    try {
      const profile = await studioApi.saveTakeAsVoice({
        generationId: keeping.id, name: saveName.trim(), description: saveDescription.trim(), language: keeping.language,
      });
      setSaved(profile);
      notify(`“${profile.name}” is saved and ready everywhere.`);
      await refresh();
    } catch (error) {
      notify(error instanceof Error ? error.message : 'The voice could not be saved.');
    } finally {
      setSaving(false);
    }
  };

  const trySaved = async () => {
    if (!saved || !tryText.trim()) return;
    try {
      const generation = await studioApi.generate({
        profile_id: saved.id, text: tryText.trim(), language: saved.language, seed: randomSeed(),
        optimization_mode: 'upstream', max_chunk_chars: 800, crossfade_ms: 50, normalize: true, engine: 'qwen',
      });
      setTryGeneration(generation);
      await refresh();
    } catch (error) {
      notify(error instanceof Error ? error.message : 'Could not generate with the saved voice.');
    }
  };

  const useInCreate = (profile: Profile) => {
    localStorage.setItem('voicebox-studio-create-voice-id', JSON.stringify(profile.id));
    window.location.hash = '/create';
  };

  const startNew = () => {
    setDraftId(null);
    setTakes([]);
    setBrief('');
    setPreviousBrief(null);
  };

  const openDraft = (profile: Profile) => {
    setDraftId(profile.id);
    setBrief(profile.design_prompt || '');
    setLanguage(profile.language || 'de');
    setPreviousBrief(null);
  };

  const discardDraft = async (profile: Profile) => {
    if (!window.confirm(`Delete the draft “${profile.name}” and its ${profile.generation_count || 0} takes from History? Saved voices keep their own copy and are not affected.`)) return;
    try {
      // /history caps limit at 100; delete page by page until none remain.
      for (let page = 0; page < 100; page += 1) {
        const batch = (await studioApi.profileHistory(profile.id, 100)).items;
        if (!batch.length) break;
        for (const take of batch) await studioApi.deleteGeneration(take.id);
      }
      await studioApi.deleteProfile(profile.id);
      if (profile.id === draftId) startNew();
      await refresh();
    } catch (error) {
      notify(error instanceof Error ? error.message : 'Draft could not be deleted.');
    }
  };

  const download = async () => {
    try {
      await studioApi.downloadModel(VOICE_DESIGN_MODEL);
      notify('VoiceDesign download started (about 4.3 GB).');
      await refreshModels();
    } catch (error) {
      notify(error instanceof Error ? error.message : 'Download could not start.');
    }
  };

  if (!supported) {
    return (
      <section>
        <SectionTitle eyebrow="Voice design" title="Describe a voice into existence" />
        <Notice tone="warning">
          {capabilities ? 'This Voicebox server does not provide the Qwen VoiceDesign engine. Connect a server that lists “Qwen VoiceDesign” in its models to design voices.' : 'Connect to a Voicebox server to design voices.'}
        </Notice>
      </section>
    );
  }

  const modelState = !model ? 'unknown' : model.loaded ? 'loaded' : model.downloading ? 'downloading' : model.downloaded ? 'installed' : 'missing';
  const lineFitHint = `${line.length}/${MAX_DESIGN_LINE_CHARS} · this exact line becomes the saved voice's reference`;

  return (
    <div className="design-page">
      <SectionTitle
        eyebrow="Voice design"
        title="Describe a voice. Keep the one you love."
        description="Describe a voice in your own words, compare a few takes, and keep the best one as a reusable voice for Create, Batch, Podcast and MCP."
        action={draft ? <Button variant="ghost" onClick={startNew}><Plus size={15} /> New design</Button> : undefined}
      />
      <div className="design-grid">
        <section className="studio-card design-brief">
          <div className="design-step"><i>1</i><div><h2>Describe</h2><p>Who should be speaking? Mention age, character, pace and accent.</p></div></div>
          <Field label="Voice description" hint={`${brief.length}/${MAX_BRIEF_CHARS} · English descriptions work best; the voice still speaks your chosen language`}>
            <textarea
              className="design-brief-input"
              value={brief}
              maxLength={MAX_BRIEF_CHARS}
              onChange={(event) => { setBrief(event.target.value); setPreviousBrief(null); }}
              placeholder="e.g. A warm, curious male narrator in his forties, native German speaker, calm pace, slightly husky."
            />
          </Field>
          <div className="trait-groups" aria-label="Add traits">
            {traitGroups(language).map((group) => (
              <div className="trait-group" key={group.label}>
                <span>{group.label}</span>
                <div>{group.options.map((option) => {
                  const active = briefHasPhrase(brief, option.phrase);
                  return (
                    <button key={option.phrase} type="button" className={`trait-chip ${active ? 'active' : ''}`} aria-pressed={active} onClick={() => setBrief(toggleTrait(brief, option.phrase, group.exclusive ? group.options.map((item) => item.phrase) : []))}>
                      {active && <Check size={12} />}{option.label}
                    </button>
                  );
                })}</div>
              </div>
            ))}
          </div>
          <div className="design-refine">
            <Button variant="ghost" onClick={refine} disabled={refining || !brief.trim()}>
              {refining ? <LoaderCircle className="spin" size={15} /> : <WandSparkles size={15} />}
              {effectiveProvider === 'chatgpt' ? 'Polish with ChatGPT' : 'Polish with local AI'}
            </Button>
            {previousBrief !== null && <Button variant="ghost" onClick={() => { setBrief(previousBrief); setPreviousBrief(null); }}><Undo2 size={15} /> Undo</Button>}
            {assist && !chatgptConnected && (
              <Button variant="ghost" onClick={connectChatGPT} disabled={assist.chatgpt.sign_in_pending}>
                {assist.chatgpt.sign_in_pending ? <LoaderCircle className="spin" size={15} /> : <Sparkles size={15} />}
                {assist.chatgpt.sign_in_pending ? 'Waiting for ChatGPT sign-in…' : 'Connect ChatGPT'}
              </Button>
            )}
            {chatgptConnected && (
              <select className="assist-provider" value={assistProvider === 'local' ? 'local' : 'auto'} onChange={(event) => setAssistProvider(event.target.value as AssistProvider)} aria-label="Assistant">
                <option value="auto">ChatGPT{assist?.chatgpt.email ? ` · ${assist.chatgpt.email}` : ''}</option>
                <option value="local">Local Qwen3 (GPU)</option>
              </select>
            )}
            <small>
              {lastAssist ? `${lastAssist}. ` : ''}
              {effectiveProvider === 'chatgpt'
                ? 'Only the description text is sent to ChatGPT, billed to your ChatGPT plan. Audio never leaves this computer.'
                : 'Runs on this computer\'s small Qwen3 model and briefly shares the GPU. Connect ChatGPT for better descriptions.'}
            </small>
            {assist?.chatgpt.last_error && !chatgptConnected && <small className="assist-error">{assist.chatgpt.last_error}</small>}
          </div>

          <div className="design-step"><i>2</i><div><h2>Listen</h2><p>Each take is a different person matching your description.</p></div></div>
          <div className="control-grid two">
            <Field label="Language">
              <select value={language} onChange={(event) => changeLanguage(event.target.value)}>
                {LANGUAGES.map((code) => <option key={code} value={code}>{code}</option>)}
              </select>
            </Field>
            <Field label="Takes per round">
              <div className="segmented">
                {[2, 3, 4].map((value) => <button type="button" key={value} className={count === value ? 'active' : ''} onClick={() => setCount(value)}>{value}</button>)}
              </div>
            </Field>
          </div>
          <Field label="Test line" hint={lineFitHint}>
            <textarea rows={3} value={line} maxLength={MAX_DESIGN_LINE_CHARS} onChange={(event) => { lineTouched.current = true; setLine(event.target.value); }} />
          </Field>
          <div className="design-actions">
            <div className={`design-model ${modelState}`}>
              <AudioWaveform size={15} />
              <span>
                <strong>Qwen VoiceDesign 1.7B</strong>
                {modelState === 'loaded' ? 'Ready on the GPU' : modelState === 'installed' ? 'Installed · loads with the first take' : modelState === 'downloading' ? 'Downloading…' : modelState === 'missing' ? 'Not installed (≈4.3 GB)' : 'Model status unavailable'}
              </span>
              {modelState === 'missing' && <Button variant="ghost" onClick={download}><Download size={14} /> Download</Button>}
            </div>
            <Button variant="primary" onClick={design} disabled={pending || anyPending || !brief.trim() || modelState === 'missing' || modelState === 'downloading'}>
              {pending || anyPending ? <LoaderCircle className="spin" size={17} /> : <Sparkles size={17} />}
              {anyPending ? 'Designing…' : `Design ${count} voices`}
            </Button>
          </div>
          <Disclosure title="Advanced" summary="Engine mode and how saving works">
            <Field label="Engine mode" hint="Accelerated is ~2.3× faster for takes; about 1 in 100 takes may drop words, and kept takes are always verified. Safe uses the upstream path.">
              <select value={mode} onChange={(event) => setMode(event.target.value as VoiceboxResearchMode)}>
                {available.researchModes.includes('graph') && <option value="graph">Accelerated (graph) · default</option>}
                <option value="upstream">Safe (upstream)</option>
              </select>
            </Field>
            <Notice tone="info">
              Keeping a take turns it into a reference voice: its exact audio and words become the voice sample, and your description is stored with it. The saved voice then runs on the Qwen Base engine with all its accelerations. Per-line emotion instructions are not carried over—the voice keeps the timbre and speaking style of the take you kept.
            </Notice>
          </Disclosure>
          {drafts.length > 0 && <div className="draft-list">
            <span className="eyebrow">Recent designs</span>
            {drafts.map((profile) => (
              <div className={`draft-row ${profile.id === draftId ? 'active' : ''}`} key={profile.id}>
                <button type="button" onClick={() => openDraft(profile)}>
                  <strong>{profile.design_prompt || profile.name}</strong>
                  <span>{profile.generation_count || 0} takes · {profile.language}</span>
                </button>
                <button type="button" className="icon-button" aria-label={`Delete draft ${profile.name}`} onClick={() => void discardDraft(profile)}><Trash2 size={14} /></button>
              </div>
            ))}
          </div>}
        </section>

        <section className="design-results">
          <div className="aside-heading"><span className="eyebrow">Compare</span><strong>{rounds.length ? 'Pick the voice you like best' : 'Your takes appear here'}</strong></div>
          {!rounds.length && (
            <div className="empty-result">
              <Sparkles size={34} />
              <strong>No takes yet</strong>
              <p>Describe a voice and press “Design {count} voices”. The first round also loads the model, which takes about half a minute.</p>
            </div>
          )}
          {rounds.map((round, roundIndex) => (
            <div className="design-round" key={round.key}>
              <div className="round-head">
                <div>
                  <span className="eyebrow">{roundIndex === 0 ? 'Latest round' : new Date(round.createdAt).toLocaleString()}</span>
                  <p title={round.brief}>{round.brief || 'No description recorded'}</p>
                </div>
                {roundIndex > 0 && <Button variant="ghost" onClick={() => { setBrief(round.brief); setLine(round.text); }}><RotateCcw size={14} /> Reuse</Button>}
                {roundIndex === 0 && !anyPending && <Button variant="ghost" onClick={design} disabled={pending}><RefreshCw size={14} /> More takes</Button>}
              </div>
              <div className="take-grid">
                {round.takes.map((take, index) => <TakeCard key={take.id} take={take} index={index} onKeep={openKeep} />)}
              </div>
            </div>
          ))}
        </section>
      </div>

      <Modal
        open={Boolean(keeping)}
        onOpenChange={(open) => { if (!open) { setKeeping(null); setSaved(null); setTryGeneration(null); } }}
        title={saved ? `“${saved.name}” is ready` : 'Keep this voice'}
        description={saved ? 'Saved to Voices. It works in Create, Batch, Podcast and through MCP.' : 'The take and its exact words become the reference for a reusable voice.'}
      >
        {keeping && !saved && <div className="keep-form">
          <audio controls preload="none" src={audioUrl(keeping.id)} />
          <Field label="Voice name"><input value={saveName} maxLength={100} onChange={(event) => setSaveName(event.target.value)} autoFocus /></Field>
          <Field label="Description" hint="Stored with the voice; the original brief and seed are kept as provenance too."><textarea rows={3} value={saveDescription} maxLength={500} onChange={(event) => setSaveDescription(event.target.value)} /></Field>
          <div className="keep-meta"><span>{formatSeconds(keeping.duration)} reference</span><span>{keeping.language}</span><span>seed {keeping.seed ?? '—'}</span><span>{referenceFitMessage(referenceFit(keeping.duration))}</span></div>
          <div className={`take-verify ${verification.status === 'done' ? verification.verdict : verification.status}`}>
            {verification.status === 'checking' && <><LoaderCircle className="spin" size={14} /> Checking that the take speaks every word of its line…</>}
            {verification.status === 'done' && verification.verdict === 'match' && <><Check size={14} /> Speaks the line as written — a clean reference.</>}
            {verification.status === 'done' && verification.verdict === 'minor' && <><Check size={14} /> Small recognition differences (word error {Math.round((verification.wer || 0) * 100)} %). Usually fine.</>}
            {verification.status === 'done' && verification.verdict === 'mismatch' && <span>This take seems to skip or change words (word error {Math.round((verification.wer || 0) * 100)} %). Heard: “{verification.heard}”. A mismatching transcript weakens the saved voice — keep another take, or save anyway.</span>}
            {verification.status === 'error' && <span>Could not verify the take ({verification.message}). You can still save it.</span>}
          </div>
          <div className="form-actions">
            <Button variant={verification.verdict === 'mismatch' ? 'secondary' : 'primary'} onClick={keep} disabled={saving || !saveName.trim() || !available.profileFromGeneration}>
              {saving ? <LoaderCircle className="spin" size={15} /> : <Heart size={15} />} {verification.verdict === 'mismatch' ? 'Save anyway' : 'Save voice'}
            </Button>
          </div>
          {!available.profileFromGeneration && <Notice tone="warning">This server cannot save takes as voices (missing /profiles/from-generation).</Notice>}
        </div>}
        {saved && <div className="keep-form">
          <Field label="Hear it say something new" hint="Uses the saved voice on the Qwen Base engine—exactly what Create, Batch and Podcast use.">
            <textarea rows={3} value={tryText} onChange={(event) => setTryText(event.target.value)} />
          </Field>
          <div className="form-actions">
            <Button onClick={trySaved} disabled={Boolean(tryGeneration && PENDING.has(tryGeneration.status))}>
              {tryGeneration && PENDING.has(tryGeneration.status) ? <LoaderCircle className="spin" size={15} /> : <Play size={15} />} Speak
            </Button>
            <Button variant="primary" onClick={() => useInCreate(saved)}><ArrowRight size={15} /> Use in Create</Button>
          </div>
          {tryGeneration?.status === 'completed' && <audio controls autoPlay src={audioUrl(tryGeneration.id)} />}
          {tryGeneration && PENDING.has(tryGeneration.status) && <p className="keep-progress">{tryGeneration.status === 'loading_model' ? 'Switching to the Base engine…' : 'Speaking…'}</p>}
          {tryGeneration?.status === 'failed' && <Notice tone="warning">{tryGeneration.error || 'Generation failed.'}</Notice>}
        </div>}
      </Modal>
    </div>
  );
}

