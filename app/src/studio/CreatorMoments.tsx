import {
  ArrowDown,
  ArrowLeft,
  ArrowUp,
  Bookmark,
  Check,
  Clapperboard,
  Copy,
  CopyPlus,
  Download,
  Ear,
  FileAudio,
  Film,
  LoaderCircle,
  Music,
  PenLine,
  Play,
  Plus,
  Redo2,
  RefreshCw,
  Scissors,
  ShieldCheck,
  Sparkles,
  Square,
  Trash2,
  Undo2,
  Wand2,
  X,
} from 'lucide-react';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Button, Field, Notice, Pill } from './components';
import {
  EVIDENCE_HINTS,
  EVIDENCE_LABELS,
  LENGTH_PRESETS,
  MOMENT_BY,
  TRANSITION_HINTS,
  TRANSITION_LABELS,
  TRANSITION_MS,
  creatorApi,
  formatBytes,
  formatClock,
  lengthFit,
  momentAudioUrl,
  partNoun,
  passageQuote,
  relativeTime,
  shortFileUrl,
} from './creator';
import type {
  ClipWords,
  CreatorJob,
  ExportFile,
  Moment,
  MomentIdea,
  MomentsView,
  ShortBrief,
  ShortClip,
  ShortFormat,
  ShortView,
  Transition,
  Work,
} from './creator';
import { InlineText, useAudition } from './creatorWidgets';

type Act = <T>(operation: () => Promise<T>) => Promise<T | null>;
type Scope = 'part' | 'book';
type Filter = 'all' | 'author' | 'director';

const SCOPE_KEY = 'voicebox.studio.creator.moments-scope';
const CLIP_COLOURS = ['#9b8cff', '#54d6ad', '#f3ba63', '#68a8ff', '#ff8fb1', '#7ee0e8', '#c9e265', '#ff9d6c'];
const FORMAT_LABELS: Record<ShortFormat, string> = { short: 'Vertical 9:16', square: 'Square 1:1', landscape: 'Landscape 16:9' };
const KIND_WORDS: Record<string, string> = {
  standalone: 'one moment', montage: 'montage', character: 'character portrait', trailer: 'trailer',
};
const STATE_WORDS: Record<string, string> = {
  current: 'as in the chapter', same: 'chapter mixed again · same here', changed: 'the chapter changed here', pending: 'chapter has unproduced changes',
  gone: 'passage changed in the chapter', unmixed: 'not in a mix',
};

/** The Moments tab: the moments of a production (marked while listening, or found by the director), the director's
 * ideas for shorts, and the shorts made from them - opened in place for editing. */
