import {
  AudioLines,
  Clapperboard,
  ExternalLink,
  FileAudio,
  MapPin,
  Music,
  Play,
  Plus,
  RefreshCw,
  Scissors,
  Search,
  SlidersHorizontal,
  Sparkles,
  Square,
  Trash2,
  Undo2,
  VolumeX,
  X,
  Zap,
} from 'lucide-react';
import { useEffect, useMemo, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import { Button, Field, Notice, Pill } from './components';
import {
  creatorApi,
  cutFileUrl,
  formatClock,
  LICENCE_LABELS,
  missingSounds,
  partNoun,
  SECTION_LEVEL_LABELS,
  silenceReason,
  soundByScene,
  soundUrl,
  STANCE_HINTS,
  STANCE_LABELS,
  STANCES,
  TIER_LABELS,
  WHERE_LABELS,
} from './creator';
import type { Ambience, Part, Scene, ScoreSection, SectionLevel, SoundAlternative, SoundEntry, SoundEvent, SoundMode, SoundStance, Soundscape, Work } from './creator';
import { InlineText, useAudition } from './creatorWidgets';
import type { Audition } from './creatorWidgets';

type Act = <T>(operation: () => Promise<T>) => Promise<T | null>;
type View = 'scenes' | 'sounds' | 'music';
type Edit = (payload: Record<string, unknown>) => void;

const VIEW_KEY = 'voicebox.studio.creator.sound-view';
// a stance change mixes again by itself when the piece is short enough to wait for (a 43-minute chapter mixes in about
// 17 s; 2026-12-01)
const AUTO_MIX_SECONDS = 90 * 60;

const excerpt = (part: Part, segmentId: string, length = 56) => {
  const text = part.segments.find((segment) => segment.id === segmentId)?.text.replace(/\s+/g, ' ') ?? '';
  return text.length > length ? `${text.slice(0, length)}…` : text;
};

const licence = (value: string | undefined) => (value ? LICENCE_LABELS[value] ?? value.toUpperCase() : '');

/** Sound and music of a part in one place: how much is heard, what happens where and why, and the recordings
 * behind it. Everything here changes the mix only; no voice is recorded again. */
export function SoundTab({ work, part, act, notify, busy, assistantReady, music }: {
  work: Work; part: Part; act: Act; notify: (message: string) => void; busy: boolean; assistantReady: boolean; music: ReactNode;
}) {
  const [view, setViewState] = useState<View>(() => {
    try { const stored = localStorage.getItem(VIEW_KEY); return stored === 'sounds' || stored === 'music' ? stored : 'scenes'; } catch { return 'scenes'; }
  });
  const setView = (next: View) => { setViewState(next); try { localStorage.setItem(VIEW_KEY, next); } catch { /* a preference only */ } };
  const [note, setNote] = useState('');
  const [withMusic, setWithMusic] = useState(false);
  const audition = useAudition();
  const scape = part.soundscape;
  const sounds = useMemo(() => work.sounds ?? [], [work.sounds]);
  const byId = useMemo(() => Object.fromEntries(sounds.map((entry) => [entry.id, entry])), [sounds]);
  const lastCut = part.cuts[part.cuts.length - 1];
  const missing = missingSounds(work, scape);
  const chosen = work.settings.sound;
  const stance: SoundStance = scape?.effective_stance ?? chosen ?? 'off';
  const hasScore = !!part.score?.sections.length;
  const designed = !!scape && (scape.events.length > 0 || scape.ambiences.some((item) => item.sound));
  const heard = scape ? { places: scape.ambiences.filter((item) => item.plays).length, events: scape.events.filter((item) => item.plays).length } : null;
  // what the plan has and the newest mix does not: the usual reason a mix "sounds like voices only"
  const tracked = new Set((part.score?.themes ?? []).filter((theme) => theme.track).map((theme) => theme.id));
  const musicPlanned = !!part.score?.sections.some((section) => section.music && section.theme && tracked.has(section.theme));
  const soundPlanned = stance !== 'off' && !!heard && heard.places + heard.events > 0;
  const lacking = lastCut ? [...(musicPlanned && !part.mix_layers?.music ? ['music'] : []), ...(soundPlanned && !part.mix_layers?.sound ? ['sound design'] : [])] : [];

  const edit: Edit = (payload) => {
    void act(() => creatorApi.updateSoundscape(work.id, part.id, payload)).then((result) => {
      // a sound that was just named has no recording yet: look for it right away
      if (result?.created.length) void act(() => creatorApi.findSounds(work.id, { part: part.id }));
    });
  };
  const showSound = (soundId: string) => {
    setView('sounds');
    window.setTimeout(() => document.getElementById(`cr-snd-${soundId}`)?.scrollIntoView({ behavior: 'smooth', block: 'center' }), 60);
  };
  /** The amount of sound is a filter over the plan: set it, fetch what the fuller plan needs, mix again. */
  const setStance = async (value: SoundStance | 'auto') => {
    if (!(await act(() => creatorApi.updateWork(work.id, { settings: { sound: value } })))) return;
    const fresh = await act(() => creatorApi.part(work.id, part.id));
    if (!fresh || !fresh.part.cuts.length) return;
    const wanted = missingSounds(work, fresh.part.soundscape);
    if (wanted.length) {
      void act(() => creatorApi.findSounds(work.id, { part: part.id }));
    } else if (!fresh.part.cut_current && fresh.part.counts.ok > 0 && (fresh.part.cuts[fresh.part.cuts.length - 1].duration ?? 0) <= AUTO_MIX_SECONDS) {
      void act(() => creatorApi.recut(work.id, part.id));
    }
  };
  // how a new note treats the design there is (ADR-0018): kept unless the note is about it, only added to, only some
  // scenes, or anew - decided by the companion, not left to the director's memory
  const [mode, setMode] = useState<SoundMode>('revise');
  const [scenes, setScenes] = useState<string[]>([]);
  const develop = () => {
    const payload = designed ? { note, mode, ...(mode === 'scenes' ? { scenes } : {}) } : { note, music: withMusic && !note.trim() };
    void act(() => creatorApi.soundIdea(work.id, part.id, payload)).then((started) => { if (started) setNote(''); });
  };

  if (!part.segments.length) return <p className="cr-empty">Interpret the text first: sound and music follow its passages.</p>;
  return (
    <div className="cr-export cr-music cr-sound">
      <section className="studio-card">
        <div className="cr-section-head">
          <div>
            <h2>How “{part.title}” sounds</h2>
            <p>Voices, music, places and sounds are one mix. Change any of them at any time: the mix follows, no voice is recorded again.</p>
          </div>
          {lastCut && !part.cut_current && part.counts.ok > 0 && (
            <Button variant="primary" disabled={busy} onClick={() => void act(() => (missing.length ? creatorApi.findSounds(work.id, { part: part.id }) : creatorApi.recut(work.id, part.id)))}>
              <Scissors size={15} /> Update the mix
            </Button>
          )}
        </div>
        {lastCut && <MixPlayer work={work} part={part} cut={lastCut.id} layers={part.mix_layers} />}
        {lastCut && !part.cut_current && (
          <p className="studio-hint cr-mix-outdated">
            <strong>{lacking.length ? `This mix has no ${lacking.join(' and no ')} yet` : 'This mix does not include your latest changes yet'}</strong>
            {lacking.length ? ` - ${lacking.length > 1 ? 'they were' : 'it was'} added after it was made.` : '.'} {part.counts.ok > 0 ? 'Update the mix to hear it; no voice is recorded again.' : ''}
          </p>
        )}

        <div className="cr-stance">
          <span className="cr-stance-label">Amount of sound</span>
          <div className="segmented" role="radiogroup" aria-label="Amount of sound">
            <button type="button" role="radio" aria-checked={!chosen} className={!chosen ? 'active' : ''} disabled={busy} onClick={() => void setStance('auto')}
              title="Follow what the director proposes for each part">
              <Sparkles size={12} /> Director{scape?.stance ? `: ${STANCE_LABELS[scape.stance].toLowerCase()}` : ''}
            </button>
            {STANCES.map((value) => (
              <button key={value} type="button" role="radio" aria-checked={chosen === value} className={chosen === value ? 'active' : ''} disabled={busy}
                title={STANCE_HINTS[value]} onClick={() => void setStance(value)}>{STANCE_LABELS[value]}</button>
            ))}
          </div>
          <p className="cr-muted">
            {designed
              ? <>{STANCE_HINTS[stance]}{heard && stance !== 'off' ? ` Heard now: ${heard.places} place${heard.places === 1 ? '' : 's'}, ${heard.events} of ${scape?.events.length ?? 0} sound${scape?.events.length === 1 ? '' : 's'}.` : ''}</>
              : 'There is no sound design for this part yet: it is voices' + (hasScore ? ' and music.' : ' only.')}
          </p>
        </div>
        {scape?.stance_why && <p className="cr-music-concept"><Sparkles size={14} /> <span><strong>The director suggests {STANCE_LABELS[scape.stance ?? 'off'].toLowerCase()}:</strong> {scape.stance_why}</span></p>}
        {scape?.idea && <p className="cr-music-concept"><AudioLines size={14} /> <span>{scape.idea}</span></p>}

        <div className="cr-row-actions cr-music-idea">
          <Field label={designed ? 'A note to the sound director' : 'Sound direction'} className="cr-wide"
            hint={assistantReady
              ? 'From the interpretation: the places, the few sounds the text names, where it stays dry - and how much of it should be heard. Recordings are found by themselves.'
              : 'Connect the assistant for a sound design; places and sounds can always be added by hand.'}>
            <input value={note} disabled={!assistantReady} onChange={(event) => setNote(event.target.value)} onKeyDown={(event) => { if (event.key === 'Enter' && !busy && assistantReady) develop(); }}
              placeholder={designed ? '“only the quiet room, no single sounds” · “the steps should be stronger” · “this scene without music, keep the rain”' : 'optional: “very restrained” · “a storybook forest” · “no sounds under the dialogue”'} />
          </Field>
          <Button variant={designed ? 'secondary' : 'primary'} disabled={busy || !assistantReady || (designed && mode === 'scenes' && !scenes.length) || (designed && mode !== 'anew' && !note.trim())} onClick={develop}>
            <Sparkles size={14} /> {!designed ? 'Develop the sound' : mode === 'anew' ? 'Design anew' : mode === 'add' ? 'Add' : 'Revise'}
          </Button>
          {part.soundscape_previous && <Button variant="ghost" disabled={busy} onClick={() => edit({ restore: true })} title="The design before the last idea or note"><Undo2 size={14} /> Previous design</Button>}
        </div>
        {designed && assistantReady && (
          <div className="cr-sound-mode">
            <div className="segmented" role="radiogroup" aria-label="What happens to the current design">
              {([['revise', 'Keep, change what the note says', 'Everything the note is not about stays exactly as it is; something goes only when the note says so.'],
                ['add', 'Only add', 'The design stays as it is; the director only adds what the note asks for.'],
                ['scenes', 'Only some scenes', 'The director works on the scenes you choose; the rest stays exactly as it is.'],
                ['anew', 'Anew', 'A fresh design from the text. The current one stays a click away (Previous design).']] as const).map(([value, label, hint]) => (
                <button key={value} type="button" role="radio" aria-checked={mode === value} className={mode === value ? 'active' : ''} title={hint} onClick={() => setMode(value)}>{label}</button>
              ))}
            </div>
            {mode === 'scenes' && (
              <div className="cr-sound-scenes">
                {part.scenes.map((scene, index) => (
                  <label key={scene.id} className="cr-check-row">
                    <input type="checkbox" checked={scenes.includes(scene.id)} onChange={(event) => setScenes(event.target.checked ? [...scenes, scene.id] : scenes.filter((id) => id !== scene.id))} />
                    {scene.title || `Scene ${index + 1}`}
                  </label>
                ))}
              </div>
            )}
          </div>
        )}
        {!designed && !hasScore && assistantReady && (
          <label className="cr-check-row"><input type="checkbox" checked={withMusic} onChange={(event) => setWithMusic(event.target.checked)} /> Develop a musical idea in the same step</label>
        )}
        {missing.length > 0 && (
          <Notice tone="warning">
            {missing.length === 1 ? `“${missing[0].name}” has` : `${missing.length} sounds of this plan have`} no recording yet.{' '}
            <button type="button" className="cr-link" disabled={busy} onClick={() => void act(() => creatorApi.findSounds(work.id, { part: part.id }))}>Find {missing.length === 1 ? 'it' : 'them'}</button>
            {missing.some((entry) => entry.problem) ? ` (${missing.find((entry) => entry.problem)?.problem})` : ''}
          </Notice>
        )}
        {scape && designed && (
          <details className="cr-details">
            <summary><SlidersHorizontal size={12} /> Levels</summary>
            <div className="cr-row-actions cr-mix-row">
              <Level label="Places" hint="under the voices" value={scape.mix.ambience_db} min={-36} max={-10} onCommit={(value) => edit({ mix: { ambience_db: value } })} />
              <Level label="Sounds" hint="against the voices" value={scape.mix.events_db} min={-22} max={2} onCommit={(value) => edit({ mix: { events_db: value } })} />
              <label className="cr-check-row">
                <input type="checkbox" checked={scape.mix.duck} onChange={(event) => edit({ mix: { duck: event.target.checked } })} /> Let places rise a little in the pauses
              </label>
            </div>
            <div className="cr-row-actions">
              <Button variant="ghost" disabled={busy} onClick={() => { if (window.confirm('Remove the sound design of this part? The sounds of the work stay, and “Previous design” brings it back.')) edit({ clear: true }); }}>
                <Trash2 size={13} /> Remove the sound design
              </Button>
            </div>
          </details>
        )}
      </section>

      <div className="segmented cr-sound-views" role="tablist">
        {([['scenes', 'Scene by scene', Clapperboard], ['sounds', `Sounds of this work${sounds.length ? ` · ${sounds.length}` : ''}`, AudioLines], ['music', 'Music', Music]] as const).map(([id, label, Icon]) => (
          <button key={id} type="button" role="tab" aria-selected={view === id} className={view === id ? 'active' : ''} onClick={() => setView(id)}><Icon size={13} /> {label}</button>
        ))}
      </div>

      {view === 'scenes' && (
        <SceneBoard work={work} part={part} scape={scape} byId={byId} sounds={sounds} busy={busy} audition={audition} edit={edit} act={act}
          showSound={showSound} showMusic={() => setView('music')} stanceOff={stance === 'off'} />
      )}
      {view === 'sounds' && <SoundWorld work={work} part={part} sounds={sounds} busy={busy} audition={audition} act={act} notify={notify} />}
      {view === 'music' && music}
    </div>
  );
}

/** The newest mix, and the same mix without its sound design or with the voices alone: the same takes at the same
 * places, so switching while it plays is a fair comparison. */
function MixPlayer({ work, part, cut, layers }: { work: Work; part: Part; cut: string; layers?: Part['mix_layers'] }) {
  const audio = useRef<HTMLAudioElement>(null);
  const resume = useRef<{ time: number; playing: boolean } | null>(null);
  const [source, setSource] = useState('master.wav');
  useEffect(() => { setSource('master.wav'); }, [cut]);
  const choose = (next: string) => {
    if (next === source) return;
    const element = audio.current;
    if (element) resume.current = { time: element.currentTime, playing: !element.paused };
    setSource(next);
  };
  // every button plays exactly the layers it names (the companion serves the stems of this very mix)
  const contents = ['voices', ...(layers?.sound ? [`sound design${layers.stance ? ` (${STANCE_LABELS[layers.stance].toLowerCase()})` : ''}`] : []), ...(layers?.music ? ['music'] : [])];
  const options: Array<[string, string, string]> = [['master.wav', 'Full mix', `Everything in this mix: ${contents.join(', ')}`]];
  if (layers?.sound && layers.music) options.push(['without-sound.wav', 'Voices + music', 'This mix without its sound design']);
  if (layers?.sound || layers?.music) options.push(['voice.wav', 'Voices only', 'The same takes at the same places, nothing else']);
  if (layers?.sound) options.push(['sound.wav', 'Sound alone', 'Only the places and sounds of this mix, at the level they have in it']);
  if (layers?.music) options.push(['music.wav', 'Music alone', 'Only the music of this mix, at the level it has in it']);
  return (
    <div className="cr-mix-player">
      <p className="cr-muted cr-mix-contents">This mix has {contents.length > 1 ? `${contents.slice(0, -1).join(', ')} and ${contents[contents.length - 1]}` : 'the voices only'}{!layers?.music ? ' · no music' : ''}{!layers?.sound ? ' · no sound design' : ''}.</p>
      <audio ref={audio} controls preload="metadata" src={cutFileUrl(work.id, part.id, cut, source)} className="cr-export-audio"
        onLoadedMetadata={() => {
          const element = audio.current;
          const state = resume.current;
          resume.current = null;
          if (!element || !state) return;
          element.currentTime = Math.min(state.time, Number.isFinite(element.duration) ? element.duration : state.time);
          if (state.playing) void element.play().catch(() => undefined);
        }} />
      {options.length > 1 && (
        <div className="cr-mix-compare">
          <span className="cr-muted">Compare by ear:</span>
          <div className="segmented">
            {options.map(([file, label, title]) => (
              <button key={file} type="button" className={source === file ? 'active' : ''} title={title} onClick={() => choose(file)}>{label}</button>
            ))}
          </div>
          <span className="cr-muted">Switching keeps the position.{layers?.sound ? ' The places sit far under the voices and duck while someone speaks: “Sound alone” shows what is there; Levels raises it.' : ''}</span>
        </div>
      )}
    </div>
  );
}

function Level({ label, hint, value, min, max, onCommit }: { label: string; hint: string; value: number; min: number; max: number; onCommit: (value: number) => void }) {
  const [draft, setDraft] = useState(value);
  useEffect(() => setDraft(value), [value]);
  const commit = () => { if (draft !== value) onCommit(draft); };
  return (
    <label className="cr-mix-level">
      <span>{label}</span>
      <input type="range" min={min} max={max} step={1} value={draft} aria-label={`${label} ${hint}`}
        onChange={(event) => setDraft(Number(event.target.value))} onPointerUp={commit} onKeyUp={commit} onBlur={commit} />
      <strong>{draft} dB</strong>
      <small>{hint}</small>
    </label>
  );
}

function PlayButton({ id, url, audition, title = 'Listen' }: { id: string; url: string; audition: Audition; title?: string }) {
  const playing = audition.playing === id;
  return (
    <button type="button" className={`cr-snd-play ${playing ? 'playing' : ''}`} title={playing ? 'Stop' : title} aria-label={playing ? 'Stop' : title}
      onClick={() => audition.toggle(id, url)}>{playing ? <Square size={11} /> : <Play size={11} />}</button>
  );
}

/** The recording behind a place or a sound, to listen to; a click on its name opens it among the sounds of the work. */
function Recording({ entry, audition, onOpen }: { entry: SoundEntry | undefined; audition: Audition; onOpen?: () => void }) {
  if (!entry) return null;
  const info = entry.asset_info;
  if (!entry.asset || !info) {
    return <button type="button" className="cr-snd-recording waiting" onClick={onOpen} title={entry.problem || 'No recording yet'}><Search size={11} /> no recording yet</button>;
  }
  return (
    <span className="cr-snd-recording">
      <PlayButton id={`asset-${entry.asset}`} url={soundUrl(entry.asset)} audition={audition} title="Listen to the recording by itself" />
      <button type="button" className="cr-link" onClick={onOpen} title="Other recordings, search words, your own file">{info.title}</button>
      <span className="cr-muted">{entry.kind === 'event' ? `about ${Math.min(entry.seconds ?? 3, info.duration_s).toFixed(1)} s` : formatClock(info.duration_s)}{info.license ? ` · ${licence(info.license)}` : ''}</span>
      {info.check === 'warn' && <span className="cr-flag warn" title={(info.reasons ?? []).join(' ')}>check by ear</span>}
    </span>
  );
}

function LevelSelect({ value, disabled, onChange, title }: { value: SectionLevel; disabled: boolean; onChange: (value: SectionLevel) => void; title: string }) {
  return (
    <select value={value} disabled={disabled} title={title} onChange={(event) => onChange(event.target.value as SectionLevel)}>
      {(Object.keys(SECTION_LEVEL_LABELS) as SectionLevel[]).map((level) => <option key={level} value={level}>{SECTION_LEVEL_LABELS[level]}</option>)}
    </select>
  );
}

function SceneBoard({ work, part, scape, byId, sounds, busy, audition, edit, act, showSound, showMusic, stanceOff }: {
  work: Work; part: Part; scape: Soundscape | undefined; byId: Record<string, SoundEntry>; sounds: SoundEntry[]; busy: boolean; audition: Audition;
  edit: Edit; act: Act; showSound: (id: string) => void; showMusic: () => void; stanceOff: boolean;
}) {
  const groups = soundByScene(part, scape);
  const themes = Object.fromEntries((part.score?.themes ?? []).map((theme) => [theme.id, theme]));
  const firstAmbience = scape?.ambiences[0]?.id;
  const anything = groups.some((group) => group.sections.length || group.ambiences.some((item) => item.sound) || group.events.length);
  return (
    <section className="studio-card">
      <div className="cr-section-head">
        <div>
          <h2>Scene by scene</h2>
          <p>What is heard where, and why: <Music size={11} /> music, <MapPin size={11} /> places, <Zap size={11} /> single sounds. The switch says whether it plays now.</p>
        </div>
      </div>
      {!anything && <p className="cr-muted">Nothing is planned yet. Develop the sound above, or add a place or a sound to a scene by hand.</p>}
      <ol className="cr-snd-scenes">
        {groups.map((group, number) => (
          <li key={group.scene.id} className="cr-snd-scene">
            <div className="cr-snd-scene-head">
              <span className="cr-section-number">{number + 1}</span>
              <strong>{group.scene.title || `Scene ${number + 1}`}</strong>
              {group.scene.mood && <Pill>{group.scene.mood}</Pill>}
            </div>
            <ul className="cr-snd-rows">
              {group.sections.map((section) => (
                <MusicRow key={section.id} section={section} themeName={themes[section.theme ?? '']?.name} waiting={!!section.music && !themes[section.theme ?? '']?.track} part={part} busy={busy}
                  toggle={() => void act(() => creatorApi.updateScore(work.id, part.id, { section: section.id, patch: { music: !section.music } }))} open={showMusic} />
              ))}
              {group.ambiences.filter((item) => item.sound || item.why).map((item) => (
                <AmbienceRow key={item.id} item={item} entry={byId[item.sound ?? '']} part={part} places={sounds.filter((entry) => entry.kind === 'ambience')} busy={busy} audition={audition}
                  edit={edit} showSound={showSound} stanceOff={stanceOff} removable={item.id !== firstAmbience} />
              ))}
              {group.events.map((item) => (
                <EventRow key={item.id} item={item} entry={byId[item.sound]} part={part} busy={busy} audition={audition} edit={edit} showSound={showSound} stanceOff={stanceOff} />
              ))}
            </ul>
            <AddSound scene={group.scene} part={part} sounds={sounds} busy={busy} edit={edit} />
          </li>
        ))}
      </ol>
    </section>
  );
}

function MusicRow({ section, themeName, waiting, part, busy, toggle, open }: {
  section: ScoreSection; themeName: string | undefined; waiting: boolean; part: Part; busy: boolean; toggle: () => void; open: () => void;
}) {
  return (
    <li className={`cr-snd-row music ${section.music ? 'on' : 'off'}`}>
      <label className="cr-switch" title={section.music ? 'Music plays from here' : 'No music from here'}>
        <input type="checkbox" checked={section.music} disabled={busy} onChange={toggle} />
        <span>{section.music ? <Music size={13} /> : <VolumeX size={13} />}</span>
      </label>
      <div className="cr-snd-body">
        <div className="cr-snd-title">
          <strong>{section.title || (section.music ? 'Music' : 'Without music')}</strong>
          <span className="cr-muted">{section.music ? `♪ ${themeName ?? ''}` : 'no music'} · from “{excerpt(part, section.from, 40)}”</span>
          {waiting && <span className="cr-flag warn">waiting for a track</span>}
          <button type="button" className="cr-link" onClick={open}>details</button>
        </div>
        {section.function && <p className="cr-snd-why">{section.function}</p>}
      </div>
    </li>
  );
}

function AmbienceRow({ item, entry, part, places, busy, audition, edit, showSound, stanceOff, removable }: {
  item: Ambience; entry: SoundEntry | undefined; part: Part; places: SoundEntry[]; busy: boolean; audition: Audition; edit: Edit;
  showSound: (id: string) => void; stanceOff: boolean; removable: boolean;
}) {
  const update = (patch: Record<string, unknown>) => edit({ ambience: item.id, patch });
  return (
    <li className={`cr-snd-row ambience ${item.plays ? 'on' : 'off'}`}>
      <label className="cr-switch" title={item.plays ? 'This place is heard' : item.sound ? 'This place is silent' : 'Deliberately dry'}>
        <input type="checkbox" checked={!!item.plays} disabled={busy || stanceOff || !item.sound || item.why_not === 'waiting'} onChange={() => update({ on: !item.plays })} />
        <span>{item.sound ? <MapPin size={13} /> : <VolumeX size={13} />}</span>
      </label>
      <div className="cr-snd-body">
        <div className="cr-snd-title">
          <strong>{entry?.name ?? 'Dry: no place is heard'}</strong>
          <span className="cr-muted">from “{excerpt(part, item.from, 40)}”</span>
          {item.sound && !item.plays && item.why_not && <span className="cr-flag stale">{silenceReason(item)}</span>}
        </div>
        {item.why && <p className="cr-snd-why">{item.why}</p>}
        <div className="cr-row-actions cr-snd-controls">
          <Recording entry={entry} audition={audition} onOpen={entry ? () => showSound(entry.id) : undefined} />
          <select value={item.sound ?? ''} disabled={busy} title="The place that is heard in this stretch" onChange={(event) => update({ sound: event.target.value || null })}>
            <option value="">Dry (nothing)</option>
            {places.map((place) => <option key={place.id} value={place.id}>{place.name}</option>)}
          </select>
          {item.sound && <LevelSelect value={item.level} disabled={busy} title="This stretch relative to the level of the places" onChange={(level) => update({ level })} />}
          {removable && <button type="button" className="cr-icon-button" disabled={busy} title="Remove: the place before carries on" onClick={() => edit({ remove_ambience: item.id })}><X size={13} /></button>}
        </div>
      </div>
    </li>
  );
}

function EventRow({ item, entry, part, busy, audition, edit, showSound, stanceOff }: {
  item: SoundEvent; entry: SoundEntry | undefined; part: Part; busy: boolean; audition: Audition; edit: Edit; showSound: (id: string) => void; stanceOff: boolean;
}) {
  const update = (patch: Record<string, unknown>) => edit({ event: item.id, patch });
  return (
    <li className={`cr-snd-row event ${item.plays ? 'on' : 'off'}`}>
      <label className="cr-switch" title={item.plays ? 'This sound is heard' : 'This sound is silent'}>
        <input type="checkbox" checked={!!item.plays} disabled={busy || stanceOff || item.why_not === 'waiting'} onChange={() => update({ on: !item.plays })} />
        <span><Zap size={13} /></span>
      </label>
      <div className="cr-snd-body">
        <div className="cr-snd-title">
          <strong>{entry?.name ?? 'Sound'}</strong>
          <span className="cr-muted">{WHERE_LABELS[item.where]} “{excerpt(part, item.at, 44)}”{item.at_s !== undefined ? ` · at ${formatClock(item.at_s)}` : ''}</span>
          <span className={`cr-snd-tier t${item.tier}`} title="How much the scene needs this sound: it decides from which amount of sound on it is heard">{TIER_LABELS[item.tier]}</span>
          {!item.plays && item.why_not && <span className="cr-flag stale">{silenceReason(item)}</span>}
          {item.on !== null && <button type="button" className="cr-link" disabled={busy} title="Let the amount of sound decide again" onClick={() => update({ on: null })}>follow the amount</button>}
        </div>
        {(item.why || item.quote) && <p className="cr-snd-why">{item.why}{item.quote ? <span className="cr-snd-quote"> — “{item.quote}”</span> : null}</p>}
        <div className="cr-row-actions cr-snd-controls">
          <Recording entry={entry} audition={audition} onOpen={entry ? () => showSound(entry.id) : undefined} />
          <select value={item.where} disabled={busy} title="Where the sound sits" onChange={(event) => update({ where: event.target.value })}>
            {(Object.keys(WHERE_LABELS) as Array<SoundEvent['where']>).map((where) => <option key={where} value={where}>{WHERE_LABELS[where]}</option>)}
          </select>
          <LevelSelect value={item.level} disabled={busy} title="This sound relative to the level of the sounds" onChange={(level) => update({ level })} />
          <button type="button" className="cr-icon-button" disabled={busy} title="Remove this sound from the scene" onClick={() => edit({ remove_event: item.id })}><X size={13} /></button>
        </div>
      </div>
    </li>
  );
}

/** A place or a sound by hand: name it, say where; the recording is looked for right away. */
function AddSound({ scene, part, sounds, busy, edit }: { scene: Scene; part: Part; sounds: SoundEntry[]; busy: boolean; edit: Edit }) {
  const passages = part.segments.filter((segment) => segment.scene === scene.id && segment.text.trim());
  const [open, setOpen] = useState(false);
  const [kind, setKind] = useState<'event' | 'ambience'>('event');
  const [existing, setExisting] = useState('');
  const [name, setName] = useState('');
  const [query, setQuery] = useState('');
  const [at, setAt] = useState('');
  const [where, setWhere] = useState<SoundEvent['where']>('before');
  if (!passages.length) return null;
  if (!open) return <button type="button" className="cr-snd-add" disabled={busy} onClick={() => setOpen(true)}><Plus size={12} /> Add a place or a sound</button>;
  const passage = at || passages[0].id;
  const known = sounds.filter((entry) => entry.kind === kind);
  const ready = !!existing || !!name.trim();
  const submit = () => {
    const which = existing ? { sound: existing } : { name: name.trim(), query: query.trim() || name.trim() };
    edit(kind === 'event' ? { add_event: { at: passage, where, ...which } } : { add_ambience: { from: passage, ...which } });
    setOpen(false); setName(''); setQuery(''); setExisting('');
  };
  return (
    <div className="cr-snd-form">
      <div className="cr-form-grid four">
        <Field label="What">
          <select value={kind} onChange={(event) => { setKind(event.target.value as 'event' | 'ambience'); setExisting(''); }}>
            <option value="event">A single sound</option>
            <option value="ambience">A place (from here on)</option>
          </select>
        </Field>
        <Field label={kind === 'event' ? 'Which sound' : 'Which place'}>
          <select value={existing} onChange={(event) => setExisting(event.target.value)}>
            <option value="">A new one…</option>
            {known.map((entry) => <option key={entry.id} value={entry.id}>{entry.name}</option>)}
          </select>
        </Field>
        <Field label={kind === 'event' ? 'At the passage' : 'Begins with'}>
          <select value={passage} onChange={(event) => setAt(event.target.value)}>
            {passages.map((segment) => <option key={segment.id} value={segment.id}>{excerpt(part, segment.id, 46)}</option>)}
          </select>
        </Field>
        {kind === 'event' && (
          <Field label="Where">
            <select value={where} onChange={(event) => setWhere(event.target.value as SoundEvent['where'])}>
              {(Object.keys(WHERE_LABELS) as Array<SoundEvent['where']>).map((value) => <option key={value} value={value}>{WHERE_LABELS[value]}</option>)}
            </select>
          </Field>
        )}
      </div>
      {!existing && (
        <div className="cr-form-grid two">
          <Field label="Name" hint="As you would call it: “Kitchen door”, “Night forest”."><input value={name} autoFocus onChange={(event) => setName(event.target.value)} /></Field>
          <Field label="Search words (English)" hint="Two to four plain words, as a recordist would title the file: “wooden door creak”.">
            <input value={query} placeholder={name} onChange={(event) => setQuery(event.target.value)} onKeyDown={(event) => { if (event.key === 'Enter' && ready) submit(); }} />
          </Field>
        </div>
      )}
      <div className="cr-row-actions">
        <Button variant="primary" disabled={busy || !ready} onClick={submit}><Plus size={13} /> Add{existing ? '' : ' and find a recording'}</Button>
        <Button variant="ghost" onClick={() => setOpen(false)}>Cancel</Button>
      </div>
    </div>
  );
}

/** The sound world: every place and thing of the work that has a sound, with the recording behind it. The same
 * entry is used wherever the place returns, so it sounds the same in every chapter. */
function SoundWorld({ work, part, sounds, busy, audition, act, notify }: {
  work: Work; part: Part; sounds: SoundEntry[]; busy: boolean; audition: Audition; act: Act; notify: (message: string) => void;
}) {
  const scape = part.soundscape;
  const uses = (id: string) => (scape?.ambiences.filter((item) => item.sound === id).length ?? 0) + (scape?.events.filter((item) => item.sound === id).length ?? 0);
  const style = work.bible.sound ?? '';
  return (
    <section className="studio-card">
      <div className="cr-section-head">
        <div>
          <h2>Sounds of this work</h2>
          <p>Places and things keep their sound: the same entry plays wherever it returns, in every {partNoun(work.kind)}. Recordings come from open libraries (CC0 and CC BY) or from your own files, and stay in your Studio library for other works.</p>
        </div>
      </div>
      <Field label="How this work sounds" hint="The acoustic identity the sound director keeps to: realistic or storybook, dense or sparse.">
        <InlineText multiline value={style} placeholder="e.g. Close and dry, a few realistic sounds; rooms stay quiet enough for a pause to be heard."
          onSave={(value) => void act(() => creatorApi.updateWork(work.id, { bible: { sound: value } }))} />
      </Field>
      {sounds.length === 0 && <p className="cr-muted">No sounds yet. They appear here when the director plans them or when you add one to a scene.</p>}
      <div className="cr-cues">
        {sounds.map((entry) => <SoundCard key={entry.id} entry={entry} work={work} part={part} used={uses(entry.id)} busy={busy} audition={audition} act={act} notify={notify} />)}
      </div>
    </section>
  );
}

function SoundCard({ entry, work, part, used, busy, audition, act, notify }: {
  entry: SoundEntry; work: Work; part: Part; used: number; busy: boolean; audition: Audition; act: Act; notify: (message: string) => void;
}) {
  const [query, setQuery] = useState(entry.query);
  useEffect(() => setQuery(entry.query), [entry.query]);
  const info = entry.asset_info;
  const update = (patch: Record<string, unknown>) => void act(() => creatorApi.updateSound(work.id, entry.id, patch));
  const search = () => void act(() => creatorApi.findSounds(work.id, { sound: entry.id, query: query.trim() !== entry.query ? query.trim() : undefined, part: part.id }));
  const importFile = (file: File | undefined) => {
    if (!file) return;
    void act(() => creatorApi.importSound(work.id, file, { sound: entry.id })).then((result) => { if (result) notify(`“${result.asset.title}” is now the recording of “${entry.name}”.`); });
  };
  const alternatives = entry.alternatives ?? [];
  return (
    <div className={`cr-cue ${entry.asset ? '' : 'waiting'}`} id={`cr-snd-${entry.id}`}>
      <div className="cr-cue-head">
        {entry.kind === 'ambience' ? <MapPin size={14} /> : <Zap size={14} />}
        <InlineText value={entry.name} className="cr-track-title" onSave={(name) => update({ name })} />
        <span className="cr-muted">{entry.kind === 'ambience' ? 'place' : 'sound'} · {used ? `${used}× in this ${partNoun(work.kind)}` : `not used in this ${partNoun(work.kind)}`}</span>
        <Button variant="ghost" disabled={busy} title="Remove from the work (only when no part uses it)" onClick={() => void act(() => creatorApi.deleteSound(work.id, entry.id))}><X size={14} /></Button>
      </div>
      <InlineText multiline value={entry.description} className="cr-concept" placeholder="How it should sound" onSave={(description) => update({ description })} />
      <div className="cr-snd-current">
        {entry.asset && info ? (
          <>
            <PlayButton id={`asset-${entry.asset}`} url={soundUrl(entry.asset)} audition={audition} />
            <strong>{info.title}</strong>
            <span className="cr-muted">{formatClock(info.duration_s)} · {licence(info.license) || 'unknown licence'}{info.creator ? ` · ${info.creator}` : ''}{entry.locked ? ' · your choice' : ''}</span>
            {info.page && <a className="cr-link" href={info.page} target="_blank" rel="noreferrer noopener" title="Where it comes from"><ExternalLink size={12} /></a>}
            {info.check === 'warn' && <span className="cr-flag warn" title={(info.reasons ?? []).join(' ')}>{(info.reasons ?? ['check by ear'])[0]}</span>}
          </>
        ) : <span className="cr-flag warn">no recording yet{entry.problem ? `: ${entry.problem}` : ''}</span>}
      </div>
      <div className="cr-row-actions cr-snd-controls">
        <Field label="Search words (English)" className="cr-wide">
          <input value={query} onChange={(event) => setQuery(event.target.value)} onKeyDown={(event) => { if (event.key === 'Enter' && !busy) search(); }} />
        </Field>
        {entry.kind === 'event' && (
          <Field label="Heard for (s)">
            <input type="number" min={0.2} max={8} step={0.1} value={entry.seconds ?? 3} disabled={busy} onChange={(event) => update({ seconds: Number(event.target.value) })} />
          </Field>
        )}
        <Field label="Level"><LevelSelect value={entry.level} disabled={busy} title="This sound wherever it plays" onChange={(level) => update({ level })} /></Field>
        <Button disabled={busy} onClick={search} title="Look for other recordings; the current one stays among the alternatives"><RefreshCw size={13} /> {entry.asset ? 'Search again' : 'Search'}</Button>
        <label className="studio-button cr-file-button"><FileAudio size={14} /> Your own file<input type="file" accept="audio/*" onChange={(event) => { importFile(event.target.files?.[0]); event.target.value = ''; }} /></label>
      </div>
      {alternatives.length > 0 && (
        <details className="cr-details" open={!entry.asset}>
          <summary>Other recordings · {alternatives.length}</summary>
          <ul className="cr-snd-alternatives">
            {alternatives.map((alternative, index) => <AlternativeRow key={alternative.asset ?? alternative.id ?? index} alternative={alternative} index={index} busy={busy} audition={audition}
              use={() => void act(() => creatorApi.useSound(work.id, entry.id, { alternative: index }))} />)}
          </ul>
          <p className="cr-muted">No check can say whether a recording is the right one for the scene: listen, then choose. A choice of yours is kept by later searches.</p>
        </details>
      )}
    </div>
  );
}

function AlternativeRow({ alternative, index, busy, audition, use }: { alternative: SoundAlternative; index: number; busy: boolean; audition: Audition; use: () => void }) {
  const url = alternative.asset ? soundUrl(alternative.asset) : alternative.url;
  return (
    <li>
      {url && <PlayButton id={`alt-${alternative.asset ?? alternative.id ?? index}`} url={url} audition={audition} title={alternative.asset ? 'Listen' : 'Listen (played from the library it comes from)'} />}
      <span className="cr-snd-alt-title">{alternative.title}</span>
      <span className="cr-muted">{formatClock(alternative.duration_s)}{alternative.license ? ` · ${licence(alternative.license)}` : ''}{alternative.asset ? ' · in your library' : ''}</span>
      <Button variant="ghost" disabled={busy} onClick={use}>Use</Button>
    </li>
  );
}
