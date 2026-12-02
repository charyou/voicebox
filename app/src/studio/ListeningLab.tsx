import {
  ArrowLeft,
  ArrowRight,
  BookOpenCheck,
  Check,
  ClipboardList,
  Download,
  Ear,
  Eye,
  EyeOff,
  Flag,
  FlaskConical,
  Lightbulb,
  ListChecks,
  Lock,
  LoaderCircle,
  MessageSquareText,
  RefreshCw,
  Scale,
  Sparkles,
  Star,
  Target,
  TriangleAlert,
} from 'lucide-react';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import { labStore } from './api';
import { Button, Notice, Pill, SectionTitle } from './components';
import {
  abSides,
  armOf,
  audioSrc,
  CHOICE_OPTIONS,
  formatMetrics,
  nextOpenTrial,
  statusLabel,
  takeById,
  trialAnswers,
  trialComplete,
  trialCriteria,
  trialNotes,
  VERDICT_OPTIONS,
} from './research';
import type { ExperimentDetail, ExperimentSummary, ExperimentTake, ExperimentTrial, MethodEvidence } from './research';
import { LAB_METHODS, MATURITY_LABEL } from './voiceLab';
import type { LabMethodId } from './voiceLab';
import './lab.css';

type Mode = 'listen' | 'results' | 'takes';

function usePersistentString(key: string, initial: string): [string, (value: string) => void] {
  const [value, setValue] = useState<string>(() => {
    try { return localStorage.getItem(key) ?? initial; } catch { return initial; }
  });
  const update = useCallback((next: string) => {
    setValue(next);
    try { localStorage.setItem(key, next); } catch { /* preference only */ }
  }, [key]);
  return [value, update];
}