export function MomentsTab({ work, partId, act, notify, assistantReady, jobs, shortId, openShort, goToScript }: {
  work: Work; partId: string | null; act: Act; notify: (message: string) => void; assistantReady: boolean; jobs: CreatorJob[];
  shortId: string | null; openShort: (id: string | null) => void; goToScript: (part: string, segments: string[]) => void;
}) {
  const [view, setView] = useState<MomentsView | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const [scope, setScopeState] = useState<Scope>(() => {
    try { return localStorage.getItem(SCOPE_KEY) === 'book' ? 'book' : 'part'; } catch { return 'part'; }
  });
  const setScope = (next: Scope) => { setScopeState(next); try { localStorage.setItem(SCOPE_KEY, next); } catch { /* a preference */ } };
  const [filter, setFilter] = useState<Filter>('all');
  const [request, setRequest] = useState('');
  const [length, setLength] = useState(0);
  const [selected, setSelected] = useState<string[]>([]);
  const audition = useAudition();
  const load = useCallback(async () => {
    try {
      setView(await creatorApi.moments(work.id));
      setFailed(null);
    } catch (error) {
      setFailed((error as Error).message);
    }
  }, [work.id]);
  useEffect(() => { void load(); }, [load, shortId]);
  const finding = jobs.filter((job) => job.kind === 'moments').sort((a, b) => b.started_at.localeCompare(a.started_at))[0];
  const findingStatus = finding?.status;
  useEffect(() => { if (findingStatus && findingStatus !== 'running') void load(); }, [findingStatus, finding?.id, load]);

  if (shortId) {
    return <ShortEditor work={work} shortId={shortId} act={act} notify={notify} jobs={jobs} moments={view?.moments ?? []}
      onClose={() => { openShort(null); void load(); }} onChanged={() => void load()} />;
  }
  if (failed) {
    return <Notice tone="warning">Moments are not available: {failed} {failed.includes('Not found') ? 'Restart Studio once to load them.' : ''}</Notice>;
  }
  if (!view) return <div className="cr-loading"><LoaderCircle className="spin" size={18} /> Opening the moments…</div>;

  const noun = work.book?.form === 'collection' ? 'tale' : partNoun(work.kind);
  const many = work.parts.length > 1;
  const effective: Scope = many ? scope : 'book';
  const here = view.parts.find((entry) => entry.id === partId);
  const mixed = view.parts.filter((entry) => entry.mixed);
  const inScope = (moment: Moment) => effective === 'book' || moment.part === partId;
  const visible = view.moments.filter(inScope).filter((moment) => filter === 'all' || (filter === 'author' ? moment.by === 'author' : moment.by !== 'author'));
  const counts = { all: view.moments.filter(inScope).length, author: view.moments.filter(inScope).filter((m) => m.by === 'author').length };
  const ideas = view.ideas.filter((idea) => idea.status !== 'dismissed' && (effective === 'book' || idea.clips.some((clip) => view.moments.find((m) => m.id === clip.moment)?.part === partId)));
  const shorts = view.shorts;
  const findParts = effective === 'part' && partId ? [partId] : undefined;
  const canFind = effective === 'part' ? !!here?.mixed : mixed.length > 0;
  const lastRun = view.runs[view.runs.length - 1];
  const running = finding?.status === 'running';
  const order = new Map(work.parts.map((entry, index) => [entry.id, index]));
  const grouped = effective === 'book' && many
    ? [...new Set(visible.map((m) => m.part))].sort((a, b) => (order.get(a) ?? 0) - (order.get(b) ?? 0)).map((part) => ({ part, title: visible.find((m) => m.part === part)?.part_title ?? part, items: visible.filter((m) => m.part === part) }))
    : [{ part: '', title: '', items: visible }];
  const selectedSeconds = selected.reduce((sum, id) => sum + (view.moments.find((m) => m.id === id)?.seconds ?? 0), 0);

  const find = () => {
    void act(() => creatorApi.findMoments(work.id, { parts: findParts, request: request.trim(), length: LENGTH_PRESETS[length].value }));
  };
  const build = async (payload: { moments?: string[]; idea?: string }) => {
    const made = await act(() => creatorApi.createShort(work.id, payload));
    if (made) {
      setSelected([]);
      openShort(made.short.id);
      if (made.problems?.length) notify(made.problems[0]);
    }
  };
  const update = async (moment: Moment, patch: Parameters<typeof creatorApi.updateMoment>[2]) => {
    if (await act(() => creatorApi.updateMoment(work.id, moment.id, patch))) void load();
  };

  return (
    <div className="cr-moments">
      <section className="studio-card cr-moments-ask">
        <div className="cr-section-head">
          <div>
            <h2>Moments</h2>
            <p>
              Passages worth hearing again - kept by you while listening (press <kbd>M</kbd> while the mix plays in the script) or found by the
              director - and the shorts you make from them. A short plays the finished mix: nothing is recorded again.
            </p>
          </div>
          {many && (
            <div className="segmented" role="tablist">
              <button type="button" className={effective === 'part' ? 'active' : ''} onClick={() => setScope('part')} title={here?.title}>This {noun}</button>
              <button type="button" className={effective === 'book' ? 'active' : ''} onClick={() => setScope('book')}>{work.kind === 'book' ? 'Whole book' : 'Whole work'}</button>
            </div>
          )}
        </div>
        <div className="cr-ask">
          <Sparkles size={16} />
          <input value={request} onChange={(event) => setRequest(event.target.value)} disabled={running}
            onKeyDown={(event) => { if (event.key === 'Enter' && canFind && !running) find(); }}
            placeholder={assistantReady ? 'Ask the director: “the three funniest moments”, “a mysterious teaser without spoilers”, “introduce Scrooge”… or leave it empty'
              : 'The assistant is not connected: production facts can still point at exchanges and strong deliveries'} />
          <select value={length} onChange={(event) => setLength(Number(event.target.value))} title="How long a short should be" disabled={running}>
            {LENGTH_PRESETS.map((preset, index) => <option key={preset.label} value={index}>{preset.label}</option>)}
          </select>
          <Button variant="primary" disabled={!canFind || running} onClick={find}
            title={canFind ? undefined : effective === 'part' ? `This ${noun} has no mix yet: produce it first.` : 'Nothing is produced yet.'}>
            {running ? <LoaderCircle className="spin" size={15} /> : <Wand2 size={15} />} {assistantReady ? 'Find moments' : 'Find by production facts'}
          </Button>
        </div>
        <p className="studio-hint">
          {effective === 'part'
            ? (here?.mixed ? `Looks through “${here.title}”.` : `“${here?.title ?? 'This part'}” is not produced yet: its moments can only be marked once it has a mix.`)
            : `Looks through ${mixed.length} produced ${noun}${mixed.length === 1 ? '' : 's'}${mixed.length < work.parts.length ? ` of ${work.parts.length}` : ''}.`}
          {' '}It looks for what a stranger would stop for: a hook, humour, a performance, atmosphere - never spoilers. Only text goes to the assistant.
        </p>
        {running && (
          <div className="cr-job compact">
            <LoaderCircle className="spin" size={15} />
            <div className="cr-job-text"><strong>{finding.title}</strong><span>{finding.message}</span></div>
            <Button variant="ghost" onClick={() => void act(() => creatorApi.cancelJob(finding.id))}><Square size={13} /> Stop</Button>
          </div>
        )}
        {!running && lastRun && (
          <div className="cr-run-notes">
            <span>{lastRun.by === 'facts' ? 'Production facts' : 'The director'} · {relativeTime(lastRun.at)}{lastRun.request ? ` · “${lastRun.request}”` : ''} · {lastRun.moments ?? 0} moment{lastRun.moments === 1 ? '' : 's'}, {lastRun.ideas ?? 0} idea{lastRun.ideas === 1 ? '' : 's'}</span>
            {Object.entries(lastRun.notes || {}).slice(0, 3).map(([part, note]) => <p key={part}>{note}</p>)}
            {lastRun.by === 'facts' && <p>Found by exchanges, strong deliveries and the takes you kept - not by understanding the story. Connect the assistant for a director who reads it.</p>}
          </div>
        )}
      </section>

      {ideas.length > 0 && (
        <section className="studio-card">
          <div className="cr-section-head">
            <div><h2>Ideas for shorts</h2><p>What the director would make from the moments. Build one to hear it at once; everything in it stays editable.</p></div>
          </div>
          <div className="cr-ideas">
            {ideas.map((idea) => (
              <IdeaCard key={idea.id} idea={idea} tracks={view.tracks}
                onBuild={() => void build({ idea: idea.id })} onOpen={() => idea.short && openShort(idea.short)}
                onDismiss={() => void act(() => creatorApi.updateIdea(work.id, idea.id, { status: 'dismissed' })).then(() => load())} />
            ))}
          </div>
        </section>
      )}

      <section className="studio-card">
        <div className="cr-section-head">
          <div>
            <h2>{effective === 'part' && here ? `Moments of “${here.title}”` : 'All moments'}</h2>
            <p>Select several to make a montage; their order is the order you select them in. Play one to hear it as it would stand alone.</p>
          </div>
          <div className="segmented">
            <button type="button" className={filter === 'all' ? 'active' : ''} onClick={() => setFilter('all')}>All {counts.all > 0 && <em>{counts.all}</em>}</button>
            <button type="button" className={filter === 'author' ? 'active' : ''} onClick={() => setFilter('author')}>Yours {counts.author > 0 && <em>{counts.author}</em>}</button>
            <button type="button" className={filter === 'director' ? 'active' : ''} onClick={() => setFilter('director')}>Proposed {counts.all - counts.author > 0 && <em>{counts.all - counts.author}</em>}</button>
          </div>
        </div>
        {visible.length === 0 && (
          <p className="cr-empty">
            {filter === 'director' ? 'Nothing proposed here yet. Ask the director above.'
              : <>No moments yet. Play the mix in the <button type="button" className="cr-link" onClick={() => partId && goToScript(partId, [])}>Script</button> and press <kbd>M</kbd> when something is worth hearing again - or ask the director above.</>}
          </p>
        )}
        {grouped.map((group) => (
          <div key={group.part || 'all'} className="cr-moment-group">
            {group.title && <span className="cr-part-group">{group.title}</span>}
            <div className="cr-moment-list">
              {group.items.map((moment) => (
                <MomentCard key={moment.id} moment={moment} work={work} audition={audition}
                  selected={selected.indexOf(moment.id)}
                  onSelect={() => setSelected((current) => (current.includes(moment.id) ? current.filter((id) => id !== moment.id) : [...current, moment.id]))}
                  onKeep={() => void update(moment, { status: 'saved' })}
                  onDismiss={() => void update(moment, { status: 'dismissed' })}
                  onRename={(title) => void update(moment, { title })}
                  onGrow={(side, by) => void update(moment, { grow: { side, by } })}
                  onShort={() => void build({ moments: [moment.id] })}
                  onScript={() => goToScript(moment.part, moment.passages.filter((p) => p.heard).map((p) => p.id))}
                  onDelete={() => { if (window.confirm(`Delete the moment “${moment.title}”? Shorts made from it keep their clips.`)) void act(() => creatorApi.deleteMoment(work.id, moment.id)).then(() => load()); }} />
              ))}
            </div>
          </div>
        ))}
        {selected.length > 0 && (
          <div className="cr-selection-bar">
            <span><strong>{selected.length} moment{selected.length === 1 ? '' : 's'}</strong> · about {formatClock(selectedSeconds + 0.9 * (selected.length - 1))}</span>
            <Button variant="primary" onClick={() => void build({ moments: selected })}><Scissors size={14} /> Make a short</Button>
            <Button variant="ghost" onClick={() => setSelected([])}><X size={14} /> Clear</Button>
          </div>
        )}
        {view.dismissed > 0 && (
          <details className="cr-details cr-dismissed">
            <summary>{view.dismissed} dismissed moment{view.dismissed === 1 ? '' : 's'} - the director does not propose {view.dismissed === 1 ? 'it' : 'them'} again</summary>
            <ul>
              {view.dismissed_list.map((item) => (
                <li key={item.id}>
                  <span>{item.title}</span>
                  <button type="button" className="cr-link" onClick={() => void act(() => creatorApi.updateMoment(work.id, item.id, { status: item.by === 'author' ? 'saved' : 'proposed' })).then(() => load())}>Bring back</button>
                </li>
              ))}
            </ul>
          </details>
        )}
      </section>

      <section className="studio-card">
        <div className="cr-section-head">
          <div><h2>Shorts</h2><p>Each short is its own little production: clips, transitions, music, a headline and an end card. It never changes by itself when a chapter is mixed again.</p></div>
        </div>
        {shorts.length === 0
          ? <p className="cr-empty">No shorts yet. Make one from a moment or an idea above.</p>
          : <div className="cr-short-list">{shorts.map((short) => <ShortRow key={short.id} short={short} onOpen={() => openShort(short.id)} />)}</div>}
        <ShortStyleEditor work={work} view={view} act={act} onChanged={() => void load()} />
      </section>
    </div>
  );
}

