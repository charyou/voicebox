import { BookOpen, Check, ChevronRight, Ear, FileText, LoaderCircle, Merge, Play, Scale, Sparkles, Trash2, Users, WandSparkles } from 'lucide-react';
import { useCallback, useEffect, useMemo, useState } from 'react';
import { Button, Field, Notice, Pill } from './components';
import { BOOK_ROLE_LABELS, CHAPTER_STAGE_LABELS, creatorApi, cutFileUrl, formatClock, nextBookStep, takeUrl } from './creator';
import type { BookRole, BookView, ChapterState, CreatorJob, Work } from './creator';
import { InlineText } from './creatorWidgets';

type Act = <T>(operation: () => Promise<T>) => Promise<T | null>;

/** The book as a production (ADR-0018): how it was understood, where each chapter stands, the one next step. */
export function BookTab({ work, act, notify, busy, assistantReady, open, jobs }: {
  work: Work; act: Act; notify: (message: string) => void; busy: boolean; assistantReady: boolean;
  open: (part: string, tab?: 'script' | 'cast' | 'music') => void; jobs: CreatorJob[];
}) {
  const [view, setView] = useState<BookView | null>(null);
  const [query, setQuery] = useState('');
  const [limit, setLimit] = useState(40);
  const finished = jobs.filter((job) => job.status !== 'running').map((job) => job.id).join(',');
  const load = useCallback(() => creatorApi.book(work.id).then(setView).catch((error: Error) => notify(error.message)), [work.id, notify]);
  useEffect(() => { void load(); }, [load, work.updated_at, finished]);
  if (!view) return <div className="cr-loading"><LoaderCircle className="spin" size={18} /> Opening the book…</div>;
  const book = view.book;
  const collection = book.form === 'collection';
  const noun = collection ? 'tale' : 'chapter';
  const update = (patch: Parameters<typeof creatorApi.updateBook>[1]) => void act(() => creatorApi.updateBook(work.id, patch)).then((result) => { if (result) setView(result as BookView); });
  const entry = (id: string, patch: Parameters<typeof creatorApi.updateEntry>[2]) => void act(() => creatorApi.updateEntry(work.id, id, patch)).then((result) => { if (result) setView(result as BookView); });
  const chapters = book.chapters;
  const filtered = query.trim() ? chapters.filter((chapter) => chapter.title.toLowerCase().includes(query.trim().toLowerCase())) : chapters;
  const minutes = chapters.reduce((sum, chapter) => sum + chapter.minutes, 0);
  const counts = Object.fromEntries((['imported', 'prepared', 'previewed', 'produced', 'approved'] as const).map((stage) => [stage, chapters.filter((c) => c.stage === stage).length]));
  const unsure = book.items.filter((item) => !item.sure);

  return (
    <div className="cr-book">
      <section className="cr-book-head studio-card">
        <div className="cr-book-cover"><BookOpen size={28} /></div>
        <div className="cr-book-title">
          <span className="eyebrow">{book.format.toUpperCase()} · {(book.meta.language || work.language).toUpperCase()} · imported {new Date(book.imported_at).toLocaleDateString()}</span>
          <h2>{work.title}</h2>
          <p>{(book.meta.creators ?? []).join(', ') || 'Author unknown'}{(book.meta.translators ?? []).length ? ` · translated by ${book.meta.translators!.join(', ')}` : ''}</p>
          <p className="cr-book-stats">
            {chapters.length} {noun}{chapters.length === 1 ? '' : 's'} · about {minutes >= 90 ? `${(minutes / 60).toFixed(1)} h` : `${Math.round(minutes)} min`} of audio
            {counts.approved ? ` · ${counts.approved} approved` : ''}{counts.produced ? ` · ${counts.produced} produced` : ''}
            {(counts.prepared || 0) + (counts.previewed || 0) ? ` · ${(counts.prepared || 0) + (counts.previewed || 0)} prepared` : ''}
          </p>
        </div>
        <div className="cr-book-form">
          <Field label="What kind of book" hint={collection
            ? 'Independent stories: each tale gets its own cast; one storyteller and the settings are shared. Voices of earlier tales are offered as an ensemble.'
            : 'One continuous story: one cast for all chapters, every chapter directed in the knowledge of the whole book.'}>
            <select value={book.form} onChange={(event) => update({ form: event.target.value as 'novel' | 'collection' })}>
              <option value="novel">A novel (one story in chapters)</option>
              <option value="collection">A collection (independent stories)</option>
            </select>
          </Field>
          <small className="cr-muted">{book.form_by === 'author' ? 'Your choice.' : `Recognised: ${book.form_why}.`}</small>
          {book.reading && !collection && (
            <small className="cr-muted">
              Read {new Date(book.reading.at).toLocaleDateString()}: {book.reading.people} people who speak.{' '}
              <button type="button" className="cr-link" disabled={busy || !assistantReady}
                title="Read every chapter again (chapters read before are not sent again). What only the reading made is replaced; voices, lines and your edits stay."
                onClick={() => void act(() => creatorApi.readBook(work.id)).then(load)}>Read again</button>
            </small>
          )}
        </div>
      </section>

      <NextStep view={view} work={work} act={act} busy={busy} assistantReady={assistantReady} open={open} onChanged={load} working={jobs.find((job) => job.status === 'running')} />

      {(work.vision?.chosen || work.vision?.options?.length) && <Staging work={work} busy={busy} assistantReady={assistantReady} act={act} onPick={(vision) => update({ vision })} />}

      {unsure.length > 0 && <InitialsCheck view={view} work={work} act={act} onChanged={setView} />}

      <section className="cr-book-section">
        <div className="cr-section-head">
          <div><h2>{collection ? 'Tales' : 'Chapters'}</h2><p>{collection
            ? 'Choose a tale and prepare it when you want to produce it. Nothing is read, cast or recorded before that.'
            : 'One chapter after the other: each is prepared, previewed and produced when you say so, with the cast and the knowledge of the chapters before.'}</p></div>
          {chapters.length > 12 && <input className="cr-book-search" value={query} placeholder={`Find a ${noun}`} onChange={(event) => { setQuery(event.target.value); setLimit(40); }} />}
        </div>
        <ol className="cr-chapters">
          {filtered.slice(0, limit).map((chapter) => (
            <ChapterRow key={chapter.part} chapter={chapter} number={chapters.indexOf(chapter) + 1} work={work} act={act} busy={busy} open={open} people={book.people} />
          ))}
        </ol>
        {filtered.length > limit && <Button variant="ghost" onClick={() => setLimit(limit + 80)}>Show more ({filtered.length - limit})</Button>}
      </section>

      {!collection && book.people.length > 0 && <People view={view} work={work} open={open} />}

      <Rules view={view} work={work} act={act} busy={busy} assistantReady={assistantReady} onChanged={load} />

      <details className="cr-book-section cr-details">
        <summary>How the book was cut ({book.entries.length} pieces, {book.entries.filter((e) => e.include).length} in the production)</summary>
        <p className="studio-hint">Front and back matter (contents, imprint, notes) are not read by default. Include a piece to make it a {noun}; join two pieces that belong together. Nothing is lost: every piece keeps its text.</p>
        <table className="cr-entries">
          <thead><tr><th>In</th><th>Piece</th><th>What it is</th><th>Length</th><th /></tr></thead>
          <tbody>
            {book.entries.map((item, index) => (
              <tr key={item.id} className={item.include ? '' : 'out'}>
                <td><input type="checkbox" checked={item.include} disabled={busy} onChange={(event) => entry(item.id, { include: event.target.checked })} aria-label={`Include ${item.title}`} /></td>
                <td>{item.group && <small className="cr-muted">{item.group} · </small>}<InlineText value={item.title} onSave={(title) => entry(item.id, { title })} /><small className="cr-muted" title={item.why}> · {item.why}</small></td>
                <td>
                  <select value={item.role} onChange={(event) => entry(item.id, { role: event.target.value as BookRole })}>
                    {(Object.keys(BOOK_ROLE_LABELS) as BookRole[]).map((role) => <option key={role} value={role}>{BOOK_ROLE_LABELS[role]}</option>)}
                  </select>
                </td>
                <td>{item.words.toLocaleString()} words</td>
                <td>{index + 1 < book.entries.length && <button type="button" className="cr-link" disabled={busy} title="This piece and the next are one chapter" onClick={() => entry(item.id, { merge_next: true })}><Merge size={12} /> join next</button>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>

      <details className="cr-book-section cr-details">
        <summary>Source and rights (for a later publication)</summary>
        <p className="studio-hint">Kept with the book and its exports. Nothing here is checked: whether a text may be published is your decision.</p>
        <div className="cr-form-grid two">
          {([['title', 'Title as published'], ['publisher', 'Publisher or source edition'], ['date', 'Date'], ['source', 'Where the text comes from'],
            ['edition', 'Edition or translation'], ['rights', 'Rights (e.g. public domain)']] as const).map(([key, label]) => (
            <Field key={key} label={label}><InlineText value={String(book.meta[key] ?? '')} placeholder="-" onSave={(value) => update({ meta: { [key]: value } })} /></Field>
          ))}
          <Field label="Authors"><InlineText value={(book.meta.creators ?? []).join(', ')} placeholder="-" onSave={(value) => update({ meta: { creators: value.split(',').map((v) => v.trim()).filter(Boolean) } })} /></Field>
          <Field label="Translators"><InlineText value={(book.meta.translators ?? []).join(', ')} placeholder="-" onSave={(value) => update({ meta: { translators: value.split(',').map((v) => v.trim()).filter(Boolean) } })} /></Field>
        </div>
      </details>
    </div>
  );
}

function NextStep({ view, work, act, busy, assistantReady, open, onChanged, working }: {
  view: BookView; work: Work; act: Act; busy: boolean; assistantReady: boolean; open: (part: string, tab?: 'script' | 'cast' | 'music') => void; onChanged: () => void;
  working?: CreatorJob;
}) {
  const step = nextBookStep(view);
  const [preview, setPreview] = useState(true);
  const [sound, setSound] = useState(false);
  const [note, setNote] = useState('');
  const chapter = step.chapter;
  const reviewing = work.settings.cast_review !== 'auto';
  if (working) {
    return (
      <section className="cr-next studio-card working">
        <span className="eyebrow">Working</span>
        <p className="cr-next-working"><LoaderCircle className="spin" size={14} /> {working.title}{working.message ? `: ${working.message}` : ''}</p>
        <p>The next step appears here when it is done. You can leave this page; the work goes on in Studio.</p>
      </section>
    );
  }
  return (
    <section className={`cr-next studio-card ${step.kind}`}>
      <span className="eyebrow">Next step</span>
      {step.kind === 'read' && (
        <>
          <h3>Let the director read the book</h3>
          <p>One pass over every chapter finds the people who speak, how each of them develops from chapter to chapter, places and motifs. Nothing is recorded; it costs one assistant call per chapter. Every chapter is then directed in the knowledge of the whole book, and voices fit the whole arc.</p>
          <input className="cr-next-note" value={note} placeholder="Optional: your idea for this production (“warm and funny, a charming old storyteller - the ghosts stay uncanny”)"
            onChange={(event) => setNote(event.target.value)} />
          <div className="cr-row-actions">
            <Button variant="primary" disabled={busy || !assistantReady} onClick={() => void act(() => creatorApi.readBook(work.id, note.trim() ? { intention: note } : {})).then(onChanged)}><BookOpen size={15} /> Read the book</Button>
            {chapter && <Button disabled={busy} onClick={() => void act(() => creatorApi.prepare(work.id, chapter.part, { preview, sound })).then(onChanged)}>Skip: prepare “{chapter.title}” now</Button>}
          </div>
          {!assistantReady && <Notice tone="warning">Reading needs the assistant (top right).</Notice>}
        </>
      )}
      {step.kind === 'prepare' && chapter && (
        <>
          <h3>Prepare “{chapter.title}”</h3>
          <p>The director interprets the {step.noun} line by line with what it knows of the book, proposes voices for the people who speak in it{preview ? ', and records a preview of about a minute' : ''}. You hear the voices and the preview before the whole {step.noun} is produced.</p>
          <div className="cr-next-options">
            <label className="cr-check-row"><input type="checkbox" checked={preview} onChange={(event) => setPreview(event.target.checked)} /> <Ear size={13} /> Record a preview (about a minute, chosen by the director)</label>
            <label className="cr-check-row"><input type="checkbox" checked={sound} disabled={!assistantReady} onChange={(event) => setSound(event.target.checked)} /> Plan places and sounds too</label>
            <input className="cr-next-note" value={note} placeholder="A note for this chapter (optional)" onChange={(event) => setNote(event.target.value)} />
          </div>
          <div className="cr-row-actions">
            <Button variant="primary" disabled={busy} onClick={() => void act(() => creatorApi.prepare(work.id, chapter.part, { preview, sound, note })).then(onChanged)}><Sparkles size={15} /> Prepare</Button>
            <Button disabled={busy} title="Interpret, cast and produce the whole chapter without stopping for your review"
              onClick={() => void act(() => creatorApi.prepare(work.id, chapter.part, { auto: true, sound, note })).then(onChanged)}><WandSparkles size={15} /> Prepare and produce at once</Button>
          </div>
        </>
      )}
      {step.kind === 'review' && chapter && (
        <>
          <h3>Listen before the whole {step.noun} is produced</h3>
          {chapter.preview?.cut && (
            <div className="cr-next-preview">
              <audio controls preload="none" src={cutFileUrl(work.id, chapter.part, chapter.preview.cut, 'master.wav')} />
              <span>Preview · {chapter.preview.why}{chapter.preview.duration ? ` · ${formatClock(chapter.preview.duration)}` : ''}</span>
            </div>
          )}
          <p>
            {chapter.proposed.length > 0 && reviewing
              ? `${chapter.proposed.length} voice${chapter.proposed.length === 1 ? ' is' : 's are'} proposed for this ${step.noun}. Hear them in the cast, change any of them, or keep them all. `
              : 'The voices are cast. '}
            Notes go to the director in the script (“this voice is too old”, “Mrs. Dursley is missing”, “this is a thought”).
          </p>
          <div className="cr-row-actions">
            {chapter.proposed.length > 0 && <Button onClick={() => open(chapter.part, 'cast')}><Users size={15} /> Hear the cast</Button>}
            {chapter.proposed.length > 0 && <Button disabled={busy} onClick={() => void act(() => creatorApi.approveCast(work.id, chapter.part)).then(onChanged)}><Check size={15} /> Keep these voices</Button>}
            <Button onClick={() => open(chapter.part)}><FileText size={15} /> Open the script</Button>
            <Button disabled={busy} onClick={() => void act(() => creatorApi.preview(work.id, chapter.part)).then(onChanged)} title="Record another preview after a change"><Ear size={15} /> New preview</Button>
            <Button variant="primary" disabled={busy || chapter.unvoiced.length > 0} onClick={() => void act(() => creatorApi.produce(work.id, chapter.part)).then(onChanged)}>
              <WandSparkles size={15} /> Produce the {step.noun}
            </Button>
          </div>
          {chapter.unvoiced.length > 0 && <Notice tone="warning">{chapter.unvoiced.length} speaker{chapter.unvoiced.length === 1 ? ' has' : 's have'} no voice yet: cast them first.</Notice>}
        </>
      )}
      {step.kind === 'approve' && chapter && (
        <>
          <h3>Listen to “{chapter.title}” and approve it</h3>
          <p>The {step.noun} is produced{chapter.duration ? ` (${formatClock(chapter.duration)})` : ''}{chapter.flagged ? `; ${chapter.flagged} take${chapter.flagged === 1 ? ' is' : 's are'} marked for your ears` : ''}. Approve it when you are happy: the next {step.noun} starts from this cast and this direction. An approved {step.noun} that changes later says so.</p>
          <div className="cr-row-actions">
            <Button onClick={() => open(chapter.part)}><Play size={15} /> Listen in the script</Button>
            <Button variant="primary" disabled={busy} onClick={() => void act(() => creatorApi.approvePart(work.id, chapter.part)).then(onChanged)}><Check size={15} /> Approve</Button>
          </div>
        </>
      )}
      {step.kind === 'choose' && (
        <>
          <h3>Choose a tale</h3>
          <p>This is a collection: each tale is prepared on its own, when you want it. Pick one below - a short one is a good first test of the storyteller and the ensemble.</p>
        </>
      )}
      {step.kind === 'done' && (
        <>
          <h3>Every {step.noun} is approved</h3>
          <p>Export each {step.noun} from its Export tab. A change to the cast later marks the {step.noun}s it touches.</p>
        </>
      )}
    </section>
  );
}

/** How this production stages the book - apart from what the book is (ADR-0018). The director proposes a few
 * legitimate ways and uses the one it recommends until the author chooses or writes their own. */
function Staging({ work, busy, assistantReady, act, onPick }: {
  work: Work; busy: boolean; assistantReady: boolean; act: Act; onPick: (vision: { choose?: string; intention?: string }) => void;
}) {
  const vision = work.vision ?? {};
  const [intention, setIntention] = useState(vision.intention ?? '');
  const chosen = vision.chosen;
  const others = (vision.options ?? []).filter((option) => option.key !== chosen?.key);
  const narrator = work.characters.find((character) => character.role === 'narrator');
  const heard = vision.auditions ?? {};
  const keep = (generation: string, name: string) => {
    if (!narrator) return;
    const prepared = work.parts.filter((entry) => (entry.segments ?? 0) > 0).length;
    const warning = `The narrator of “${name}” becomes the narrator's voice. The narration of ${prepared} prepared chapter${prepared === 1 ? '' : 's'} is recorded again with it when you produce. Continue?`;
    if (prepared && !window.confirm(warning)) return;
    void act(() => creatorApi.keepVoiceCandidate(work.id, narrator.id, generation));
  };
  // the narrator each staging asks for, speaking the same words: the one voice that carries most of the book
  const listen = (key: string, name: string) => {
    const audition = heard[key];
    if (!audition) return null;
    const current = narrator?.voice?.generation_id === audition.generation;
    return (
      <div className="cr-vision-audition">
        <audio controls preload="none" src={takeUrl(work.id, audition.generation)} />
        {current ? <small className="cr-muted">the narrator's voice now</small>
          : <button type="button" className="cr-link" disabled={busy} onClick={() => keep(audition.generation, name)}>Keep as the narrator's voice</button>}
      </div>
    );
  };
  return (
    <section className="cr-book-section cr-staging">
      <div className="cr-section-head">
        <div><h2>Staging</h2><p>Understanding the book and staging it are two decisions. The same book can be a warm, funny tale or a dark ghost story without changing a word; this is how this production performs it. It guides the telling, the narrator's voice and every chapter prepared from now on.</p></div>
      </div>
      {chosen && (
        <div className="cr-vision chosen">
          <span className="eyebrow">{vision.by === 'author' ? 'Your choice' : 'Proposed by the director'}</span>
          <strong>{chosen.name}</strong>
          <p>{chosen.idea}</p>
          {chosen.narrator && <p className="cr-muted">Narrator: {chosen.narrator}</p>}
          {listen(chosen.key, chosen.name)}
        </div>
      )}
      {others.length > 0 && (
        <div className="cr-visions">
          {others.map((option) => (
            <div key={option.key} className="cr-vision">
              <strong>{option.name}</strong>
              <p>{option.idea}</p>
              {option.narrator && <p className="cr-muted">Narrator: {option.narrator}</p>}
              {(option.gains || option.risks) && <p className="cr-muted">{option.gains}{option.gains && option.risks ? ' · ' : ''}{option.risks ? `Risk: ${option.risks}` : ''}</p>}
              {listen(option.key, option.name)}
              <Button disabled={busy} onClick={() => onPick({ choose: option.key })}>Stage it this way</Button>
            </div>
          ))}
        </div>
      )}
      {(vision.options?.length ?? 0) > 0 && narrator && (
        <div className="cr-row-actions">
          <Button disabled={busy || !assistantReady} onClick={() => void act(() => creatorApi.auditionStagings(work.id))}
            title="Each staging's narrator is designed once and reads the same passage of the book: about a minute of work. Nothing changes until you keep one.">
            <Ear size={14} /> {Object.keys(heard).length ? 'Hear the stagings again' : "Hear each staging's narrator"}
          </Button>
          <span className="studio-hint">The narrator carries about two thirds of an audiobook: the same words in each staging's voice.</span>
        </div>
      )}
      <div className="cr-row-actions">
        <input className="cr-rule-input" value={intention} placeholder="Or say it in your words: “a warm, humorous Christmas tale with a charming elderly narrator - the ghosts stay uncanny”"
          onChange={(event) => setIntention(event.target.value)} />
        <Button disabled={busy || intention.trim() === (vision.intention ?? '')} onClick={() => onPick({ intention })}>{intention.trim() ? 'Use my intention' : 'Back to the proposal'}</Button>
      </div>
      <p className="studio-hint">Chapters prepared before keep their direction until you interpret them again; a narrator voice that no longer fits can be changed in the cast.</p>
    </section>
  );
}

function ChapterRow({ chapter, number, work, act, busy, open, people }: {
  chapter: ChapterState; number: number; work: Work; act: Act; busy: boolean; open: (part: string, tab?: 'script' | 'cast' | 'music') => void;
  people: BookView['book']['people'];
}) {
  const newcomers = people.filter((person) => person.first_part === chapter.part && person.role !== 'narrator');
  return (
    <li className={`cr-chapter ${chapter.stage}`}>
      <span className="cr-chapter-number">{number}</span>
      <button type="button" className="cr-chapter-main" onClick={() => open(chapter.part)}>
        <strong>{chapter.group && <small>{chapter.group} · </small>}{chapter.title}</strong>
        <span>{chapter.summary || `${chapter.words.toLocaleString()} words · about ${Math.max(1, Math.round(chapter.minutes))} min`}</span>
        {newcomers.length > 0 && <span className="cr-chapter-new">New: {newcomers.map((person) => person.name).join(', ')}</span>}
      </button>
      <div className="cr-chapter-state">
        <Pill tone={chapter.stage === 'approved' ? 'success' : chapter.stage === 'produced' ? 'active' : undefined}>{CHAPTER_STAGE_LABELS[chapter.stage]}</Pill>
        {chapter.changed_since_approval && <span className="cr-flag warn" title="Something changed after you approved this chapter">changed since</span>}
        {chapter.proposed.length > 0 && <span className="cr-flag compare" title="Voices proposed and not yet kept">{chapter.proposed.length} voice{chapter.proposed.length === 1 ? '' : 's'} to hear</span>}
        {chapter.unvoiced.length > 0 && <span className="cr-flag warn">{chapter.unvoiced.length} without voice</span>}
        {(chapter.to_record ?? 0) > 0 && chapter.stage !== 'imported' && <small className="cr-muted">{chapter.to_record} to record</small>}
        {chapter.duration ? <small className="cr-muted">{formatClock(chapter.duration)}</small> : null}
        {chapter.running.length > 0 && <LoaderCircle className="spin" size={14} />}
      </div>
      <div className="cr-chapter-actions">
        {chapter.stage === 'imported' && <Button disabled={busy} onClick={() => void act(() => creatorApi.prepare(work.id, chapter.part))}><Sparkles size={14} /> Prepare</Button>}
        {chapter.preview?.cut && chapter.stage !== 'produced' && chapter.stage !== 'approved' && (
          <audio className="cr-chapter-audio" controls preload="none" src={cutFileUrl(work.id, chapter.part, chapter.preview.cut, 'master.wav')} title="Preview" />
        )}
        {chapter.stage === 'produced' && <Button disabled={busy} onClick={() => void act(() => creatorApi.approvePart(work.id, chapter.part))}><Check size={14} /> Approve</Button>}
        <button type="button" className="cr-icon-button" title="Open" onClick={() => open(chapter.part)}><ChevronRight size={16} /></button>
      </div>
    </li>
  );
}

function People({ view, work, open }: { view: BookView; work: Work; open: (part: string, tab?: 'script' | 'cast' | 'music') => void }) {
  const titles = useMemo(() => Object.fromEntries(view.book.chapters.map((chapter, index) => [chapter.part, `${index + 1}`])), [view.book.chapters]);
  const people = view.book.people.filter((person) => person.role !== 'narrator').sort((a, b) => b.chapters.length - a.chapters.length);
  return (
    <details className="cr-book-section cr-details" open={people.length <= 12}>
      <summary>The people of the book ({people.length}){view.book.reading ? '' : ' - read the book to know them all in advance'}</summary>
      <div className="cr-people">
        {people.map((person) => (
          <div key={person.id} className="cr-person">
            <div className="cr-person-head">
              <strong>{person.name}</strong>
              {person.voice ? <small className={person.status === 'proposed' ? 'proposed' : ''}>{person.voice}{person.status === 'proposed' ? ' · proposed' : ''}</small> : <small className="cr-muted">no voice yet</small>}
            </div>
            {person.description && <p>{person.description}</p>}
            {person.accent && <p className="cr-muted">Accent: {person.accent}</p>}
            <div className="cr-person-chapters">
              {person.chapters.map((part) => <button key={part} type="button" className="cr-chip" title="Open this chapter" onClick={() => open(part)}>{titles[part] ?? part}</button>)}
            </div>
            {person.arc.length > 0 && <ol className="cr-arc">{person.arc.map((step) => <li key={step.part}><b>{titles[step.part] ?? step.part}</b> {step.note}</li>)}</ol>}
          </div>
        ))}
      </div>
      {work.characters.some((character) => character.voice?.status === 'proposed') && (
        <p className="studio-hint">Voices are proposed chapter by chapter, when a chapter is prepared: nobody is designed before the chapter that needs them.</p>
      )}
    </details>
  );
}

function Rules({ view, work, act, busy, assistantReady, onChanged }: { view: BookView; work: Work; act: Act; busy: boolean; assistantReady: boolean; onChanged: () => void }) {
  const [text, setText] = useState('');
  const rules = view.book.rules;
  const prepared = view.book.chapters.filter((chapter) => chapter.stage !== 'imported').length;
  return (
    <section className="cr-book-section">
      <div className="cr-section-head">
        <div><h2><Scale size={16} /> Standing rules</h2><p>Corrections that hold for the whole book: the director follows them in every chapter it interprets and in every note. Say “always” or “also in the other chapters” in a note and the director proposes one.</p></div>
      </div>
      <ul className="cr-rules">
        {rules.map((rule) => (
          <li key={rule.id} className={rule.on ? '' : 'off'}>
            <input type="checkbox" checked={rule.on} onChange={(event) => void act(() => creatorApi.updateRule(work.id, rule.id, { on: event.target.checked })).then(onChanged)} aria-label="Rule on" />
            <InlineText value={rule.text} onSave={(value) => void act(() => creatorApi.updateRule(work.id, rule.id, { text: value })).then(onChanged)} />
            <small className="cr-muted">{rule.by === 'director' ? 'from a note' : 'yours'}</small>
            <button type="button" className="cr-icon-button" title="Remove" onClick={() => void act(() => creatorApi.deleteRule(work.id, rule.id)).then(onChanged)}><Trash2 size={13} /></button>
          </li>
        ))}
        {rules.length === 0 && <li className="cr-muted">None yet. Examples: “A single quoted word inside narration is not dialogue.” · “Petunia is Mrs. Dursley, not Mr. Dursley.”</li>}
      </ul>
      <div className="cr-row-actions">
        <input className="cr-rule-input" value={text} placeholder="A rule for the whole book" onChange={(event) => setText(event.target.value)}
          onKeyDown={(event) => { if (event.key === 'Enter' && text.trim()) void act(() => creatorApi.addRule(work.id, text)).then(() => { setText(''); onChanged(); }); }} />
        <Button disabled={!text.trim()} onClick={() => void act(() => creatorApi.addRule(work.id, text)).then(() => { setText(''); onChanged(); })}>Add</Button>
        {rules.some((rule) => rule.on) && prepared > 0 && (
          <Button disabled={busy || !assistantReady} title="The director checks the chapters prepared before the rules and changes what they concern; nothing is recorded"
            onClick={() => void act(() => creatorApi.applyRules(work.id)).then(onChanged)}>Apply to {prepared} prepared chapter{prepared === 1 ? '' : 's'}</Button>
        )}
      </div>
    </section>
  );
}

function InitialsCheck({ view, work, act, onChanged }: { view: BookView; work: Work; act: Act; onChanged: (view: BookView) => void }) {
  const unsure = view.book.items.filter((item) => !item.sure);
  const [letters, setLetters] = useState<Record<string, string>>({});
  return (
    <Notice tone="warning">
      <strong>Check {unsure.length} initial letter{unsure.length === 1 ? '' : 's'}.</strong> This e-book set the first letter of some {view.book.form === 'collection' ? 'tales' : 'chapters'} as a picture. The letter was found from the rest of the book; these are not certain:
      <ul className="cr-initials">
        {unsure.map((item) => (
          <li key={item.image}>
            <input maxLength={1} value={letters[item.image] ?? item.letter} onChange={(event) => setLetters({ ...letters, [item.image]: event.target.value.toUpperCase() })} aria-label="Letter" />
            <span>{item.examples.map((example) => `${(letters[item.image] ?? item.letter)}${example.slice(1)}…`).join(' · ')}</span>
            {item.count > 1 && <small className="cr-muted">{item.count}×</small>}
          </li>
        ))}
      </ul>
      <Button onClick={() => void act(() => creatorApi.fixInitials(work.id, Object.fromEntries(unsure.map((item) => [item.image, letters[item.image] ?? item.letter]))))
        .then((result) => { if (result) onChanged(result as BookView); })}><Check size={14} /> These are right</Button>
    </Notice>
  );
}