export function ResearchWorkspace({ harness, notify }: { harness: ReactNode; notify: (message: string) => void }) {
  const [tab, setTab] = usePersistentString('voicebox-studio-research-tab', 'experiments');
  const [experiments, setExperiments] = useState<ExperimentSummary[] | null>(null);
  const [storeRoot, setStoreRoot] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = usePersistentString('voicebox-studio-research-experiment', '');
  const [showConcluded, setShowConcluded] = useState(true);

  const load = useCallback(async () => {
    try {
      const overview = await labStore.overview();
      setExperiments(overview.experiments);
      setStoreRoot(overview.root);
      setError(null);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'The Lab store is unavailable.');
    }
  }, []);
  useEffect(() => { void load(); }, [load]);
  useEffect(() => {
    const target = window.location.hash.match(/experiment=([^&]+)/)?.[1];
    if (target) { setSelected(decodeURIComponent(target)); setTab('experiments'); }
  }, [setSelected, setTab]);

  const visible = (experiments || []).filter((item) => showConcluded || !item.verdict);
  const open = (experiments || []).filter((item) => !item.verdict && item.progress.answered < item.progress.total).length;

  return (
    <div className="listening-lab">
      <SectionTitle
        eyebrow="Research"
        title="Listening Lab"
        description="Every experiment says what it tests, what is new against the baseline, what to listen for and which decision your judgement drives. Your answers are stored for the next research step."
        action={<div className="segmented large lab-tabs" role="tablist">
          {([['experiments', 'Experiments', Ear], ['evidence', 'Method evidence', Scale], ['harness', 'Speed harness', FlaskConical]] as const).map(([id, label, Icon]) => (
            <button key={id} type="button" role="tab" aria-selected={tab === id} className={tab === id ? 'active' : ''} onClick={() => setTab(id)}>
              <Icon size={14} /> {label}{id === 'experiments' && open > 0 ? <em className="lab-count">{open}</em> : null}
            </button>
          ))}
        </div>}
      />
      {tab === 'harness' && harness}
      {tab === 'evidence' && <EvidencePanel />}
      {tab === 'experiments' && (
        error ? <Notice tone="warning">{error}</Notice> : !experiments ? <div className="lab-loading"><LoaderCircle className="spin" size={18} /> Loading experiments…</div> : (
          <div className="lab-split">
            <aside className="lab-experiment-list">
              <div className="lab-list-head">
                <span className="eyebrow">{visible.length} experiments</span>
                <label className="inline-check"><input type="checkbox" checked={showConcluded} onChange={(event) => setShowConcluded(event.target.checked)} /> show concluded</label>
                <button type="button" className="icon-button" aria-label="Reload experiments" onClick={() => void load()}><RefreshCw size={13} /></button>
              </div>
              {visible.map((item) => {
                const status = statusLabel(item);
                const ratio = item.progress.total ? item.progress.answered / item.progress.total : 0;
                return (
                  <button key={item.id} type="button" className={`lab-experiment-card ${selected === item.id ? 'active' : ''}`} onClick={() => setSelected(item.id)}>
                    <div className="lab-card-top">
                      {item.hypothesis && <span className="lab-hypothesis">{item.hypothesis}</span>}
                      <Pill tone={status.tone}>{status.label}</Pill>
                    </div>
                    <strong>{item.title}</strong>
                    {item.question && <p>{item.question}</p>}
                    <div className="lab-progress"><i style={{ width: `${Math.round(ratio * 100)}%` }} /></div>
                  </button>
                );
              })}
              {!visible.length && <p className="empty-copy">No experiments yet. Probe runs with an experiment.json and Voice Lab comparisons appear here.</p>}
              <small className="lab-store-path" title={storeRoot}>Stored in {storeRoot || 'data/studio-lab'} · agents read feedback/*.jsonl</small>
            </aside>
            <section className="lab-experiment-main">
              {selected && experiments.some((item) => item.id === selected)
                ? <ExperimentView key={selected} experimentId={selected} notify={notify} onChanged={load} />
                : <div className="empty-result"><Ear size={34} /><strong>Pick an experiment</strong><p>Start with the highest priority: it unblocks the next build decision.</p></div>}
            </section>
          </div>
        )
      )}
    </div>
  );
}

function ExperimentView({ experimentId, notify, onChanged }: { experimentId: string; notify: (message: string) => void; onChanged: () => void }) {
  const [detail, setDetail] = useState<ExperimentDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [mode, setMode] = useState<Mode>('listen');
  const [briefOpen, setBriefOpen] = useState(true);

  const load = useCallback(async (initial = false) => {
    try {
      const next = await labStore.experiment(experimentId);
      setDetail(next);
      setError(null);
      if (initial && next.results.progress.answered >= next.results.progress.total && next.results.progress.total) setMode((current) => current === 'listen' ? 'results' : current);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Experiment unavailable.');
    }
  }, [experimentId]);
  useEffect(() => { void load(true); }, [load]);

  const record = useCallback(async (events: Parameters<typeof labStore.feedback>[1]) => {
    try {
      const stored = await labStore.feedback(experimentId, events);
      // Show the stored events at once, then take the server aggregate (results,
      // progress, verdict) as the one authoritative view: results were stale before.
      setDetail((current) => current ? { ...current, feedback: [...current.feedback, ...stored.events] } : current);
      void load();
      onChanged();
      return true;
    } catch (reason) {
      notify(reason instanceof Error ? reason.message : 'Feedback could not be saved.');
      return false;
    }
  }, [experimentId, notify, onChanged]);

  if (error) return <Notice tone="warning">{error}</Notice>;
  if (!detail) return <div className="lab-loading"><LoaderCircle className="spin" size={18} /> Loading…</div>;
  const manifest = detail.manifest;
  const answered = manifest.trials.filter((trial) => trialComplete(detail, trial)).length;

  return (
    <div className="lab-experiment">
      <header className="lab-briefing studio-card">
        <div className="lab-briefing-top">
          <div>
            <span className="eyebrow">{manifest.hypothesis ? `${manifest.hypothesis} · ` : ''}{manifest.kind === 'probe-run' ? `Probe run ${manifest.source?.run || ''}` : manifest.kind === 'lab-session' ? 'From Voice Lab' : 'Experiment'}</span>
            <h2>{manifest.title}</h2>
          </div>
          <Button variant="ghost" onClick={() => setBriefOpen((value) => !value)}>{briefOpen ? 'Hide briefing' : 'Show briefing'}</Button>
        </div>
        {manifest.question && <p className="lab-question"><Target size={16} /> {manifest.question}</p>}
        {briefOpen && <div className="lab-briefing-body">
          {manifest.why && <div className="lab-why"><Lightbulb size={14} /><span><strong>Why it matters</strong>{manifest.why}</span></div>}
          {(manifest.baseline || manifest.novelty) && <div className="lab-compare-grid">
            <div><span className="eyebrow">Baseline (what we have)</span><p>{manifest.baseline || '—'}</p></div>
            <div><span className="eyebrow">What is new</span><p>{manifest.novelty || '—'}</p></div>
          </div>}
          {!!manifest.listen_for?.length && <div className="lab-listen-for">
            <span className="eyebrow"><Ear size={12} /> Listen for</span>
            <ul>{manifest.listen_for.map((item) => <li key={item}><Check size={13} />{item}</li>)}</ul>
          </div>}
          <div className="lab-decision-row">
            {manifest.promising_if && <div><span className="eyebrow">Promising if</span><p>{manifest.promising_if}</p></div>}
            {manifest.decision && <div className="lab-decision"><span className="eyebrow"><ClipboardList size={12} /> Your judgement decides</span><p>{manifest.decision}</p></div>}
          </div>
          {manifest.publishable === false && <Notice tone="warning">{manifest.publish_note || 'Local only: do not publish this audio.'}</Notice>}
          <div className="lab-arm-legend">
            {manifest.arms.filter((arm) => arm.role !== 'reference').map((arm) => (
              <span key={arm.id} className={`lab-arm-chip ${arm.role}`} title={arm.description}>
                {arm.role === 'baseline' ? 'Baseline' : 'Variant'} · {arm.label}
                {arm.method && LAB_METHODS[arm.method as LabMethodId] ? <em>{MATURITY_LABEL[LAB_METHODS[arm.method as LabMethodId].maturity]}</em> : null}
              </span>
            ))}
          </div>
        </div>}
      </header>

      <div className="lab-mode-row">
        <div className="segmented" role="tablist">
          {([['listen', `Listen · ${answered}/${manifest.trials.length}`, Ear], ['results', 'Results', BookOpenCheck], ['takes', 'All takes', ListChecks]] as const).map(([id, label, Icon]) => (
            <button key={id} type="button" role="tab" aria-selected={mode === id} className={mode === id ? 'active' : ''} onClick={() => setMode(id)}><Icon size={13} /> {label}</button>
          ))}
        </div>
        <a className="studio-button ghost" href={labStore.reportUrl(experimentId)} download title="Self-contained HTML report with audio and results (zip)"><Download size={14} /> Export report</a>
      </div>

      {mode === 'listen' && (manifest.trials.length
        ? <TrialRunner detail={detail} record={record} onDone={() => setMode('results')} />
        : <Notice tone="info">This experiment has no listening trials. Use “All takes” to listen and comment freely.</Notice>)}
      {mode === 'results' && <ResultsPanel detail={detail} record={record} />}
      {mode === 'takes' && <TakesPanel detail={detail} record={record} />}
    </div>
  );
}

function TakeNote({ note }: { note?: string }) {
  if (!note) return null;
  return <details className="lab-take-why"><summary>Why this take</summary><p>{note}</p></details>;
}

function TakePlayer({ experimentId, take, label, reveal, autoFocus }: {
  experimentId: string; take: ExperimentTake | undefined; label: string; reveal?: ReactNode; autoFocus?: boolean;
}) {
  if (!take) return <div className="lab-player missing">Audio missing</div>;
  return (
    <div className="lab-player">
      <div className="lab-player-head"><span className="lab-player-letter">{label}</span>{reveal}</div>
      <audio controls preload="metadata" src={audioSrc(experimentId, take)} autoFocus={autoFocus} />
    </div>
  );
}

function TrialRunner({ detail, record, onDone }: {
  detail: ExperimentDetail;
  record: (events: Parameters<typeof labStore.feedback>[1]) => Promise<boolean>;
  onDone: () => void;
}) {
  const manifest = detail.manifest;
  const [index, setIndex] = useState(() => nextOpenTrial(detail));
  const [reveal, setReveal] = useState(false);
  // Unsaved note drafts per trial. Answers never consume a draft: a note is saved
  // explicitly (button / Ctrl+Enter) or automatically when leaving the trial.
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [saving, setSaving] = useState(false);
  const [savingNote, setSavingNote] = useState(false);
  const trial = manifest.trials[Math.min(index, manifest.trials.length - 1)];
  const answers = trialAnswers(detail, trial.id);
  const complete = trialComplete(detail, trial);
  const sides = trial.kind === 'ab' ? abSides(detail, trial) : null;
  const comment = drafts[trial.id] || '';
  const notes = trialNotes(detail, trial.id);

  useEffect(() => { setReveal(false); }, [trial.id]);

  // Notes say "A"/"B" as displayed. The blind side assignment is a stable hash, but an
  // event should explain itself: every event of an A/B trial records which take was shown where.
  const shownSides = useCallback((trialId: string): { shown?: { A: string; B: string } } => {
    const item = manifest.trials.find((candidate) => candidate.id === trialId);
    if (!item || item.kind !== 'ab') return {};
    const [left, right] = abSides(detail, item);
    return { shown: { A: left, B: right } };
  }, [detail, manifest.trials]);

  const saveNote = useCallback(async (trialId: string, text: string, position: number) => {
    const note = text.trim();
    if (!note) return true;
    setSavingNote(true);
    const ok = await record([{ kind: 'comment', trial_id: trialId, comment: note, context: { position, ...shownSides(trialId) } }]);
    setSavingNote(false);
    // Clear only if the draft was not edited meanwhile; a failed save keeps it.
    if (ok) setDrafts((current) => (current[trialId] ?? '').trim() === note ? { ...current, [trialId]: '' } : current);
    return ok;
  }, [record, shownSides]);

  // Leaving a trial (navigation, results, tab switch) saves its pending note.
  const pending = useRef({ trialId: trial.id, text: comment, position: index, saveNote });
  pending.current = { trialId: trial.id, text: comment, position: index, saveNote };
  useEffect(() => () => {
    const { trialId, text, position, saveNote: save } = pending.current;
    if (text.trim()) void save(trialId, text, position);
  }, []);

  const go = useCallback((next: number) => {
    const target = Math.max(0, Math.min(manifest.trials.length - 1, next));
    if (target !== index && comment.trim()) void saveNote(trial.id, comment, index);
    setIndex(target);
  }, [comment, index, manifest.trials.length, saveNote, trial.id]);

  const answer = useCallback(async (criterion: string, value: string | number, kind: 'choice' | 'rating') => {
    setSaving(true);
    await record([{ kind, trial_id: trial.id, criterion, value, context: { position: index, ...shownSides(trial.id) } }]);
    setSaving(false);
  }, [index, record, shownSides, trial.id]);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      if (target && ['TEXTAREA', 'INPUT', 'SELECT'].includes(target.tagName)) return;
      if (event.key === 'ArrowRight' || event.key === 'Enter') { go(index + 1); event.preventDefault(); }
      else if (event.key === 'ArrowLeft') { go(index - 1); event.preventDefault(); }
      else if (trial.kind === 'ab' && sides) {
        const criterion = trialCriteria(trial)[0];
        if (event.key === '1' || event.key.toLowerCase() === 'a') void answer(criterion, sides[0], 'choice');
        else if (event.key === '2' || event.key.toLowerCase() === 'b') void answer(criterion, sides[1], 'choice');
        else {
          const option = CHOICE_OPTIONS.find((item) => item.key === event.key.toLowerCase());
          if (option) void answer(criterion, option.value, 'choice');
        }
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [answer, go, index, sides, trial]);

  const allDone = manifest.trials.every((item) => trialComplete(detail, item));
  const revealLabel = (takeId: string | undefined) => {
    if (!(reveal && complete)) return null;
    const take = takeById(detail, takeId);
    const arm = armOf(detail, takeId);
    return <span className="lab-reveal" title={take?.note}>{arm?.role === 'baseline' ? 'Baseline · ' : ''}{take?.label || arm?.label}</span>;
  };

  return (
    <div className="lab-trial studio-card">
      <div className="lab-trial-nav">
        <span className="eyebrow">Trial {index + 1} of {manifest.trials.length}</span>
        <div className="lab-dots">
          {manifest.trials.map((item, position) => (
            <button key={item.id} type="button" title={item.question || item.id} aria-label={`Trial ${position + 1}`}
              className={`${position === index ? 'current' : ''} ${trialComplete(detail, item) ? 'done' : ''} ${trialNotes(detail, item.id).length ? 'noted' : ''}`} onClick={() => go(position)} />
          ))}
        </div>
      </div>
      <h3 className="lab-trial-question">{trial.question || (trial.kind === 'ab' ? 'Which do you prefer?' : 'How does this take sound?')}</h3>
      {trial.note && <p className="lab-trial-note"><TriangleAlert size={13} /> {trial.note}</p>}

      {trial.reference && <div className="lab-reference">
        <TakePlayer experimentId={manifest.id} take={takeById(detail, trial.reference)} label="Reference" />
      </div>}

      {trial.kind === 'ab' && sides && (
        <>
          <div className="lab-ab-grid">
            <TakePlayer experimentId={manifest.id} take={takeById(detail, sides[0])} label="A" reveal={revealLabel(sides[0])} />
            <TakePlayer experimentId={manifest.id} take={takeById(detail, sides[1])} label="B" reveal={revealLabel(sides[1])} />
          </div>
          <div className="lab-answer-row">
            {sides.map((takeId, position) => {
              const chosen = answers[trialCriteria(trial)[0]]?.value === takeId;
              return <button key={takeId} type="button" className={`lab-answer primary ${chosen ? 'chosen' : ''}`} disabled={saving}
                onClick={() => void answer(trialCriteria(trial)[0], takeId, 'choice')}>{position === 0 ? 'A' : 'B'} <kbd>{position + 1}</kbd></button>;
            })}
            {CHOICE_OPTIONS.map((option) => (
              <button key={option.value} type="button" className={`lab-answer ${answers[trialCriteria(trial)[0]]?.value === option.value ? 'chosen' : ''}`} disabled={saving}
                onClick={() => void answer(trialCriteria(trial)[0], option.value, 'choice')}>{option.label} <kbd>{option.key}</kbd></button>
            ))}
          </div>
        </>
      )}

      {trial.kind !== 'ab' && (
        <>
          <TakePlayer experimentId={manifest.id} take={takeById(detail, trial.take)} label="Take" reveal={revealLabel(trial.take)} />
          {takeById(detail, trial.take)?.note && <TakeNote note={takeById(detail, trial.take)?.note} />}
          <div className="lab-ratings">
            {trialCriteria(trial).map((criterion) => {
              const info = detail.criteria[criterion] || { label: criterion };
              const current = answers[criterion]?.value;
              return (
                <div className="lab-rating" key={criterion}>
                  <div><strong>{info.label}</strong>{info.low && <small>1 = {info.low} · 5 = {info.high}</small>}</div>
                  <div className="lab-scale">
                    {[1, 2, 3, 4, 5].map((value) => (
                      <button key={value} type="button" className={current === value ? 'chosen' : ''} disabled={saving} onClick={() => void answer(criterion, value, 'rating')}>{value}</button>
                    ))}
                    <button type="button" className={`cant ${current === 'cannot_judge' ? 'chosen' : ''}`} disabled={saving} onClick={() => void answer(criterion, 'cannot_judge', 'rating')}>Can’t judge</button>
                  </div>
                </div>
              );
            })}
          </div>
        </>
      )}

      {!!notes.length && <ul className="lab-saved-notes" aria-label="Saved notes for this trial">
        {notes.map((event) => (
          <li key={event.id}><Lock size={11} /><span>{event.comment}</span>
            <time title={new Date(event.at).toLocaleString()}>{new Date(event.at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}</time></li>
        ))}
      </ul>}
      <div className="lab-comment">
        <MessageSquareText size={14} />
        <textarea rows={2} value={comment} maxLength={2000}
          onChange={(event) => { const text = event.target.value; setDrafts((current) => ({ ...current, [trial.id]: text })); }}
          onKeyDown={(event) => { if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) { event.preventDefault(); void saveNote(trial.id, comment, index); } }}
          placeholder={notes.length ? 'Add another note…' : 'Optional note — e.g. “B klingt metallisch ab Sekunde 8”'} />
        <Button variant="ghost" disabled={savingNote || !comment.trim()} onClick={() => void saveNote(trial.id, comment, index)}>
          {savingNote ? <LoaderCircle className="spin" size={13} /> : <Lock size={13} />} Save note
        </Button>
      </div>
      {comment.trim() && <small className="lab-note-hint">Not saved yet · Ctrl+Enter saves · saved automatically when you leave this trial</small>}

      <div className="lab-trial-footer">
        <Button variant="ghost" onClick={() => go(index - 1)} disabled={index === 0}><ArrowLeft size={14} /> Previous</Button>
        <button type="button" className="lab-reveal-toggle" disabled={!complete} onClick={() => setReveal((value) => !value)}>
          {reveal ? <EyeOff size={13} /> : <Eye size={13} />} {complete ? (reveal ? 'Hide what was what' : 'Reveal what was what') : 'Answer to reveal'}
        </button>
        {reveal && complete && <RevealMetrics detail={detail} trial={trial} />}
        {allDone
          ? <Button variant="primary" onClick={onDone}><Check size={14} /> All answered · see results</Button>
          : <Button variant={complete ? 'primary' : 'secondary'} onClick={() => go(complete ? nextOpenTrial(detail, index + 1) : index + 1)}>Next <ArrowRight size={14} /></Button>}
      </div>
      <small className="lab-keys">Keys: 1/A · 2/B · s same · x both bad · ? can’t judge · ←/→ navigate</small>
    </div>
  );
}

function RevealMetrics({ detail, trial }: { detail: ExperimentDetail; trial: ExperimentTrial }) {
  const ids = trial.kind === 'ab' ? [trial.a, trial.b] : [trial.take];
  return (
    <div className="lab-reveal-metrics">
      {ids.map((id) => {
        const take = takeById(detail, id);
        const metrics = formatMetrics(take?.metrics);
        return <div key={id}><strong>{take?.label}</strong>{metrics.length ? metrics.map((metric) => <span key={metric.label}>{metric.label} {metric.value}</span>) : <span>No measurements</span>}</div>;
      })}
      <small>Automated estimates, not judgements.</small>
    </div>
  );
}

function ResultsPanel({ detail, record }: { detail: ExperimentDetail; record: (events: Parameters<typeof labStore.feedback>[1]) => Promise<boolean> }) {
  const [comment, setComment] = useState(detail.results.verdict?.comment || '');
  const results = detail.results;
  const anyRatings = results.arms.some((arm) => Object.keys(arm.mean).length);
  const anyAb = detail.manifest.trials.some((trial) => trial.kind === 'ab');
  return (
    <div className="lab-results">
      <div className="studio-card">
        <span className="eyebrow">Progress</span>
        <p className="lab-results-progress"><strong>{results.progress.answered}</strong> of {results.progress.total} trials answered</p>
        <table className="lab-table">
          <thead><tr><th>Variant</th>{anyAb && <th title="A/B wins / losses / no difference">A/B w · l · =</th>}{anyRatings && <th>Mean ratings (1–5)</th>}<th>Both bad / can’t judge</th></tr></thead>
          <tbody>
            {results.arms.filter((arm) => arm.role !== 'reference').map((arm) => (
              <tr key={arm.id} className={arm.role}>
                <td><strong>{arm.label}</strong>{arm.role === 'baseline' && <Pill>baseline</Pill>}<small>{arm.description}</small></td>
                {anyAb && <td>{arm.wins} · {arm.losses} · {arm.ties}</td>}
                {anyRatings && <td>{Object.entries(arm.mean).map(([criterion, value]) => (
                  <span key={criterion} className="lab-mean"><em>{detail.criteria[criterion]?.label || criterion}</em> <RatingBar value={value} /> {value.toFixed(1)} <small>n={arm.n[criterion]}</small></span>
                ))}{!Object.keys(arm.mean).length && '—'}</td>}
                <td>{arm.both_bad} / {arm.cannot_judge}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {detail.manifest.automated?.summary && <p className="lab-automated"><Sparkles size={13} /> <span><strong>Automated measurements</strong> {detail.manifest.automated.summary}</span></p>}
      </div>
      <div className="studio-card lab-verdict">
        <span className="eyebrow">Your verdict</span>
        <p>{detail.manifest.decision}</p>
        <textarea rows={3} value={comment} maxLength={3000} onChange={(event) => setComment(event.target.value)} placeholder="Why? What surprised you? What should we try next?" />
        <div className="lab-verdict-buttons">
          {VERDICT_OPTIONS.map((option) => (
            <Button key={option.value} variant={results.verdict?.value === option.value ? 'primary' : 'secondary'}
              onClick={() => void record([{ kind: 'verdict', value: option.value, ...(comment.trim() ? { comment: comment.trim() } : {}) }])}>
              {option.value === 'promising' ? <Star size={14} /> : option.value === 'not_promising' ? <Flag size={14} /> : <Scale size={14} />} {option.label}
            </Button>
          ))}
        </div>
        {results.verdict && <small>Recorded {new Date(results.verdict.at).toLocaleString()} — you can change it any time; the history is kept.</small>}
      </div>
      {!!results.comments.length && <div className="studio-card">
        <span className="eyebrow">Notes</span>
        <ul className="lab-notes">{results.comments.map((event) => (
          <li key={event.id}><time>{new Date(event.at).toLocaleString()}</time> {event.comment || event.value}
            {event.trial_id && <small> · trial {event.trial_id}</small>}{event.take_id && <small> · {takeById(detail, event.take_id)?.label}</small>}</li>
        ))}</ul>
      </div>}
    </div>
  );
}

function RatingBar({ value }: { value: number }) {
  return <i className="lab-rating-bar"><b style={{ width: `${Math.max(0, Math.min(100, ((value - 1) / 4) * 100))}%` }} /></i>;
}

function TakesPanel({ detail, record }: { detail: ExperimentDetail; record: (events: Parameters<typeof labStore.feedback>[1]) => Promise<boolean> }) {
  const [notes, setNotes] = useState<Record<string, string>>({});
  const flagsByTake = useMemo(() => {
    const map: Record<string, string[]> = {};
    for (const event of detail.feedback) if (event.kind === 'flag' && event.take_id) (map[event.take_id] ||= []).push(String(event.value));
    return map;
  }, [detail.feedback]);
  return (
    <div className="lab-takes">
      {detail.manifest.arms.map((arm) => {
        const takes = detail.manifest.takes.filter((take) => take.arm === arm.id);
        if (!takes.length) return null;
        return (
          <section key={arm.id} className="lab-take-group">
            <div className="lab-take-group-head"><strong>{arm.label}</strong>{arm.role === 'baseline' && <Pill>baseline</Pill>}{arm.role === 'reference' && <Pill>reference</Pill>}<small>{arm.description}</small></div>
            <div className="lab-take-grid">
              {takes.map((take) => (
                <article key={take.id} className="lab-take-card">
                  <strong>{take.label || take.id}</strong>
                  {take.voice && <small>{take.voice}</small>}
                  <audio controls preload="none" src={audioSrc(detail.manifest.id, take)} />
                  {take.instruct && <p className="lab-take-instruct" title={take.instruct}>{take.instruct}</p>}
                  {take.note && <TakeNote note={take.note} />}
                  <div className="lab-metrics">{formatMetrics(take.metrics).map((metric) => <span key={metric.label}>{metric.label} <b>{metric.value}</b></span>)}</div>
                  <div className="lab-flag-row">
                    {(['favorite', 'interesting', 'problem'] as const).map((flag) => (
                      <button key={flag} type="button" className={(flagsByTake[take.id] || []).includes(flag) ? 'active' : ''}
                        onClick={() => void record([{ kind: 'flag', take_id: take.id, value: flag }])}>{flag === 'favorite' ? '♥' : flag === 'interesting' ? '✦ interesting' : '⚠ problem'}</button>
                    ))}
                  </div>
                  <div className="lab-take-note">
                    <input value={notes[take.id] || ''} placeholder="Note on this take" onChange={(event) => setNotes({ ...notes, [take.id]: event.target.value })} />
                    <button type="button" disabled={!(notes[take.id] || '').trim()} onClick={async () => {
                      if (await record([{ kind: 'comment', take_id: take.id, comment: notes[take.id].trim() }])) setNotes({ ...notes, [take.id]: '' });
                    }}>Save</button>
                  </div>
                </article>
              ))}
            </div>
          </section>
        );
      })}
    </div>
  );
}

function EvidencePanel() {
  const [evidence, setEvidence] = useState<Record<string, MethodEvidence> | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    labStore.evidence().then((result) => setEvidence(result.methods)).catch((reason: unknown) => setError(reason instanceof Error ? reason.message : 'Unavailable'));
  }, []);
  if (error) return <Notice tone="warning">{error}</Notice>;
  if (!evidence) return <div className="lab-loading"><LoaderCircle className="spin" size={18} /> Loading…</div>;
  const methods = Object.values(LAB_METHODS);
  return (
    <div className="studio-card lab-evidence">
      <p className="muted-copy">How each generation method holds up in blind listening and in Voice Lab reactions. A method graduates (experimental → beta → stable) only when listening supports it — this table is the record.</p>
      <table className="lab-table">
        <thead><tr><th>Method</th><th>Maturity</th><th>Judgements</th><th>Positive · negative</th><th>Mean ratings</th><th>Flags</th></tr></thead>
        <tbody>
          {[...methods.map((method) => method.id), ...Object.keys(evidence).filter((id) => !LAB_METHODS[id as LabMethodId])].map((id) => {
            const method = LAB_METHODS[id as LabMethodId];
            const item = evidence[id];
            return (
              <tr key={id}>
                <td><strong>{method?.label || id}</strong><small>{method?.research || 'Research-only arm'}</small></td>
                <td>{method ? <span className={`maturity ${method.maturity}`}>{MATURITY_LABEL[method.maturity]}</span> : '—'}</td>
                <td>{item?.judgments ?? 0}</td>
                <td>{item ? `${item.positive} · ${item.negative}` : '—'}</td>
                <td>{item && Object.keys(item.mean).length ? Object.entries(item.mean).map(([criterion, value]) => <span key={criterion} className="lab-mean"><em>{criterion}</em> {value.toFixed(1)}</span>) : '—'}</td>
                <td>{item && Object.keys(item.flags).length ? Object.entries(item.flags).map(([flag, count]) => `${flag} ${count}`).join(' · ') : '—'}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