function evidenceTone(level: string): string {
  return level === 'heard' ? 'okay-chip' : level === 'text' ? 'warn' : 'neutral';
}

function MomentCard({ moment, work, audition, selected, onSelect, onKeep, onDismiss, onRename, onGrow, onShort, onScript, onDelete }: {
  moment: Moment; work: Work; audition: ReturnType<typeof useAudition>; selected: number; onSelect: () => void; onKeep: () => void; onDismiss: () => void;
  onRename: (title: string) => void; onGrow: (side: 'before' | 'after', by: 1 | -1) => void; onShort: () => void; onScript: () => void; onDelete: () => void;
}) {
  const [open, setOpen] = useState(false);
  const proposed = moment.status === 'proposed';
  const playable = moment.anchor === 'ok' && moment.evidence.level !== 'text';
  const lines = moment.passages.filter((passage) => passage.heard);
  const shown = open ? moment.passages : lines.slice(0, 3);
  const key = `moment-${moment.id}`;
  const ev = moment.evidence;
  return (
    <article className={`cr-moment ${proposed ? 'proposed' : ''} ${selected >= 0 ? 'selected' : ''}`}>
      <div className="cr-moment-top">
        <label className="cr-moment-pick" title={playable ? 'Select for a short (the order you select is the order heard)' : 'Not in a mix yet'}>
          <input type="checkbox" checked={selected >= 0} disabled={!playable} onChange={onSelect} />
          {selected >= 0 && <em>{selected + 1}</em>}
        </label>
        <button type="button" className="cr-moment-play" disabled={!playable} title={playable ? 'Hear it as it would stand alone' : EVIDENCE_HINTS.text}
          onClick={() => audition.toggle(key, momentAudioUrl(work.id, moment.id, `${moment.from}-${moment.to}-${moment.skip.join('.')}-${moment.mix ?? ''}`))}>
          {audition.playing === key ? <Square size={13} /> : <Play size={13} />}
        </button>
        <div className="cr-moment-title">
          {proposed ? <strong>{moment.title}</strong> : <InlineText value={moment.title} className="cr-moment-name" onSave={onRename} />}
          <span>
            {moment.part_title ?? 'removed'} · {moment.seconds != null ? formatClock(moment.seconds) : '?'}{moment.measured ? '' : ' (from the text)'} · {lines.length} passage{lines.length === 1 ? '' : 's'}
            {moment.skip.length > 0 && ` · ${moment.skip.length} left out`}
          </span>
        </div>
      </div>
      <div className="cr-moment-flags">
        <span className={`cr-flag ${evidenceTone(ev.level)}`} title={EVIDENCE_HINTS[ev.level]}>{ev.level === 'heard' ? <Ear size={11} /> : null}{EVIDENCE_LABELS[ev.level]}</span>
        {moment.kind && <span className="cr-flag stale">{moment.kind}</span>}
        {(ev.strong ?? 0) > 0 && <span className="cr-flag ear" title="Deliveries the production left for your ears">{ev.strong} strong deliver{ev.strong === 1 ? 'y' : 'ies'}</span>}
        {(ev.events ?? []).map((event) => <span key={event} className="cr-flag ear">{event}</span>)}
        {(ev.doubts ?? 0) > 0 && <span className="cr-flag warn" title="A take here was marked to check, or you asked for it again">{ev.doubts} take{ev.doubts === 1 ? '' : 's'} to check</span>}
        {moment.spoiler && moment.spoiler !== 'none' && <span className={`cr-flag ${moment.spoiler === 'major' ? 'fail' : 'warn'}`}>{moment.spoiler} spoiler</span>}
        {moment.standalone === 3 && <span className="cr-flag compare" title="Works without knowing the story">stands alone</span>}
        {moment.form && <span className="cr-flag neutral" title="beat: works at once · scene: a stretch that holds · arc: the build-up is the point">{moment.form}</span>}
        <span className="cr-moment-by">{moment.by === 'author' ? 'yours' : `by ${MOMENT_BY[moment.by]}`}{moment.strength ? ` · ${moment.strength}/5` : ''}</span>
      </div>
      {moment.anchor !== 'ok' && <p className="cr-moment-why warn">{moment.anchor === 'part_gone' ? 'Its chapter was removed.' : moment.anchor === 'nothing_heard' ? 'Nothing in it is heard any more.' : 'Its passages changed in the chapter.'}</p>}
      {moment.hook && <p className="cr-moment-hook">“{moment.hook}”</p>}
      {moment.payoff && moment.payoff !== moment.hook && <p className="cr-moment-why" title="The line that lands">Payoff: {moment.payoff}</p>}
      {moment.echo && <p className="cr-moment-why" title="What this moment shares with others - a montage can be built on it">Echo: {moment.echo}</p>}
      <ol className="cr-moment-lines">
        {shown.map((passage) => (
          <li key={passage.id} className={passage.heard ? '' : 'out'}>
            <b>{passage.role === 'speech' || passage.role === 'thought' ? passage.speaker : 'Narrator'}</b> {passageQuote(passage.text, open ? 400 : 140)}
          </li>
        ))}
      </ol>
      {(lines.length > 3 || moment.skip.length > 0 || open) && (
        <button type="button" className="cr-link cr-moment-more" onClick={() => setOpen((value) => !value)}>
          {open ? 'Less' : `Every line${moment.passages.length > lines.length ? ` (${moment.passages.length - lines.length} not heard)` : ''}`}
        </button>
      )}
      {open && !proposed && (
        <div className="cr-moment-grow">
          <button type="button" className="cr-chip" onClick={() => onGrow('before', 1)}><Plus size={11} /> passage before</button>
          {lines.length > 1 && <button type="button" className="cr-chip" onClick={() => onGrow('before', -1)}>− first</button>}
          {lines.length > 1 && <button type="button" className="cr-chip" onClick={() => onGrow('after', -1)}>− last</button>}
          <button type="button" className="cr-chip" onClick={() => onGrow('after', 1)}><Plus size={11} /> passage after</button>
        </div>
      )}
      {moment.why && <p className="cr-moment-why">{moment.why}</p>}
      {moment.listen && <p className="cr-moment-why"><Ear size={11} /> {moment.listen}</p>}
      <div className="cr-moment-actions">
        {proposed ? (
          <>
            <Button variant="primary" onClick={onKeep}><Check size={13} /> Keep</Button>
            <Button variant="ghost" onClick={onDismiss}><X size={13} /> Not this</Button>
            <Button variant="ghost" disabled={!playable} onClick={onShort}><Scissors size={13} /> Make a short</Button>
          </>
        ) : (
          <>
            <Button disabled={!playable} onClick={onShort}><Scissors size={13} /> Make a short</Button>
            <Button variant="ghost" disabled={moment.anchor !== 'ok'} onClick={onScript}><PenLine size={13} /> In the script</Button>
            <button type="button" className="cr-icon-button" title="Delete this moment" aria-label="Delete this moment" onClick={onDelete}><Trash2 size={13} /></button>
          </>
        )}
      </div>
    </article>
  );
}

function IdeaCard({ idea, tracks, onBuild, onOpen, onDismiss }: {
  idea: MomentIdea; tracks: Array<{ id: string; title: string }>; onBuild: () => void; onOpen: () => void; onDismiss: () => void;
}) {
  const music = idea.music === 'none' ? 'no music' : idea.music === 'original' ? 'the scenes’ own music' : `♪ ${tracks.find((t) => t.id === idea.music)?.title ?? 'a theme'}`;
  return (
    <article className={`cr-idea ${idea.status}`}>
      <div className="cr-idea-head">
        <Film size={15} />
        <strong>{idea.title}</strong>
        <Pill>{KIND_WORDS[idea.kind] ?? idea.kind}</Pill>
        <span className={idea.length_s && (idea.seconds > idea.length_s * 1.35 || idea.seconds < idea.length_s * 0.6) ? 'off' : ''}
          title={idea.length_s ? 'How long its clips are, against the length the director recommends' : undefined}>
          {formatClock(idea.seconds)}{idea.length_s ? ` · aims at ${formatClock(idea.length_s)}` : ''}
        </span>
      </div>
      {idea.hook && <p className="cr-idea-hook">“{idea.hook}”</p>}
      {idea.idea && <p className="cr-idea-text">{idea.idea}</p>}
      {idea.use && <p className="cr-moment-why" title="Where the director thinks this short works best">For: {idea.use}</p>}
      <ol className="cr-idea-clips">
        {idea.clips.map((clip, index) => (
          <li key={`${clip.moment}-${index}`} className={clip.missing ? 'missing' : ''}>
            {index > 0 && <span className="cr-idea-transition">{TRANSITION_LABELS[clip.transition]}</span>}
            <span><b>{clip.title ?? 'a moment that is gone'}</b> <small>{clip.part_title} · {formatClock(clip.seconds)}{clip.partial ? ' · part of it' : ''}{clip.level === 'text' ? ' · text only' : ''}</small></span>
          </li>
        ))}
      </ol>
      {idea.why && <p className="cr-moment-why">{idea.why}</p>}
      <p className="cr-idea-music"><Music size={12} /> {music}{idea.by === 'facts' ? ' · from production facts' : ''}</p>
      <div className="cr-moment-actions">
        {idea.status === 'built' && idea.short
          ? <Button onClick={onOpen}><Clapperboard size={13} /> Open the short</Button>
          : <Button variant="primary" disabled={!idea.playable} title={idea.playable ? undefined : 'A clip is not produced yet'} onClick={onBuild}><Scissors size={13} /> Build this short</Button>}
        <Button variant="ghost" onClick={onDismiss}><X size={13} /> Dismiss</Button>
      </div>
    </article>
  );
}

function ShortRow({ short, onOpen }: { short: ShortBrief; onOpen: () => void }) {
  return (
    <button type="button" className="cr-short-row" onClick={onOpen}>
      <Clapperboard size={16} />
      <span className="cr-short-row-main">
        <strong>{short.title || 'Short'}</strong>
        <small>{short.hook ? `“${short.hook}” · ` : ''}{short.clips} clip{short.clips === 1 ? '' : 's'} from {short.parts.join(', ')}</small>
      </span>
      <span className="cr-short-row-meta">
        {short.changed > 0 && <span className="cr-flag warn">{short.changed} clip{short.changed === 1 ? '' : 's'} changed in the chapter</span>}
        {short.exports > 0 && <span className="cr-flag okay-chip">{short.exports} file{short.exports === 1 ? '' : 's'}</span>}
        <span>{formatClock(short.duration)} · {FORMAT_LABELS[short.format] ?? short.format} · {relativeTime(short.updated_at)}</span>
      </span>
    </button>
  );
}

// ── the short editor ────────────────────────────────────────────────────

function ShortEditor({ work, shortId, act, notify, jobs, moments, onClose, onChanged }: {
  work: Work; shortId: string; act: Act; notify: (message: string) => void; jobs: CreatorJob[]; moments: Moment[]; onClose: () => void; onChanged: () => void;
}) {
  const [view, setView] = useState<ShortView | null>(null);
  const [saving, setSaving] = useState(false);
  const [missing, setMissing] = useState(false);
  const audio = useRef<HTMLAudioElement | null>(null);
  const [time, setTime] = useState(0);
  const [playing, setPlaying] = useState(false);
  const load = useCallback(async () => {
    try {
      const loaded = await creatorApi.short(work.id, shortId);
      setView(loaded);
      // an outdated render (the short or the montage changed since) is made again: about a second, no voice
      if (loaded.short.clips.length && !loaded.render?.current) setView(await creatorApi.renderShort(work.id, shortId));
    } catch (error) {
      if ((error as { status?: number }).status === 404) setMissing(true);
      else notify((error as Error).message);
    }
  }, [work.id, shortId, notify]);
  useEffect(() => { void load(); }, [load]);
  useEffect(() => {
    // a short opens at its top, wherever the page was scrolled to (the script, the list of moments)
    document.querySelector('.studio-main')?.scrollTo({ top: 0 });
    window.scrollTo({ top: 0 });
  }, [shortId]);
  const videoJob = jobs.filter((job) => job.kind === 'short-video' && (job as CreatorJob & { short?: string }).short === shortId)
    .sort((a, b) => b.started_at.localeCompare(a.started_at))[0];
  const videoStatus = videoJob?.status;
  useEffect(() => { if (videoStatus && videoStatus !== 'running') void load(); }, [videoStatus, load]);

  const apply = useCallback(async (operation: () => Promise<ShortView>, after?: (result: ShortView) => void) => {
    setSaving(true);
    const result = await act(operation);
    setSaving(false);
    if (result) {
      setView(result);
      if (result.problems?.length) notify(result.problems[0]);
      after?.(result);
      onChanged();
    }
  }, [act, notify, onChanged]);
  const patch = useCallback((body: Record<string, unknown>) => apply(() => creatorApi.updateShort(work.id, shortId, body)), [apply, work.id, shortId]);
  const clipPatch = (clip: string, body: Record<string, unknown>) => patch({ clip, patch: body });
  const step = useCallback((direction: 'undo' | 'redo') => apply(
    () => (direction === 'undo' ? creatorApi.undoShort(work.id, shortId) : creatorApi.redoShort(work.id, shortId)),
    (result) => notify(`${direction === 'undo' ? 'Undone' : 'Redone'}: ${result.step ?? 'edit'}.`),
  ), [apply, work.id, shortId, notify]);
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (!(event.ctrlKey || event.metaKey) || event.altKey) return;
      const target = event.target as HTMLElement | null;
      if (target?.closest('input, textarea, select, [contenteditable="true"]')) return;
      const key = event.key.toLowerCase();
      if (key !== 'z' && key !== 'y') return;
      const redo = key === 'y' || event.shiftKey;
      if (!(redo ? view?.steps.redo : view?.steps.undo) || saving) return;
      event.preventDefault();
      void step(redo ? 'redo' : 'undo');
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [view, saving, step]);

  if (missing) return <Notice tone="warning">This short no longer exists. <button type="button" className="cr-link" onClick={onClose}>Back to the moments</button></Notice>;
  if (!view) return <div className="cr-loading"><LoaderCircle className="spin" size={18} /> Opening the short…</div>;
  const { short, render } = view;
  const duration = render?.duration ?? 0;
  const fit = lengthFit(duration, short.target);
  const changed = short.clips.filter((clip) => clip.state.state === 'changed' && !clip.state.kept);
  const kept = short.clips.filter((clip) => clip.state.kept);
  const inShort = new Set(short.clips.map((clip) => clip.moment).filter(Boolean));
  const addable = moments.filter((moment) => !inShort.has(moment.id) && moment.anchor === 'ok' && moment.evidence.level !== 'text');
  const hasBed = !!short.bed.track;
  const seek = (seconds: number) => {
    if (!audio.current) return;
    audio.current.currentTime = Math.max(0, seconds);
    void audio.current.play();
  };
  const remove = async () => {
    if (!window.confirm(`Delete the short “${short.title}”? Files exported from it stay.`)) return;
    const result = await act(() => creatorApi.deleteShort(work.id, shortId));
    if (result) {
      notify(`Deleted “${short.title}”${result.kept_exports ? `; ${result.kept_exports} exported version${result.kept_exports === 1 ? '' : 's'} kept` : ''}.`);
      onClose();
    }
  };

  return (
    <div className="cr-short">
      <div className="cr-short-head">
        <button type="button" className="cr-back" onClick={onClose} title="All moments and shorts"><ArrowLeft size={16} /></button>
        <div className="cr-short-titles">
          <span className="eyebrow">Short · {short.clips.length} clip{short.clips.length === 1 ? '' : 's'}{short.by === 'director' ? ' · an idea of the director' : ''}</span>
          <InlineText value={short.title} className="cr-title-input" onSave={(title) => void patch({ title })} />
        </div>
        <div className="cr-history-buttons">
          <button type="button" className="cr-icon-button" disabled={!view.steps.undo || saving} title={view.steps.undo ? `Undo in this short: ${view.steps.undo} (Ctrl+Z)` : 'Nothing to undo in this short'}
            aria-label="Undo in this short" onClick={() => void step('undo')}><Undo2 size={15} /></button>
          <button type="button" className="cr-icon-button" disabled={!view.steps.redo || saving} title={view.steps.redo ? `Redo: ${view.steps.redo} (Ctrl+Shift+Z)` : 'Nothing to redo'}
            aria-label="Redo in this short" onClick={() => void step('redo')}><Redo2 size={15} /></button>
          <Button variant="ghost" onClick={() => void apply(() => creatorApi.duplicateShort(work.id, shortId), (result) => { notify(`“${result.short.title}” is a copy to try something else.`); })}
            title="Another version of this short to try something else"><CopyPlus size={14} /> Duplicate</Button>
          <button type="button" className="cr-icon-button" title="Delete this short" aria-label="Delete this short" onClick={() => void remove()}><Trash2 size={14} /></button>
        </div>
      </div>

      <section className="studio-card cr-short-player">
        <div className="cr-short-hook">
          <span className="eyebrow">Headline</span>
          <InlineText value={short.hook} placeholder="What a stranger reads first - shown on the video" className="cr-short-hook-input" onSave={(hook) => void patch({ hook })} />
        </div>
        {render ? (
          <>
            <audio ref={audio} key={render.id} controls preload="auto" src={shortFileUrl(work.id, shortId, render.id, 'master.wav')} className="cr-export-audio"
              onTimeUpdate={(event) => setTime(event.currentTarget.currentTime)} onPlay={() => setPlaying(true)} onPause={() => setPlaying(false)} onEnded={() => setPlaying(false)} />
            <ReelStrip view={view} time={time} playing={playing} onSeek={seek} />
          </>
        ) : <p className="cr-empty">Nothing to hear yet.</p>}
        <div className="cr-short-status">
          <span className={`cr-length ${fit ?? ''}`}>
            {formatClock(duration)}
            {short.target && <> · aim {short.target.min}-{short.target.max} s{fit === 'long' ? ' · longer' : fit === 'short' ? ' · shorter' : ''}</>}
          </span>
          {saving ? <span className="cr-muted"><LoaderCircle className="spin" size={12} /> Rendering…</span> : render?.current ? <span className="cr-uptodate"><Check size={13} /> Up to date</span> : null}
          {render?.estimated && <span className="cr-flag warn" title="A cut inside a line uses estimated word times: listen to where it starts and ends">a cut point is estimated</span>}
          {render?.qa && (render.qa.ok
            ? <span className="cr-muted" title={`Checked after every render: no voice outside the kept lines, the silences between clips, loudness and true peak.${render.qa.silences.length ? ` Silences heard: ${render.qa.silences.map((item) => `${(item.heard_ms / 1000).toFixed(2)} s`).join(', ')}.` : ''}`}>
              <ShieldCheck size={12} /> {render.qa.lufs != null ? `${render.qa.lufs.toFixed(1)} LUFS` : ''}{render.qa.true_peak_db != null ? ` · ${render.qa.true_peak_db.toFixed(1)} dBTP` : ''}
            </span>
            : <span className="cr-flag warn" title={render.qa.problems.join(' ')}>{render.qa.problems[0]}</span>)}
          {render?.bed && <span className="cr-muted"><Music size={12} /> {render.bed.title}</span>}
        </div>
        {changed.length > 0 && (
          <Notice tone="warning">
            <strong>{changed.length === 1 ? 'A clip changed in its chapter' : `${changed.length} clips changed in their chapters`}.</strong>{' '}
            The short still plays what it was made with. {changed.flatMap((clip) => clip.state.reasons.map((reason) => `${clip.part_title}: ${reason}`)).slice(0, 3).join(' ')}
            <div className="cr-row-actions cr-notice-actions">
              <Button onClick={() => void apply(() => creatorApi.refreshShort(work.id, shortId), (result) => notify(`${result.refreshed ?? 0} clip${result.refreshed === 1 ? '' : 's'} took the chapter's new recording.`))}>
                <RefreshCw size={13} /> Use the new recordings
              </Button>
              <Button variant="ghost" onClick={() => void apply(() => creatorApi.keepShortRecordings(work.id, shortId))}>Keep these</Button>
            </div>
          </Notice>
        )}
        {changed.length === 0 && kept.length > 0 && <p className="studio-hint">{kept.length} clip{kept.length === 1 ? ' keeps' : 's keep'} the recording the short was made with; the chapter has a newer one.</p>}
      </section>

      <div className="cr-short-body">
        <div className="cr-short-clips">
          {short.clips.map((clip, index) => (
            <div key={clip.id}>
              {index > 0 && <TransitionBar clip={clip} hasBed={hasBed} onChange={(transition) => void clipPatch(clip.id, { transition })} />}
              <ClipCard work={work} shortId={shortId} clip={clip} index={index} count={short.clips.length} saving={saving}
                onPatch={(body) => void clipPatch(clip.id, body)} onGrow={(side, by) => void patch({ grow: { clip: clip.id, side, by } })}
                onMove={(to) => void patch({ move: { clip: clip.id, to } })} onRemove={() => void patch({ remove: clip.id })}
                onPlay={() => clip.placed && seek(clip.placed.start)} />
            </div>
          ))}
          <div className="cr-add-clip">
            <select value="" disabled={saving || addable.length === 0} onChange={(event) => { if (event.target.value) void patch({ add: { moment: event.target.value } }); }}>
              <option value="">{addable.length ? 'Add a moment…' : 'Every moment is in this short'}</option>
              {addable.map((moment) => <option key={moment.id} value={moment.id}>{moment.part_title} · {moment.title} · {formatClock(moment.seconds)}</option>)}
            </select>
            <span className="studio-hint">Moments of any chapter; mark more in the script with <kbd>M</kbd>.</span>
          </div>
        </div>

        <aside className="cr-short-side">
          <ShortMusic view={view} saving={saving} onChange={(bed) => void patch({ bed })} />
          <section className="studio-card">
            <h3>Length</h3>
            <div className="cr-chip-row">
              <button type="button" className={`cr-chip ${short.target ? '' : 'active'}`} onClick={() => void patch({ target: null })}
                title="No aim: as long as the moment needs - a beat can be ten seconds">Material decides</button>
              {LENGTH_PRESETS.slice(1).map((preset) => (
                <button key={preset.label} type="button" className={`cr-chip ${short.target && preset.value && short.target.min === preset.value.min && short.target.max === preset.value.max ? 'active' : ''}`}
                  onClick={() => void patch({ target: preset.value })}>{preset.label}</button>
              ))}
            </div>
            <p className="studio-hint">What you aim at, if anything; nothing is cut by itself. A moment that lands in ten seconds needs no more.</p>
          </section>
          <section className="studio-card">
            <h3>On screen and in the post</h3>
            <Field label="End card" hint="The last seconds of the video: the work's title and this line.">
              <InlineText value={short.end_card} placeholder="Where to hear the whole story" onSave={(end_card) => void patch({ end_card })} />
            </Field>
            <Field label="Post text">
              <InlineText value={short.caption} multiline placeholder="What you write beside it when you post it" onSave={(caption) => void patch({ caption })} />
            </Field>
            {short.caption && <Button variant="ghost" onClick={() => void navigator.clipboard?.writeText(short.caption).then(() => notify('Post text copied.'))}><Copy size={13} /> Copy the post text</Button>}
          </section>
          <ShortExport work={work} shortId={shortId} view={view} act={act} notify={notify} videoJob={videoJob} onFormat={(format) => void patch({ format })} onDone={() => void load()} />
        </aside>
      </div>
    </div>
  );
}

function ReelStrip({ view, time, playing, onSeek }: { view: ShortView; time: number; playing: boolean; onSeek: (seconds: number) => void }) {
  const render = view.render;
  if (!render || !render.duration) return null;
  const total = render.duration;
  const points = render.envelope;
  const path = points.length ? points.map((value, index) => `${(index / Math.max(1, points.length - 1)) * 100},${50 - value * 46}`).join(' ') : '';
  const mirror = points.length ? [...points].reverse().map((value, index) => `${((points.length - 1 - index) / Math.max(1, points.length - 1)) * 100},${50 + value * 46}`).join(' ') : '';
  return (
    <div className="cr-reel" role="slider" aria-label="Position in the short" aria-valuemin={0} aria-valuemax={total} aria-valuenow={time} tabIndex={0}
      onClick={(event) => { const box = event.currentTarget.getBoundingClientRect(); onSeek(((event.clientX - box.left) / box.width) * total); }}>
      {render.clips.map((clip, index) => (
        <div key={clip.id} className="cr-reel-clip" style={{ left: `${(clip.start / total) * 100}%`, width: `${((clip.end - clip.start) / total) * 100}%`, ['--clip' as string]: CLIP_COLOURS[index % CLIP_COLOURS.length] }}
          title={`${index + 1} · ${clip.part_title ?? ''} · ${formatClock(clip.voice_end - clip.voice_start)}`}>
          <i style={{ left: `${((clip.voice_start - clip.start) / Math.max(0.01, clip.end - clip.start)) * 100}%`, right: `${((clip.end - clip.voice_end) / Math.max(0.01, clip.end - clip.start)) * 100}%` }} />
          <span>{index + 1}</span>
        </div>
      ))}
      {path && (
        <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
          <polygon points={`${path} ${mirror}`} />
        </svg>
      )}
      <div className={`cr-reel-head ${playing ? 'on' : ''}`} style={{ left: `${Math.min(100, (time / total) * 100)}%` }} />
    </div>
  );
}

function TransitionBar({ clip, hasBed, onChange }: { clip: ShortClip; hasBed: boolean; onChange: (transition: { kind: Transition; ms: number }) => void }) {
  const [ms, setMs] = useState(clip.transition.ms);
  useEffect(() => setMs(clip.transition.ms), [clip.transition.ms]);
  const kind = clip.transition.kind;
  return (
    <div className="cr-transition">
      <div className="segmented small" role="radiogroup" aria-label="How this clip comes in">
        {(Object.keys(TRANSITION_LABELS) as Transition[]).map((item) => (
          <button key={item} type="button" className={kind === item ? 'active' : ''} disabled={item === 'music' && !hasBed}
            title={item === 'music' && !hasBed ? 'Choose music for the short first' : TRANSITION_HINTS[item]}
            onClick={() => onChange({ kind: item, ms: TRANSITION_MS[item] })}>{TRANSITION_LABELS[item]}</button>
        ))}
      </div>
      <label className="cr-transition-ms" title="Silence between the last word before and the first word after">
        <input type="range" min={0} max={4000} step={50} value={ms} onChange={(event) => setMs(Number(event.target.value))}
          onPointerUp={() => ms !== clip.transition.ms && onChange({ kind, ms })} onKeyUp={() => ms !== clip.transition.ms && onChange({ kind, ms })} />
        <span>{(ms / 1000).toFixed(2)} s between the voices</span>
      </label>
      <span className="studio-hint">{TRANSITION_HINTS[kind]}</span>
    </div>
  );
}

function Level({ label, value, min, max, onCommit, title }: { label: string; value: number; min: number; max: number; onCommit: (value: number) => void; title?: string }) {
  const [current, setCurrent] = useState(value);
  useEffect(() => setCurrent(value), [value]);
  const commit = () => { if (current !== value) onCommit(current); };
  return (
    <label className="cr-level" title={title}>
      <span>{label}</span>
      <input type="range" min={min} max={max} step={1} value={current} onChange={(event) => setCurrent(Number(event.target.value))} onPointerUp={commit} onKeyUp={commit} />
      <em>{current > 0 ? '+' : ''}{current} dB</em>
    </label>
  );
}

function ClipCard({ work, shortId, clip, index, count, saving, onPatch, onGrow, onMove, onRemove, onPlay }: {
  work: Work; shortId: string; clip: ShortClip; index: number; count: number; saving: boolean; onPatch: (body: Record<string, unknown>) => void;
  onGrow: (side: 'before' | 'after', by: 1 | -1) => void; onMove: (to: number) => void; onRemove: () => void; onPlay: () => void;
}) {
  const [cutting, setCutting] = useState(false);
  const [words, setWords] = useState<ClipWords[] | null>(null);
  const [mode, setMode] = useState<'start' | 'end'>('start');
  const heard = clip.passages.filter((passage) => !passage.left_out);
  const firstHeard = heard[0]?.id;
  const lastHeard = heard[heard.length - 1]?.id;
  const placed = clip.placed;
  const openCutting = async () => {
    if (cutting) { setCutting(false); return; }
    setCutting(true);
    try {
      setWords((await creatorApi.clipWords(work.id, shortId, clip.id)).passages);
    } catch {
      setWords([]);
    }
  };
  useEffect(() => { if (cutting) void creatorApi.clipWords(work.id, shortId, clip.id).then((result) => setWords(result.passages)).catch(() => undefined); }, [clip.from, clip.to, clip.skip.join(','), cutting, work.id, shortId, clip.id]);
  const toggle = (id: string) => {
    const skip = clip.skip.includes(id) ? clip.skip.filter((item) => item !== id) : [...clip.skip, id];
    if (clip.passages.every((passage) => skip.includes(passage.id))) return;
    onPatch({ skip });
  };
  const state = clip.state;
  const stateTone = state.state === 'changed' && !state.kept ? 'warn' : state.state === 'gone' ? 'fail' : state.state === 'pending' ? 'stale' : 'okay';
  const singleLine = firstHeard === lastHeard;
  const wordsOf = (id: string) => words?.find((item) => item.passage === id);
  return (
    <article className="cr-clip" style={{ ['--clip' as string]: CLIP_COLOURS[index % CLIP_COLOURS.length] }}>
      <header className="cr-clip-head">
        <button type="button" className="cr-clip-index" onClick={onPlay} title="Play the short from this clip"><span>{index + 1}</span><Play size={11} /></button>
        <div className="cr-clip-title">
          <strong>{clip.part_title ?? clip.part}</strong>
          <small>
            {placed ? formatClock(placed.voice_end - placed.voice_start) : '–'} of voices
            {clip.recording ? ` · from mix ${clip.recording.cut.replace('c', '#')}${clip.recording.preview ? ' (preview)' : ''}` : ''}
          </small>
        </div>
        <span className={`cr-flag ${stateTone}`} title={state.reasons.join(' ') || undefined}>{state.kept ? 'kept as made' : STATE_WORDS[state.state] ?? state.state}</span>
        <div className="cr-clip-tools">
          <button type="button" className="cr-icon-button" disabled={index === 0 || saving} title="Earlier" aria-label="Move earlier" onClick={() => onMove(index - 1)}><ArrowUp size={13} /></button>
          <button type="button" className="cr-icon-button" disabled={index === count - 1 || saving} title="Later" aria-label="Move later" onClick={() => onMove(index + 1)}><ArrowDown size={13} /></button>
          <button type="button" className="cr-icon-button" disabled={count === 1 || saving} title="Remove this clip" aria-label="Remove this clip" onClick={onRemove}><X size={13} /></button>
        </div>
      </header>
      {clip.around.before && (
        <button type="button" className="cr-clip-grow" disabled={saving} onClick={() => onGrow('before', 1)} title="Take in the passage before">
          <Plus size={11} /> <b>{clip.around.before.speaker}</b> {passageQuote(clip.around.before.text, 90)}
        </button>
      )}
      <ol className="cr-clip-lines">
        {clip.passages.map((passage) => {
          const isFirst = passage.id === firstHeard;
          const isLast = passage.id === lastHeard;
          const list = cutting && (isFirst || isLast) ? wordsOf(passage.id) : undefined;
          return (
            <li key={passage.id} className={passage.left_out ? 'out' : ''}>
              <input type="checkbox" checked={!passage.left_out} disabled={saving || (heard.length === 1 && !passage.left_out)}
                title={passage.left_out ? 'Left out: bring it back' : 'Heard: leave it out (only where the meaning stays)'} onChange={() => toggle(passage.id)} />
              <b>{passage.role === 'speech' || passage.role === 'thought' ? passage.speaker : 'Narrator'}</b>
              {list ? (
                <span className="cr-words">
                  {list.words.map((word, k) => {
                    const before = isFirst && k < clip.start_word;
                    const after = isLast && clip.end_word != null && k > clip.end_word;
                    return (
                      <button key={`${word}-${k}`} type="button" className={`${before || after ? 'cut' : ''} ${list.measured[k] ? '' : 'estimated'}`}
                        disabled={saving}
                        title={singleLine ? (mode === 'start' ? 'Start here' : 'End here') : isFirst ? 'Start here' : 'End here'}
                        onClick={() => {
                          const startHere = singleLine ? mode === 'start' : isFirst;
                          onPatch(startHere ? { start_word: k } : { end_word: k === list.words.length - 1 ? null : k });
                        }}>{word}</button>
                    );
                  })}
                </span>
              ) : <span>{passageQuote(passage.text, 600)}</span>}
            </li>
          );
        })}
      </ol>
      {clip.around.after && (
        <button type="button" className="cr-clip-grow" disabled={saving} onClick={() => onGrow('after', 1)} title="Take in the passage after">
          <Plus size={11} /> <b>{clip.around.after.speaker}</b> {passageQuote(clip.around.after.text, 90)}
        </button>
      )}
      <div className="cr-clip-trim">
        {heard.length > 1 && <button type="button" className="cr-chip" disabled={saving} onClick={() => onGrow('before', -1)}>− first passage</button>}
        <button type="button" className={`cr-chip ${cutting ? 'active' : ''}`} onClick={() => void openCutting()}><Scissors size={11} /> Start or end inside a line</button>
        {cutting && singleLine && (
          <span className="segmented small">
            <button type="button" className={mode === 'start' ? 'active' : ''} onClick={() => setMode('start')}>click sets the start</button>
            <button type="button" className={mode === 'end' ? 'active' : ''} onClick={() => setMode('end')}>click sets the end</button>
          </span>
        )}
        {clip.end_word != null && (
          <span className="segmented small" title="At the last word: stop between two words, or let the line go on and fade away (a teaser that leaves you hanging)">
            {[{ value: 0, label: 'stop at the word' }, { value: 1.5, label: 'fade out 1.5 s' }, { value: 3, label: 'fade out 3 s' }].map((option) => (
              <button key={option.value} type="button" className={(clip.end_fade ?? 0) === option.value ? 'active' : ''} disabled={saving}
                onClick={() => onPatch({ end_fade: option.value || null })}>{option.label}</button>
            ))}
          </span>
        )}
        {(clip.start_word > 0 || clip.end_word != null) && <button type="button" className="cr-chip" disabled={saving} onClick={() => onPatch({ start_word: 0, end_word: null })}>whole lines again</button>}
        {heard.length > 1 && <button type="button" className="cr-chip" disabled={saving} onClick={() => onGrow('after', -1)}>− last passage</button>}
      </div>
      {cutting && words && words.some((item) => item.estimated) && <p className="studio-hint">Word times of a line marked dotted are estimated (its take is not aligned): listen to the cut.</p>}
      <div className="cr-clip-layers">
        <label className={`cr-toggle ${placed && !placed.music && clip.keep_music ? 'none' : ''}`} title="The music that played under this passage in the chapter">
          <input type="checkbox" checked={clip.keep_music} disabled={saving} onChange={() => onPatch({ keep_music: !clip.keep_music })} /> Scene music
        </label>
        <label className="cr-toggle" title="The places and sounds of the chapter's sound design under this passage">
          <input type="checkbox" checked={clip.keep_sound} disabled={saving} onChange={() => onPatch({ keep_sound: !clip.keep_sound })} /> Places &amp; sounds
        </label>
        {(clip.keep_music || clip.keep_sound) && <Level label="under the voices" value={clip.layers_db} min={-24} max={9} onCommit={(layers_db) => onPatch({ layers_db })} title="The scene's music and sound against its voices" />}
        <Level label="clip" value={clip.gain_db} min={-12} max={12} onCommit={(gain_db) => onPatch({ gain_db })} title="The whole clip against the others" />
      </div>
    </article>
  );
}

function ShortMusic({ view, saving, onChange }: { view: ShortView; saving: boolean; onChange: (bed: Record<string, unknown>) => void }) {
  const bed = view.short.bed;
  const [intro, setIntro] = useState(bed.intro_s);
  const [outro, setOutro] = useState(bed.outro_s);
  useEffect(() => { setIntro(bed.intro_s); setOutro(bed.outro_s); }, [bed.intro_s, bed.outro_s]);
  return (
    <section className="studio-card">
      <h3><Music size={14} /> Music</h3>
      <Field label="Under the whole short" hint={view.tracks.length ? 'A theme of this work, ducked under the voices. The scenes’ own music steps back for it.' : 'This work has no music yet: import a theme in the Sound tab.'}>
        <select value={bed.track ?? ''} disabled={saving || view.tracks.length === 0}
          onChange={(event) => onChange({ track: event.target.value || null, ...(event.target.value && !bed.track ? { intro_s: 1.2, outro_s: 2.5 } : {}) })}>
          <option value="">No music of its own</option>
          {view.tracks.map((track) => <option key={track.id} value={track.id}>{track.title}</option>)}
        </select>
      </Field>
      {bed.track && (
        <>
          <div className="segmented small">
            {(['low', 'medium', 'high'] as const).map((level) => (
              <button key={level} type="button" className={bed.level === level ? 'active' : ''} disabled={saving} onClick={() => onChange({ level })}>{level}</button>
            ))}
          </div>
          <label className="cr-level">
            <span>alone first</span>
            <input type="range" min={0} max={6} step={0.25} value={intro} onChange={(event) => setIntro(Number(event.target.value))} onPointerUp={() => intro !== bed.intro_s && onChange({ intro_s: intro })} />
            <em>{intro.toFixed(1)} s</em>
          </label>
          <label className="cr-level">
            <span>after the last words</span>
            <input type="range" min={0} max={8} step={0.25} value={outro} onChange={(event) => setOutro(Number(event.target.value))} onPointerUp={() => outro !== bed.outro_s && onChange({ outro_s: outro })} />
            <em>{outro.toFixed(1)} s</em>
          </label>
        </>
      )}
    </section>
  );
}

function ShortExport({ work, shortId, view, act, notify, videoJob, onFormat, onDone }: {
  work: Work; shortId: string; view: ShortView; act: Act; notify: (message: string) => void; videoJob: CreatorJob | undefined;
  onFormat: (format: ShortFormat) => void; onDone: () => void;
}) {
  const [working, setWorking] = useState<string | null>(null);
  const render = view.render;
  const files = useMemo(() => {
    const out: Array<{ cut: string; file: ExportFile; newest: boolean }> = [];
    for (const item of view.renders) for (const file of item.files) out.push({ cut: item.id, file, newest: item.id === render?.id });
    return out;
  }, [view.renders, render?.id]);
  if (!render) return null;
  const run = async (formats: string[], label: string, download: boolean) => {
    setWorking(label);
    const result = await act(() => creatorApi.exportShort(work.id, shortId, formats));
    setWorking(null);
    if (!result) return;
    onDone();
    const wanted = result.files.find((file) => formats.includes(file.kind)) ?? result.files[0];
    if (download && wanted) window.location.assign(shortFileUrl(work.id, shortId, result.cut, wanted.name, true));
    else notify(`${result.files.length} file${result.files.length === 1 ? '' : 's'} ready.`);
  };
  const busyVideo = videoJob?.status === 'running';
  return (
    <section className="studio-card">
      <h3><Download size={14} /> Export</h3>
      <div className="cr-chip-row">
        <Button variant="primary" disabled={!!working} onClick={() => void run(['mp3'], 'mp3', true)}>{working === 'mp3' ? <LoaderCircle className="spin" size={13} /> : <FileAudio size={13} />} MP3</Button>
        <Button disabled={!!working} onClick={() => void run(['wav'], 'wav', true)}>WAV</Button>
        <Button disabled={!!working} onClick={() => void run(['srt', 'vtt'], 'srt', true)} title="Subtitles with word times where the takes are aligned">Subtitles</Button>
        <Button variant="ghost" disabled={!!working} onClick={() => void run(['manifest', 'transcript'], 'manifest', false)} title="Which passage of which chapter is heard when">Production file</Button>
      </div>
      <div className="cr-video-row">
        <select value={view.short.format} onChange={(event) => onFormat(event.target.value as ShortFormat)} disabled={busyVideo}>
          {(Object.keys(FORMAT_LABELS) as ShortFormat[]).map((format) => <option key={format} value={format}>{FORMAT_LABELS[format]}</option>)}
        </select>
        <Button disabled={busyVideo} onClick={() => void act(() => creatorApi.shortVideo(work.id, shortId, view.short.format))}>
          {busyVideo ? <LoaderCircle className="spin" size={13} /> : <Film size={13} />} Video
        </Button>
        {busyVideo && <Button variant="ghost" onClick={() => void act(() => creatorApi.cancelJob(videoJob.id))}><X size={13} /> Stop</Button>}
      </div>
      {busyVideo && <p className="studio-hint">{videoJob.message}</p>}
      {videoJob?.status === 'failed' && <p className="cr-error">{videoJob.error}</p>}
      <p className="studio-hint">Headline at the top, captions word by word, the end card at the end. Subtitles travel with it (.srt).</p>
      {files.length > 0 && (
        <ul className="cr-files">
          {files.map(({ cut, file, newest }) => (
            <li key={`${cut}-${file.name}`} className={newest ? '' : 'older'}>
              <a href={shortFileUrl(work.id, shortId, cut, file.name, true)}><Download size={13} /> {file.name}</a>
              <span>{file.kind} · {formatBytes(file.bytes)}{newest ? '' : ' · an earlier version'}</span>
            </li>
          ))}
        </ul>
      )}
      {render.credits.some((credit) => credit.credit) && (
        <div className="cr-credits">
          <strong>Credits this short owes</strong> (written beside every export):
          <ul>{render.credits.filter((credit) => credit.credit).map((credit) => <li key={credit.credit as string}>{credit.credit}</li>)}</ul>
        </div>
      )}
      {work.characters.some((character) => character.voice?.kind === 'cloned') && <p className="studio-hint">This production uses cloned voices. Keep a visible note when you publish it.</p>}
    </section>
  );
}

/** What every new short of this work starts with: the book's look and sound for its teasers. Each short can change
 * all of it for itself. */
function ShortStyleEditor({ work, view, act, onChanged }: { work: Work; view: MomentsView; act: Act; onChanged: () => void }) {
  const style = view.style;
  const set = (patch: Parameters<typeof creatorApi.updateShortStyle>[1]) => void act(() => creatorApi.updateShortStyle(work.id, patch)).then(onChanged);
  const track = view.tracks.find((item) => item.id === style.track);
  return (
    <details className="cr-details cr-short-style">
      <summary>
        How new shorts start · {FORMAT_LABELS[style.format]} · {track ? `♪ ${track.title}` : 'no music of their own'} · {style.target ? `${style.target.min}-${style.target.max} s` : 'length: the material decides'}
      </summary>
      <div className="cr-form-grid">
        <Field label="Format of the video">
          <select value={style.format} onChange={(event) => set({ format: event.target.value as ShortFormat })}>
            {(Object.keys(FORMAT_LABELS) as ShortFormat[]).map((format) => <option key={format} value={format}>{FORMAT_LABELS[format]}</option>)}
          </select>
        </Field>
        <Field label="Music under every short" hint={view.tracks.length ? undefined : 'Import a theme in the Sound tab first.'}>
          <select value={style.track ?? ''} disabled={!view.tracks.length} onChange={(event) => set({ track: event.target.value || null })}>
            <option value="">None (the scenes keep their own)</option>
            {view.tracks.map((item) => <option key={item.id} value={item.id}>{item.title}</option>)}
          </select>
        </Field>
        <Field label="End card" hint="Shown under the title at the end of every video, e.g. where to hear the whole story.">
          <InlineText value={style.end_card} placeholder={work.title} onSave={(end_card) => set({ end_card })} />
        </Field>
        <Field label="Length to aim at">
          <select value={style.target ? `${style.target.min}-${style.target.max}` : ''}
            onChange={(event) => { if (!event.target.value) { set({ target: null }); return; } const [min, max] = event.target.value.split('-').map(Number); set({ target: { min, max } }); }}>
            <option value="">The material decides</option>
            {LENGTH_PRESETS.slice(1).map((preset) => preset.value && <option key={preset.label} value={`${preset.value.min}-${preset.value.max}`}>{preset.label}</option>)}
          </select>
        </Field>
      </div>
      <p className="studio-hint">Ideas of the director bring their own music and length; everything stays editable in each short.</p>
    </details>
  );
}

/** The button the script shows while the mix plays: keep what is heard now as a moment. */
export function MarkButton({ disabled, onMark }: { disabled: boolean; onMark: () => void }) {
  return (
    <Button variant="ghost" disabled={disabled} onClick={onMark} title="Keep what you just heard as a moment (M). Press again on the next lines to take them in too.">
      <Bookmark size={14} /> Moment <kbd>M</kbd>
    </Button>
  );
}
