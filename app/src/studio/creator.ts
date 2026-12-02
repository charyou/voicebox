/**
 * Creator: types, the companion client and the pure helpers of the Creator workspace.
 *
 * The Studio companion owns works, interpretation, production and exports
 * (`tools/studio/creator`, routes under `/studio-control/creator`). This module is the
 * only place the UI talks to it. Everything here is free of React so the contract
 * tests can load it.
 */

export type WorkKind = 'story' | 'book' | 'podcast' | 'drama' | 'other';
export type SegmentRole = 'speech' | 'thought' | 'narration' | 'tag' | 'heading' | 'stage';
export type SegmentStateName = 'silent' | 'unvoiced' | 'missing' | 'pending' | 'stale' | 'ok';

export type ExpressiveEvent = 'whisper' | 'laugh' | 'cry';
export type Telling = 'calm' | 'natural' | 'lively' | 'performed';
export type Entry = 'latch' | 'overlap' | 'interrupt' | 'together' | 'beat';
/** How a work's mix is timed: natural (every pause is heard silence and follows the scene, ADR-0017) or the earlier
 * classic way (pauses between the takes' edges). `played` is the experimental first step and is read as natural. */
export type DialogueTiming = 'natural' | 'classic' | 'played';
export function dialogueTiming(work: { settings: { dialogue?: DialogueTiming } }): 'natural' | 'classic' {
  return work.settings.dialogue === 'natural' || work.settings.dialogue === 'played' ? 'natural' : 'classic';
}
export type Tempo = 'relaxed' | 'natural' | 'brisk' | 'heated';

export const TELLING_LABELS: Record<Telling, { label: string; hint: string }> = {
  calm: { label: 'Calm', hint: 'Quiet and intimate: the narrator stays in their own voice.' },
  natural: { label: 'Natural', hint: 'An attentive reading: direction where the story clearly shifts.' },
  lively: { label: 'Lively', hint: 'A storyteller performing for listeners: the narration moves with the story.' },
  performed: { label: 'Performed', hint: 'Theatrical: the narrator acts the story out.' },
};
/** How a line comes in, in the words of the inspector; `ms` is the default and what the number means (a latch
 * is as quick as the exchange it is in, so it has no fixed default in natural timing). */
export const ENTRY_LABELS: Record<Entry, { label: string; chip: string; ms: number | null; unit: string }> = {
  latch: { label: 'Right on the last word', chip: 'right on', ms: null, unit: 'pause (ms)' },
  overlap: { label: 'Over the end of the line before', chip: 'overlaps', ms: 380, unit: 'overlap (ms)' },
  interrupt: { label: 'Cuts the line before off', chip: 'cuts in', ms: 220, unit: 'cuts in (ms before its end)' },
  together: { label: 'At the same time', chip: 'together', ms: 0, unit: 'delay (ms)' },
  beat: { label: 'After a held moment', chip: 'holds', ms: 820, unit: 'silence (ms)' },
};
export const TEMPO_LABELS: Record<Tempo, string> = { relaxed: 'relaxed', natural: 'natural', brisk: 'brisk', heated: 'heated' };
/** How quickly people answer each other, in a sentence (the scene's tempo, or a stretch from one line on). */
export const TEMPO_HINTS: Record<Tempo, string> = {
  relaxed: 'they take their time', natural: 'an ordinary conversation', brisk: 'a lively back-and-forth', heated: 'nobody waits for the other',
};

export interface Direction {
  emotion?: string;
  intensity?: number;
  instruct?: string;
  /** A real whisper, a laugh or crying, performed by the experimental expressive method. */
  event?: ExpressiveEvent | null;
  /** This line's own accent (an imitation; "" none); absent: the character's. */
  accent?: string;
}

/** What the user said after listening to a take. */
export type HeardVerdict = 'good' | 'again' | 'wrong';

export interface ScreenReason {
  level: 'fail' | 'warn' | 'ear';
  code: string;
  message: string;
}

export interface Take {
  id: string;
  at: string;
  status: 'pending' | 'ok' | 'failed';
  engine?: string;
  profile_id?: string;
  text?: string;
  instruct?: string;
  reason?: string;
  duration?: number;
  error?: string | null;
  transcript?: string | null;
  /** How the take was made when it is not an ordinary render. */
  method?: 'performance' | 'directed-fallback';
  /** An interrupted line performed in full flow (natural timing): the take goes on past the passage's words; the mix cuts it there. */
  runon?: { words: number; text_end_s?: number; stops?: number[] };
  event?: ExpressiveEvent;
  donor?: { take: string; kind: 'designed' | 'event'; label: string; screen?: string };
  screen?: { level: 'ok' | 'warn' | 'fail'; reasons: ScreenReason[]; measures?: Record<string, number>; words_checked?: boolean };
  heard?: { verdict: HeardVerdict; at: string; note?: string };
}

export interface Segment {
  id: string;
  kind: string;
  role: SegmentRole;
  text: string;
  spoken?: string | null;
  spoken_text: string;
  /** How its round brackets are read (the reading form says it): one kind per bracket, and who decided. */
  brackets?: { kinds: BracketKind[]; by: string; of: string };
  speaker: string | null;
  alt_speaker?: string | null;
  confidence?: number;
  scene: string;
  paragraph: number;
  direction?: Direction;
  locked?: string[];
  silent?: boolean;
  /** Heard although the work's rule skips attributions (an exception the author or the director made). */
  speak?: boolean;
  /** Who voices this thought, when the passage decides it (else the work's `settings.thoughts`). */
  thought_voice?: ThoughtVoice;
  gap_ms?: number | null;
  /** From this line on the exchange has another tempo than its scene (until the next such mark or the end of the scene). */
  tempo?: Tempo | null;
  /** How the line comes in after the one before (latch, overlap, interrupt, together); null: an ordinary turn. */
  entry?: Entry | null;
  entry_ms?: number | null;
  /** Someone interrupts this line: it is performed as broken off. */
  broken_off?: boolean;
  edited?: boolean;
  takes: Take[];
  pick: string | null;
  previous_pick?: string | null;
  state: { state: SegmentStateName; engine?: string; directed?: boolean; level?: 'ok' | 'warn' | 'fail'; why?: string; event?: string; heard?: HeardVerdict };
}

export interface Scene {
  id: string;
  title: string;
  mood: string;
  direction: string;
  tempo?: Tempo;
}

export interface CutRecord {
  id: string;
  at: string;
  duration: number;
  segments: number;
  /** A preview: a stretch of the chapter mixed on its own. */
  preview?: { from: string; to: string; why?: string; by?: string };
}

export interface CutWithFiles extends CutRecord {
  files: ExportFile[];
}

export interface CreatorSettings {
  settings: { video_line: string };
  builtin: { video_line: string };
}

/** Jobs that only read a finished, immutable cut (a video): the part stays editable while they run, and a change
 * makes a new cut instead of touching the one being rendered. */
export const JOBS_READING_A_CUT = new Set(['video', 'short-video', 'moments']);

/** The video line as the companion fills it in (exports.video_line): {date} short in the work's language. */
export function videoLinePreview(template: string, at: string, language: string, work: string, part: string): string {
  const date = new Date(at);
  const two = (value: number) => String(value).padStart(2, '0');
  const short = language === 'de'
    ? `${two(date.getDate())}.${two(date.getMonth() + 1)}.${two(date.getFullYear() % 100)}`
    : language === 'en'
      ? `${two(date.getDate())} ${date.toLocaleString('en', { month: 'short' })} ${date.getFullYear()}`
      : `${date.getFullYear()}-${two(date.getMonth() + 1)}-${two(date.getDate())}`;
  return template.split('{date}').join(short).split('{work}').join(work).split('{part}').join(part).trim();
}

export interface PartCounts {
  spoken: number;
  ok: number;
  missing: number;
  stale: number;
  unvoiced: number;
  pending: number;
  flagged: number;
  uncertain: number;
  /** Picks with a listening verdict; those of them that still wait for another take or a new direction. */
  heard?: number;
  follow_up?: number;
  /** What is not heard and why (ADR-0018): muted by hand, skipped by the work's rule, exceptions to that rule. */
  muted?: number;
  tag_rule?: number;
  exceptions?: number;
  thoughts?: number;
  /** Heard passages that still read a round bracket as written (Script → Brackets). */
  brackets?: number;
}

export type BracketKind = 'gloss' | 'aside' | 'quote' | 'direction' | 'omit';

/** How one bracket passage is read aloud (`tools/studio/creator/brackets.py`): its text keeps every bracket. */
export interface BracketRow {
  id: string;
  text: string;
  /** What the speech model is given now. */
  heard: string;
  /** Still read as written (a proposal waits). */
  literal: boolean;
  kinds: BracketKind[];
  by: 'assistant' | 'rules' | 'author' | null;
  proposal: { kinds: BracketKind[]; reading: string; spoken: string; by: 'assistant' | 'rules' } | null;
  /** Takes it has: they were made reading the bracket as written, so taking a reading needs a new take. */
  takes: number;
}

export interface BracketsView {
  brackets: BracketRow[];
  kinds: Record<BracketKind, string>;
  assistant: boolean;
}

/** A change the intake made that is not certain, or that removed words (`tools/studio/creator/intake.py`). */
export interface IntakeItem {
  key: string;
  op: 'drop_lines' | 'join_hyphenated';
  before: string;
  after: string;
  context: string;
  sure: boolean;
  /** The author chose the original (a removed line) or the other form (a split word). */
  kept: boolean;
  alternative?: string;
  why?: string;
}

export interface IntakeRecord {
  by: 'assistant' | 'default' | 'author';
  notes: string;
  note?: string;
  at: string;
  shape: 'script' | 'prose' | 'auto';
  summary: Record<string, number>;
  items: IntakeItem[];
  keep: string[];
  applied: Array<{ op: string; count: number; why?: string; pattern?: string }>;
  rejected: Array<{ op: string; reason: string; pattern?: string }>;
  diagnosis: { lines: number; issues: Array<{ code: string; count: number; examples: string[] }> };
}

/** A music track of the work (`tools/studio/creator/music.py`): imported, reusable across parts. */
export interface MusicTrack {
  id: string;
  title: string;
  file: string;
  original_name?: string;
  duration_s: number;
  active_db?: number;
  mood?: string;
  /** What the track was made for, when it was imported for a theme: the prompt, the theme's name and concept. */
  prompt?: string;
  theme_name?: string;
  concept?: string;
  added_at: string;
}

export type SectionLevel = 'quieter' | 'normal' | 'louder';

/** A musical section: consecutive passages and what the music does there - or why there is none. It lasts until
 * the next section begins; `to` and `seconds` are filled in by the companion. */
export interface ScoreSection {
  id: string;
  from: string;
  to?: string;
  title: string;
  function: string;
  mood: string;
  music: boolean;
  theme: string | null;
  level: SectionLevel;
  lead_in_s: number;
  tail_s: number;
  fade_s: number;
  seconds?: number;
}

/** A piece of music the author generates or imports; several sections may use it. */
export interface ScoreTheme {
  id: string;
  name: string;
  concept: string;
  prompt: string;
  track: string | null;
  offset_s: number;
  /** This theme relative to the part's music level (−4 / 0 / +4 dB). */
  level?: SectionLevel;
  /** The sections that play it and how long its music has to run (companion). */
  sections?: string[];
  seconds?: number;
}

export interface Score {
  idea: string;
  sections: ScoreSection[];
  themes: ScoreTheme[];
  mix: { duck: boolean; level_db: number; swell_db: number };
  by: 'assistant' | 'author';
  proposed?: Record<string, { music: boolean; theme: string | null }>;
}

/** How much of the sound design is heard (`tools/studio/creator/sound.py`): a filter over one plan. */
export type SoundStance = 'off' | 'subtle' | 'atmospheric' | 'cinematic';

/** What a work keeps about a recording it uses: enough to show it, play it and credit it. */
export interface SoundAssetInfo {
  id: string;
  title: string;
  duration_s: number;
  tags?: string[];
  check?: 'ok' | 'warn' | 'fail';
  reasons?: string[];
  license?: string;
  creator?: string;
  page?: string;
  attribution?: string;
  provider?: string;
}

/** Another recording a sound could have: an asset of the library (`asset`) or a search result not fetched yet (`url`). */
export interface SoundAlternative {
  asset?: string;
  id?: string;
  url?: string;
  title: string;
  duration_s: number;
  tags?: string[];
  license?: string;
  creator?: string;
  page?: string;
}

/** A place or a thing of the work that has a sound: the same entry, and therefore the same recording, wherever it
 * returns. */
export interface SoundEntry {
  id: string;
  kind: 'ambience' | 'event';
  name: string;
  description: string;
  query: string;
  /** How long an event is heard, in seconds. */
  seconds?: number;
  asset: string | null;
  asset_info: SoundAssetInfo | null;
  alternatives?: SoundAlternative[];
  level: SectionLevel;
  /** The author chose this recording. */
  locked?: boolean;
  problem?: string;
  by?: 'assistant' | 'author';
}

/** Why an item of the plan is not heard right now. */
export type SoundSilence = 'off' | 'muted' | 'stance' | 'dry' | 'waiting' | 'passage' | null;

/** A stretch of passages and the place that is heard there - or deliberately nothing. Lasts until the next begins. */
export interface Ambience {
  id: string;
  from: string;
  to?: string;
  sound: string | null;
  why: string;
  tier: 1 | 2;
  level: SectionLevel;
  on: boolean | null;
  lead_in_s: number;
  tail_s: number;
  plays?: boolean;
  why_not?: SoundSilence;
}

/** One sound at a passage. `tier`: 1 the story needs it, 2 atmosphere, 3 ornament. */
export interface SoundEvent {
  id: string;
  at: string;
  where: 'before' | 'under' | 'after';
  sound: string;
  quote: string;
  why: string;
  tier: 1 | 2 | 3;
  level: SectionLevel;
  on: boolean | null;
  offset_ms: number;
  plays?: boolean;
  why_not?: SoundSilence;
  /** Where it sits in the newest mix, in seconds. */
  at_s?: number;
}

export interface Soundscape {
  idea: string;
  stance: SoundStance | null;
  stance_why: string;
  ambiences: Ambience[];
  events: SoundEvent[];
  mix: { ambience_db: number; events_db: number; duck: boolean };
  by: 'assistant' | 'author';
  /** The stance that is heard, and whose it is. */
  effective_stance: SoundStance;
  stance_by: 'author' | 'director';
}

/** A sound of the Studio-wide library, with where it comes from and which works use it. */
export interface LibrarySound {
  id: string;
  title: string;
  kind: 'ambience' | 'event';
  tags: string[];
  duration_s: number;
  bytes: number;
  added_at: string;
  checks: { level: 'ok' | 'warn' | 'fail'; reasons: Array<{ code: string; level: string; detail: string }> };
  source: { provider?: string; via?: string; page?: string; creator?: string; license?: string; attribution?: string; file?: string };
  used_in: Array<{ work: string; title: string; sound: string }>;
}

export interface Part {
  id: string;
  work_id: string;
  title: string;
  kind: string;
  origin: 'imported' | 'written';
  text: string;
  text_locked: boolean;
  status: string;
  summary: string;
  arc: string;
  brief?: string;
  writer_notes?: string;
  needs_interpretation?: boolean;
  /** The text as it was pasted, when the intake tidied it. */
  source?: string;
  intake?: IntakeRecord;
  score?: Score;
  score_previous?: Score;
  /** What is heard beside the voices and the music (ADR-0016). */
  soundscape?: Soundscape;
  soundscape_previous?: Soundscape;
  /** What the newest mix is made of besides the voices. */
  mix_layers?: { music: boolean; sound: boolean; stance?: SoundStance | null };
  /** How the part is told; decided by the assistant unless the author chose it (`telling_locked`). */
  telling?: Telling | '';
  telling_why?: string;
  telling_locked?: boolean;
  scenes: Scene[];
  segments: Segment[];
  cuts: CutRecord[];
  counts: PartCounts;
  cut_current: boolean;
  complete: boolean;
  coverage?: { ok: boolean; missing: string[]; overlap: number };
  revision: number;
}

export interface VoiceCandidate {
  id: string;
  at: string;
  status: string;
  brief?: string;
  duration?: number;
  profile_id?: string;
  screen?: Take['screen'];
}

export interface CastVoice {
  profile_id: string | null;
  profile_name?: string | null;
  kind?: 'cloned' | 'designed' | 'preset';
  source?: 'library' | 'designed' | 'manual';
  status?: 'proposed' | 'confirmed' | 'open';
  why?: string;
  replaced?: string | null;
  brief?: string;
  audition?: string;
  generation_id?: string;
  alternatives?: Array<{ profile_id: string; profile_name: string }>;
  candidates?: VoiceCandidate[];
}

export interface Character {
  id: string;
  name: string;
  aliases: string[];
  role: 'narrator' | 'character' | 'host' | 'guest';
  description: string;
  delivery: string;
  range: number;
  voice_brief: string;
  gender: string;
  age: string;
  evidence?: string;
  voice: CastVoice | null;
  history: Array<{ part: string; part_title?: string; note: string; evidence: string; at?: string }>;
  first_part?: string;
  locked?: string[];
  /** The accent or dialect the character always speaks with; reminded on every directed take (ADR-0018). */
  accent?: string;
  /** In a collection: the story this character belongs to. */
  story?: string;
  /** Books: the chapters where they speak and how they develop (from reading the whole book). */
  chapters?: string[];
  arc?: Array<{ part: string; note: string }>;
  relations?: string;
}

export interface WorkPartEntry {
  id: string;
  title: string;
  status: string;
  kind?: string;
  summary?: string;
  segments?: number;
  duration?: number | null;
  /** A chapter of a book: the piece of the book it came from, its group (a part of the book), its approval. */
  entry?: string;
  group?: string;
  approved?: { at: string; cut: string };
}

export type ThoughtVoice = 'character' | 'narrator';

/** How the director iterates an existing sound design: what is kept is decided in code (ADR-0018). */
export type SoundMode = 'revise' | 'add' | 'scenes' | 'anew';

export type BookRole = 'body' | 'title' | 'toc' | 'dedication' | 'preface' | 'afterword' | 'notes' | 'about' | 'colophon';
export type ChapterStage = 'imported' | 'prepared' | 'previewed' | 'produced' | 'approved';

/** One piece of an imported book: a chapter, a tale, the contents, the imprint... */
export interface BookEntry {
  id: string;
  title: string;
  level: number;
  group: string;
  role: BookRole;
  include: boolean;
  why: string;
  chars: number;
  words: number;
  part: string | null;
  divider?: boolean;
}

export interface BookRepair {
  kind: 'initial';
  image: string;
  letter: string;
  count: number;
  sure: boolean;
  examples: string[];
}

export interface BookRecord {
  format: string;
  file: string;
  filename?: string;
  imported_at: string;
  meta: { title?: string; creators?: string[]; translators?: string[]; publisher?: string; identifier?: string; date?: string;
    rights?: string; source?: string; edition?: string; notes?: string; description?: string; language?: string };
  form: 'novel' | 'collection';
  form_why: string;
  form_by?: string;
  entries: BookEntry[];
  items: BookRepair[];
  reading?: { at: string; people: number; places: Array<{ name: string; parts: string[] }>; motifs: Array<{ name: string; what: string; parts: string[] }>;
    telling?: string; telling_why?: string; form?: string; form_why?: string };
}

export interface ChapterState {
  entry: string;
  part: string;
  title: string;
  group: string;
  summary: string;
  minutes: number;
  stage: ChapterStage;
  unvoiced: string[];
  proposed: string[];
  speakers: number;
  to_record?: number;
  recorded?: number;
  spoken?: number;
  uncertain?: number;
  flagged?: number;
  changed_since_approval?: boolean;
  running: string[];
  duration?: number | null;
  preview?: { segments: string[]; why: string; by: string; cut?: string; duration?: number } | null;
  words: number;
}

export interface BookPerson {
  id: string;
  name: string;
  role: string;
  story?: string | null;
  first_part?: string;
  chapters: string[];
  arc: Array<{ part: string; note: string }>;
  accent: string;
  voice?: string | null;
  status?: string | null;
  description: string;
}

export interface StagingVision {
  key: string;
  name: string;
  idea: string;
  narrator: string;
  telling: Telling | '';
  sound: string;
  gains?: string;
  risks?: string;
}

export interface WorkVision {
  options?: StagingVision[];
  recommended?: string;
  chosen?: StagingVision;
  by?: 'author' | 'director';
  intention?: string;
  at?: string;
  /** The narrator each staging asks for, designed once and speaking the same passage (a voice candidate of the narrator). */
  auditions?: Record<string, { generation: string; brief: string; at: string }>;
}

export interface StandingRule {
  id: string;
  text: string;
  by: 'author' | 'director';
  at: string;
  on: boolean;
  from_note?: string;
}

export interface BookView {
  work: Work;
  book: BookRecord & { chapters: ChapterState[]; people: BookPerson[]; rules: StandingRule[] };
  jobs: CreatorJob[];
  history?: HistoryBrief;
}

export interface Work {
  id: string;
  title: string;
  kind: WorkKind;
  language: string;
  bible: { premise: string; style: string; narration: string; format: string; notes: string; sound?: string; locked?: string[] };
  characters: Character[];
  parts: WorkPartEntry[];
  music?: MusicTrack[];
  /** The sound world: places and things with a sound, shared by every chapter or episode. */
  sounds?: SoundEntry[];
  settings: { speaker_tags?: 'keep' | 'skip'; disclosure?: string; pace?: number; render?: 'safe' | 'fast'; expressive?: 'on' | 'off'; dialogue?: DialogueTiming;
    /** The author's amount of sound; absent: the director's proposal is heard. */
    sound?: SoundStance;
    /** Books (ADR-0018): proposed voices wait for the author's approval, or are used as they are. */
    cast_review?: 'ask' | 'auto';
    thoughts?: ThoughtVoice;
    accent_hold?: 'on' | 'off' };
  book?: BookRecord;
  rules?: StandingRule[];
  /** How this production stages the work - a decision apart from understanding it (ADR-0018). */
  vision?: WorkVision;
  updated_at: string;
  created_at: string;
}

export interface WorkSummary {
  id: string;
  title: string;
  kind: WorkKind;
  language: string;
  updated_at: string;
  parts: WorkPartEntry[];
  characters: Array<{ id: string; name: string; voice?: string | null }>;
}

export interface CreatorJob {
  id: string;
  kind: string;
  title: string;
  work_id: string | null;
  part_id: string | null;
  status: 'running' | 'done' | 'failed' | 'cancelled' | 'interrupted';
  phase: string;
  message: string;
  done: number;
  total: number;
  log: Array<{ at: string; message: string }>;
  result: Record<string, unknown> & { plan?: RevisionPlan };
  error: string | null;
  code?: string;
  started_at: string;
  finished_at: string | null;
}

export interface PlanChange {
  id: string;
  speaker?: string;
  direction?: Direction;
  beats?: Array<{ start: string; direction: Direction }>;
  retake?: boolean;
  gap_ms?: number;
  entry?: Entry | null;
  entry_ms?: number | null;
  tempo?: Tempo | null;
  say?: string;
  text?: string;
  /** ADR-0018: what the passage is, whether it is heard, who voices a thought. */
  role?: 'speech' | 'thought' | 'narration' | 'tag';
  speak?: boolean;
  thought_voice?: ThoughtVoice;
}

export interface RevisionPlan {
  understanding: string;
  changes: PlanChange[];
  scene?: { mood: string; direction: string } | null;
  scene_id?: string;
  characters?: Array<{ id: string; delivery?: string; description?: string; accent?: string; voice?: { use?: string; design?: string } }>;
  question?: string;
  note?: string;
  telling?: Telling | '';
  /** People the interpretation missed; changes name them as `new:<name>`. */
  new_characters?: Array<{ name: string; gender?: string; age?: string; description?: string; accent?: string }>;
  /** A standing rule the note asks for (it applies to every chapter). */
  rule?: string;
}

export interface SavedVoice {
  id: string;
  name: string;
  language: string;
  kind: 'cloned' | 'designed' | 'preset';
  description: string;
  cast_as: string[];
}

export interface AssistantStatus {
  provider: 'auto' | 'chatgpt' | 'api';
  active: 'chatgpt' | 'api' | null;
  ready: boolean;
  chatgpt: { signed_in: boolean; email?: string | null; models: string[]; default_model?: string | null; last_error?: string | null };
  api: { base_url: string; model: string; key_stored: boolean; key_hint: string };
  models: Record<string, string>;
  tasks: string[];
  sends: string;
  recent: Array<{ at: string; task: string; provider: string; model: string; chars_in: number; chars_out: number; seconds: number }>;
}

export interface ExportFile {
  kind: string;
  name: string;
  bytes: number;
  mime: string;
}

export interface CueSheet {
  cut: string;
  duration: number;
  created_at: string;
  cues: Array<{ segment: string; speaker: string | null; start: number; end: number; text: string }>;
  envelope: number[];
  music?: Array<{ cue: string; track: string; title?: string; start: number; end: number }>;
  sound?: Array<{ kind: 'ambience' | 'event'; id: string; sound: string; name: string; title?: string; start: number; end: number; level_db: number; license?: string }>;
  sound_stance?: SoundStance;
  stems?: { voice?: string; music?: string; sound?: string };
  credits?: Array<{ asset: string; title?: string; creator?: string; license?: string; source?: string; credit: string | null }>;
}

export interface Overview {
  works: WorkSummary[];
  assistant: { ready: boolean; active: string | null; chatgpt: boolean; email?: string | null };
  jobs: CreatorJob[];
  ffmpeg: boolean;
}

export class CreatorError extends Error {
  code: string;
  status: number;
  constructor(message: string, code = 'error', status = 500) {
    super(message);
    this.code = code;
    this.status = status;
  }
}

const BASE = '/studio-control/creator';

async function call<T>(path: string, method = 'GET', body?: unknown): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${BASE}${path}`, {
      method,
      headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new CreatorError('Studio is not reachable. Start it with tools/studio/app.py.', 'unreachable', 0);
  }
  const text = await response.text();
  let payload: Record<string, unknown> = {};
  try {
    payload = text ? JSON.parse(text) : {};
  } catch {
    throw new CreatorError('The Creator needs the Studio companion. Start Studio with tools/studio/app.py.', 'no_companion', response.status);
  }
  if (!response.ok) {
    const stale = response.status === 404 && path === '/version';
    throw new CreatorError(
      stale ? 'This Studio was started before the Creator existed. Restart Studio once to load it.' : String(payload.detail || `Request failed (${response.status})`),
      stale ? 'stale_companion' : String(payload.code || 'error'),
      response.status,
    );
  }
  return payload as T;
}

const enc = encodeURIComponent;
const workPath = (work: string) => `/works/${enc(work)}`;
const partPath = (work: string, part: string) => `${workPath(work)}/parts/${enc(part)}`;

export interface CreateRequest {
  text?: string;
  premise?: string;
  work_id?: string;
  title?: string;
  part_title?: string;
  kind?: WorkKind | '';
  language?: string;
  minutes?: number;
  note?: string;
  auto: boolean;
  /** Let the director develop the sound of the part too, before it is produced. */
  sound?: boolean;
}

export const creatorApi = {
  version: () => call<{ creator: number; features: string[]; ffmpeg: boolean }>('/version'),
  overview: () => call<Overview>('/overview'),
  assistant: () => call<AssistantStatus>('/assistant'),
  configureAssistant: (payload: Record<string, unknown>) => call<AssistantStatus>('/assistant', 'POST', payload),
  voices: () => call<{ voices: SavedVoice[] }>('/voices'),
  create: (payload: CreateRequest) => call<{ work_id: string; part_id: string; job: CreatorJob }>('/create', 'POST', payload),
  job: (id: string) => call<{ job: CreatorJob }>(`/jobs/${enc(id)}`),
  cancelJob: (id: string) => call<{ job: CreatorJob }>(`/jobs/${enc(id)}/cancel`, 'POST', {}),

  work: (work: string) => call<{ work: Work; usage: { bytes: number; free_bytes: number }; jobs: CreatorJob[] }>(workPath(work)),
  updateWork: (work: string, patch: Record<string, unknown>) => call<{ work: Work }>(workPath(work), 'PATCH', patch),
  deleteWork: (work: string) => call<{ deleted: string }>(workPath(work), 'DELETE'),
  addPart: (work: string, payload: CreateRequest) => call<{ work_id: string; part_id: string; job: CreatorJob }>(`${workPath(work)}/parts`, 'POST', payload),
  cast: (work: string, payload: { characters?: string[]; note?: string; design?: boolean }) => call<{ job: CreatorJob }>(`${workPath(work)}/cast`, 'POST', payload),
  addCharacter: (work: string, payload: Record<string, unknown>) => call<{ work: Work }>(`${workPath(work)}/characters`, 'POST', payload),
  updateCharacter: (work: string, character: string, patch: Record<string, unknown>) =>
    call<{ work: Work }>(`${workPath(work)}/characters/${enc(character)}`, 'PATCH', patch),
  deleteCharacter: (work: string, character: string) => call<{ work: Work }>(`${workPath(work)}/characters/${enc(character)}`, 'DELETE'),
  mergeCharacter: (work: string, character: string, into: string) =>
    call<{ work: Work }>(`${workPath(work)}/characters/${enc(character)}/merge`, 'POST', { into }),
  voiceCandidates: (work: string, character: string, payload: { brief?: string; note?: string }) =>
    call<{ job: CreatorJob }>(`${workPath(work)}/characters/${enc(character)}/candidates`, 'POST', payload),
  keepVoiceCandidate: (work: string, character: string, generation: string) =>
    call<{ work: Work }>(`${workPath(work)}/characters/${enc(character)}/candidates/${enc(generation)}/keep`, 'POST', {}),
  openFolder: (work: string, part?: string) => call<{ opened: string }>(part ? `${partPath(work, part)}/open` : `${workPath(work)}/open`, 'POST', {}),

  part: (work: string, part: string) => call<{ part: Part; jobs: CreatorJob[] }>(partPath(work, part)),
  updatePart: (work: string, part: string, patch: Record<string, unknown>) => call<{ part: Part }>(partPath(work, part), 'PATCH', patch),
  deletePart: (work: string, part: string) => call<{ work: Work }>(partPath(work, part), 'DELETE'),
  interpret: (work: string, part: string, note = '') => call<{ job: CreatorJob }>(`${partPath(work, part)}/interpret`, 'POST', { note }),
  importMusic: async (work: string, file: File, options: { theme?: string; part?: string; title?: string } = {}) => {
    const query = new URLSearchParams({ name: file.name, ...(options.theme ? { theme: options.theme } : {}), ...(options.part ? { part: options.part } : {}), ...(options.title ? { title: options.title } : {}) });
    let response: Response;
    try {
      response = await fetch(`${BASE}${workPath(work)}/music?${query}`, { method: 'PUT', headers: { 'Content-Type': file.type || 'application/octet-stream' }, body: file });
    } catch {
      throw new CreatorError('Studio is not reachable. Start it with tools/studio/app.py.', 'unreachable', 0);
    }
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new CreatorError(String(payload.detail || `Import failed (${response.status})`), String(payload.code || 'error'), response.status);
    return payload as { work: Work; track: MusicTrack };
  },
  updateMusic: (work: string, track: string, patch: Record<string, unknown>) => call<{ work: Work }>(`${workPath(work)}/music/${enc(track)}`, 'PATCH', patch),
  deleteMusic: (work: string, track: string) => call<{ work: Work }>(`${workPath(work)}/music/${enc(track)}`, 'DELETE'),
  /** Edit the score: a `section` or `theme` (+ `patch`), `split`, `merge`, `add_theme`, `remove_theme`, `mix`,
   * `quick` (one | each | proposed | none), or `restore` the score before the last idea. */
  updateScore: (work: string, part: string, payload: Record<string, unknown>) => call<{ part: Part }>(`${partPath(work, part)}/score`, 'POST', payload),
  scoreIdea: (work: string, part: string, note = '') => call<{ job: CreatorJob }>(`${partPath(work, part)}/score/idea`, 'POST', { note }),
  /** The director develops the sound of the part, or revises it from a note; finds the recordings; mixes again.
   * `music`: a musical idea first, in the same job. */
  soundIdea: (work: string, part: string, payload: { note?: string; music?: boolean; mode?: SoundMode; scenes?: string[] }) =>
    call<{ job: CreatorJob }>(`${partPath(work, part)}/sound/idea`, 'POST', payload),
  /** Edit the soundscape: an `event` or `ambience` (+ `patch`), `add_event`, `remove_event`, `add_ambience`,
   * `remove_ambience`, `mix`, `restore` the design before the last idea, or `clear`. */
  updateSoundscape: (work: string, part: string, payload: Record<string, unknown>) =>
    call<{ part: Part; work: Work; created: string[] }>(`${partPath(work, part)}/sound`, 'POST', payload),
  updateSound: (work: string, sound: string, patch: Record<string, unknown>) => call<{ work: Work }>(`${workPath(work)}/sounds/${enc(sound)}`, 'PATCH', patch),
  deleteSound: (work: string, sound: string) => call<{ work: Work }>(`${workPath(work)}/sounds/${enc(sound)}`, 'DELETE'),
  /** Look for recordings: for what `part` plays and has none, or again for one `sound` (with other `query` words). */
  findSounds: (work: string, payload: { sound?: string; query?: string; part?: string }) => call<{ job: CreatorJob }>(`${workPath(work)}/sounds/find`, 'POST', payload),
  /** Give a sound another recording: one of its alternatives (by position) or an asset of the library. */
  useSound: (work: string, sound: string, payload: { alternative?: number; asset?: string }) =>
    call<{ work: Work }>(`${workPath(work)}/sounds/${enc(sound)}/use`, 'POST', payload),
  importSound: async (work: string, file: File, options: { sound?: string; kind?: string } = {}) => {
    const query = new URLSearchParams({ name: file.name, ...(options.sound ? { sound: options.sound } : {}), ...(options.kind ? { kind: options.kind } : {}) });
    let response: Response;
    try {
      response = await fetch(`${BASE}${workPath(work)}/sounds?${query}`, { method: 'PUT', headers: { 'Content-Type': file.type || 'application/octet-stream' }, body: file });
    } catch {
      throw new CreatorError('Studio is not reachable. Start it with tools/studio/app.py.', 'unreachable', 0);
    }
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new CreatorError(String(payload.detail || `Import failed (${response.status})`), String(payload.code || 'error'), response.status);
    return payload as { work: Work; asset: LibrarySound };
  },
  soundLibrary: () => call<{ assets: LibrarySound[]; sources: Array<{ name: string; label: string }>; licences: Record<string, string> }>('/sounds'),
  deleteLibrarySound: (asset: string) => call<{ assets: LibrarySound[] }>(`/sounds/${enc(asset)}`, 'DELETE'),
  /** Tidy the imported text again (a note for the assistant, items to keep as they were). Words never change. */
  tidy: (work: string, part: string, payload: { note?: string; keep?: string[] }) => call<{ job: CreatorJob }>(`${partPath(work, part)}/tidy`, 'POST', payload),
  rewrite: (work: string, part: string, payload: { note?: string; premise?: string; minutes?: number }) =>
    call<{ job: CreatorJob }>(`${partPath(work, part)}/rewrite`, 'POST', payload),
  produce: (work: string, part: string, payload: { segments?: string[]; force?: boolean } = {}) =>
    call<{ job: CreatorJob }>(`${partPath(work, part)}/produce`, 'POST', payload),
  recut: (work: string, part: string) => call<{ job: CreatorJob }>(`${partPath(work, part)}/cut`, 'POST', {}),
  revise: (work: string, part: string, payload: { note: string; segments: string[]; scope: 'selection' | 'scene' | 'part'; apply?: boolean }) =>
    call<{ job: CreatorJob }>(`${partPath(work, part)}/revise`, 'POST', payload),
  applyRevision: (work: string, part: string, plan: RevisionPlan) =>
    call<{ part: Part; touched: string[]; job?: CreatorJob }>(`${partPath(work, part)}/apply`, 'POST', { plan }),
  updateSegments: (work: string, part: string, ids: string[], patch: Record<string, unknown>) =>
    call<{ part: Part }>(`${partPath(work, part)}/segments`, 'POST', { ids, patch }),
  /** Bracket passages and their readings; `ask` asks the assistant (a job), `use` takes the proposals of these passages. */
  brackets: (work: string, part: string, payload: { ask?: boolean; use?: string[] } = {}) =>
    call<BracketsView & { part?: Part; job?: CreatorJob }>(`${partPath(work, part)}/brackets`, 'POST', payload),
  /** Store listening verdicts; `apply` starts the one job that records "again" passages and applies the notes. */
  heard: (work: string, part: string, payload: { verdicts?: Array<{ segment: string; take?: string; verdict: HeardVerdict | null; note?: string }>; apply?: boolean }) =>
    call<{ part: Part; job?: CreatorJob }>(`${partPath(work, part)}/heard`, 'POST', payload),
  splitSegment: (work: string, part: string, segment: string, offset: number) =>
    call<{ part: Part }>(`${partPath(work, part)}/segments/${enc(segment)}/split`, 'POST', { offset }),
  mergeSegment: (work: string, part: string, segment: string) => call<{ part: Part }>(`${partPath(work, part)}/segments/${enc(segment)}/merge`, 'POST', {}),
  /** Every mix of the part, newest first, with the files exported from each. */
  cuts: (work: string, part: string) => call<{ cuts: CutWithFiles[] }>(`${partPath(work, part)}/cuts`),
  cut: (work: string, part: string, cut = 'latest') => call<{ cut: CueSheet; files: ExportFile[]; folder: string }>(`${partPath(work, part)}/cuts/${enc(cut)}`),
  exportFiles: (work: string, part: string, formats: string[], mp3Kbps = 192, cut?: string) =>
    call<{ files: ExportFile[]; all: ExportFile[]; cut: string; folder: string }>(`${partPath(work, part)}/export`, 'POST', { formats, mp3_kbps: mp3Kbps, cut }),
  /** Render a video of a mix (the newest by default). Without `disclosure` the companion uses the work's own line,
   * else the Studio-wide default. */
  exportVideo: (work: string, part: string, format: string, cut?: string) =>
    call<{ job: CreatorJob }>(`${partPath(work, part)}/video`, 'POST', { format, cut }),
  /** Studio-wide defaults for every work (`video_line`: the small print in a video; {date}, {work}, {part}). */
  settings: () => call<CreatorSettings>('/settings'),
  updateSettings: (patch: Partial<CreatorSettings['settings']>) => call<CreatorSettings>('/settings', 'PATCH', patch),

  // ── history (ADR-0014): versions, undo/redo, selective restore ──
  history: (work: string) => call<HistoryView>(`${workPath(work)}/history`),
  saveVersion: (work: string, payload: { name?: string; pinned?: boolean; part?: string } = {}) =>
    call<HistoryView & { version: Version }>(`${workPath(work)}/history/versions`, 'POST', payload),
  updateVersion: (work: string, version: string, patch: { name?: string; pinned?: boolean }) =>
    call<HistoryView>(`${workPath(work)}/history/versions/${enc(version)}`, 'PATCH', patch),
  deleteVersion: (work: string, version: string) => call<HistoryView>(`${workPath(work)}/history/versions/${enc(version)}`, 'DELETE'),
  versionDiff: (work: string, version: string) => call<VersionDiff>(`${workPath(work)}/history/versions/${enc(version)}/diff`),
  /** Restore a version, or only the given aspects of it (keys from its diff). Never overwrites: one undo step. */
  restore: (work: string, payload: { version?: string; step?: string; aspects?: string[] }) =>
    call<RestoreResult>(`${workPath(work)}/history/restore`, 'POST', payload),
  undo: (work: string) => call<UndoResult>(`${workPath(work)}/history/undo`, 'POST', {}),
  redo: (work: string) => call<UndoResult>(`${workPath(work)}/history/redo`, 'POST', {}),
  earlierVoices: (work: string) => call<{ voices: Record<string, EarlierVoice[]> }>(`${workPath(work)}/history/voices`),
  inventory: (work: string, part?: string) => call<Inventory>(`${workPath(work)}/inventory${part ? `?part=${enc(part)}` : ''}`),
  duplicateWork: (work: string, payload: { title?: string; parts?: string[] }) =>
    call<{ work_id: string; work: Work; files: { linked: number; copied: number } }>(`${workPath(work)}/duplicate`, 'POST', payload),
  /** Delete a work for good (`purge`), keeping its exported files in a folder unless `exports` is `delete`. */
  purgeWork: (work: string, exports: 'keep' | 'delete') =>
    call<{ deleted: string; kept_exports: string | null; freed_bytes: number }>(`${workPath(work)}?${new URLSearchParams({ purge: '1', exports })}`, 'DELETE'),
  /** Remove an episode with its mixes; `versions` also removes it from every version (frees its takes). */
  purgePart: (work: string, part: string, options: { exports: 'keep' | 'delete'; versions: boolean }) =>
    call<{ work: Work; kept_exports: string | null; freed_bytes: number; takes_kept: boolean }>(
      `${partPath(work, part)}?${new URLSearchParams({ purge: '1', exports: options.exports, versions: options.versions ? '1' : '0' })}`, 'DELETE'),
  deleteExport: (work: string, part: string, cut: string, name: string) =>
    call<{ cuts: CutWithFiles[] }>(`${partPath(work, part)}/cuts/${enc(cut)}/files/${enc(name)}`, 'DELETE'),

  // ── books (ADR-0018): import a whole book, read it once, a chapter at a time ──
  /** A whole book from a file (EPUB, HTML, Markdown, text): structure only - nothing is interpreted, cast or rendered. */
  importBook: async (file: File, options: { title?: string; form?: 'novel' | 'collection'; language?: string } = {}) => {
    const query = new URLSearchParams({ name: file.name, ...Object.fromEntries(Object.entries(options).filter(([, v]) => v)) as Record<string, string> });
    let response: Response;
    try {
      response = await fetch(`${BASE}/books?${query}`, { method: 'PUT', headers: { 'Content-Type': file.type || 'application/octet-stream' }, body: file });
    } catch {
      throw new CreatorError('Studio is not reachable. Start it with tools/studio/app.py.', 'unreachable', 0);
    }
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new CreatorError(String(payload.detail || `Import failed (${response.status})`), String(payload.code || 'error'), response.status);
    return payload as BookView & { work_id: string };
  },
  book: (work: string) => call<BookView>(`${workPath(work)}/book`),
  updateBook: (work: string, patch: { form?: 'novel' | 'collection'; meta?: Record<string, unknown>; settings?: Record<string, string>; vision?: { choose?: string; intention?: string } }) =>
    call<BookView>(`${workPath(work)}/book`, 'PATCH', patch),
  /** Read the whole book once (a job): the people with their development per chapter, places, motifs, the telling. */
  readBook: (work: string, payload: { parts?: string[]; intention?: string } = {}) => call<{ job: CreatorJob }>(`${workPath(work)}/book/read`, 'POST', payload),
  /** One piece of the book: `include`, `role`, `title`, `merge_next`. */
  updateEntry: (work: string, entry: string, patch: { include?: boolean; role?: BookRole; title?: string; merge_next?: boolean }) =>
    call<BookView>(`${workPath(work)}/book/entries/${enc(entry)}`, 'PATCH', patch),
  /** Hear the stagings (a job): the narrator each one describes, speaking the same passage of the book. */
  auditionStagings: (work: string, keys?: string[]) => call<{ job: CreatorJob }>(`${workPath(work)}/book/auditions`, 'POST', keys ? { keys } : {}),
  fixInitials: (work: string, initials: Record<string, string>) => call<BookView & { changed: string[] }>(`${workPath(work)}/book/initials`, 'POST', { initials }),
  /** Confirm the proposed voices of one chapter's people (or of the whole work). */
  approveCast: (work: string, part?: string) => call<{ work: Work; confirmed: string[] }>(`${workPath(work)}/cast/approve`, 'POST', part ? { part } : {}),
  /** Prepare a chapter (a job): interpret in the knowledge of the book, cast its people, optionally its sound and a preview. */
  prepare: (work: string, part: string, payload: { note?: string; preview?: boolean; sound?: boolean; auto?: boolean } = {}) =>
    call<{ job: CreatorJob }>(`${partPath(work, part)}/prepare`, 'POST', payload),
  /** Record and mix about a minute of the chapter (`segments`: your own choice of passages). */
  preview: (work: string, part: string, segments?: string[]) => call<{ job: CreatorJob }>(`${partPath(work, part)}/preview`, 'POST', segments ? { segments } : {}),
  approvePart: (work: string, part: string, approved = true) => call<{ part: Part }>(`${partPath(work, part)}/approve`, 'POST', { approved }),
  addRule: (work: string, text: string) => call<{ work: Work; rule: StandingRule }>(`${workPath(work)}/rules`, 'POST', { text }),
  updateRule: (work: string, rule: string, patch: { text?: string; on?: boolean }) => call<{ work: Work }>(`${workPath(work)}/rules/${enc(rule)}`, 'PATCH', patch),
  deleteRule: (work: string, rule: string) => call<{ work: Work }>(`${workPath(work)}/rules/${enc(rule)}`, 'DELETE'),
  /** Bring chapters interpreted before a rule existed up to date (a job; nothing is recorded). */
  applyRules: (work: string, parts?: string[]) => call<{ job: CreatorJob }>(`${workPath(work)}/rules/apply`, 'POST', parts ? { parts } : {}),

  // ── moments and shorts (ADR-0019) ──
  moments: (work: string, part?: string) => call<MomentsView>(`${workPath(work)}/moments${part ? `?part=${enc(part)}` : ''}`),
  /** The kept moments of one chapter, for the script's marks. */
  momentMarks: (work: string, part: string) => call<{ marks: MomentMark[] }>(`${workPath(work)}/moments?marks=${enc(part)}`),
  /** Keep a moment: passages of one chapter (`segments`, or `from`/`to`); `extend` grows a moment marked a moment ago. */
  addMoment: (work: string, payload: { part: string; segments?: string[]; from?: string; to?: string; skip?: string[]; title?: string; extend?: string; heard_in?: { cut?: string; at?: number } }) =>
    call<{ moment: Moment; marks: MomentMark[] }>(`${workPath(work)}/moments`, 'POST', payload),
  updateMoment: (work: string, moment: string, patch: { title?: string; note?: string; status?: MomentStatus; skip?: string[]; grow?: { side: 'before' | 'after'; by: 1 | -1 } }) =>
    call<{ moment: Moment }>(`${workPath(work)}/moments/${enc(moment)}`, 'PATCH', patch),
  deleteMoment: (work: string, moment: string) => call<{ deleted: string }>(`${workPath(work)}/moments/${enc(moment)}`, 'DELETE'),
  /** The director looks for moments and proposes shorts (a job); without the assistant the production's facts do. */
  findMoments: (work: string, payload: { parts?: string[]; request?: string; length?: { min: number; max: number } | null }) =>
    call<{ job: CreatorJob }>(`${workPath(work)}/moments/find`, 'POST', payload),
  updateIdea: (work: string, idea: string, patch: { status: 'dismissed' | 'proposed' }) => call<{ idea: MomentIdea }>(`${workPath(work)}/moments/ideas/${enc(idea)}`, 'PATCH', patch),
  updateShortStyle: (work: string, patch: Partial<ShortStyle>) => call<{ style: ShortStyle }>(`${workPath(work)}/moments/style`, 'PATCH', patch),
  createShort: (work: string, payload: { moments?: string[]; idea?: string; clips?: Array<{ part: string; from?: string; to?: string; segments?: string[] }>; title?: string }) =>
    call<ShortView>(`${workPath(work)}/shorts`, 'POST', payload),
  short: (work: string, short: string) => call<ShortView>(`${workPath(work)}/shorts/${enc(short)}`),
  /** Change a short and hear it again at once (the same recordings: never a voice). */
  updateShort: (work: string, short: string, patch: Record<string, unknown>) => call<ShortView>(`${workPath(work)}/shorts/${enc(short)}`, 'PATCH', patch),
  deleteShort: (work: string, short: string) => call<{ deleted: string; kept_exports: number; freed_bytes: number }>(`${workPath(work)}/shorts/${enc(short)}`, 'DELETE'),
  renderShort: (work: string, short: string, force = false) => call<ShortView>(`${workPath(work)}/shorts/${enc(short)}/render`, 'POST', { force }),
  undoShort: (work: string, short: string) => call<ShortView>(`${workPath(work)}/shorts/${enc(short)}/undo`, 'POST', {}),
  redoShort: (work: string, short: string) => call<ShortView>(`${workPath(work)}/shorts/${enc(short)}/redo`, 'POST', {}),
  /** Take the chapters' newest recordings for some clips (or every clip that changed). */
  refreshShort: (work: string, short: string, clips?: string[]) => call<ShortView>(`${workPath(work)}/shorts/${enc(short)}/refresh`, 'POST', clips ? { clips } : {}),
  /** Keep the recordings a short was made with although its chapter changed. */
  keepShortRecordings: (work: string, short: string, clips?: string[]) => call<ShortView>(`${workPath(work)}/shorts/${enc(short)}/keep`, 'POST', clips ? { clips } : {}),
  duplicateShort: (work: string, short: string) => call<ShortView>(`${workPath(work)}/shorts/${enc(short)}/duplicate`, 'POST', {}),
  exportShort: (work: string, short: string, formats: string[], cut?: string) =>
    call<{ files: ExportFile[]; all: ExportFile[]; cut: string; folder: string }>(`${workPath(work)}/shorts/${enc(short)}/export`, 'POST', { formats, ...(cut ? { cut } : {}) }),
  shortVideo: (work: string, short: string, format?: string) => call<{ job: CreatorJob }>(`${workPath(work)}/shorts/${enc(short)}/video`, 'POST', format ? { format } : {}),
  /** The words of a clip's first and last passages, to start or end it inside them. */
  clipWords: (work: string, short: string, clip: string) => call<{ clip: string; passages: ClipWords[] }>(`${workPath(work)}/shorts/${enc(short)}/clips/${enc(clip)}/words`),
};

// ── history types and helpers ────────────────────────────────────────────

export interface HistoryStep { id: string; label: string; at: string; until: string; count: number; part: string | null; kind: string; aspects: number }
export interface HistoryBrief { undo: HistoryStep | null; redo: HistoryStep | null }
export type VersionKind = 'saved' | 'auto' | 'export' | 'initial';
export interface VersionMix { part: string; part_title: string | null; cut: string; exists: boolean; files: ExportFile[] }
export interface Version {
  id: string; at: string; kind: VersionKind; label: string; name: string; pinned: boolean; part: string | null; reason: string;
  cuts: Record<string, string>; mixes: VersionMix[]; current: boolean; parts: string[];
}
export interface HistoryView extends HistoryBrief { versions: Version[]; steps: HistoryStep[]; redo_steps: HistoryStep[] }
export type DiffKind = 'voice' | 'character' | 'work' | 'music' | 'sound' | 'script' | 'part' | 'segment';
export interface DiffItem {
  key: string; kind: DiffKind; part: string | null; part_title: string | null; title: string; then: string; now: string;
  character?: string; segment?: string; fields?: string[];
}
export interface VersionDiff { version: Omit<Version, 'mixes' | 'current' | 'parts'>; items: DiffItem[]; kept: { parts: string[]; characters: string[] }; same: boolean }
export interface RestoreReport {
  applied: string[]; skipped: Array<{ key: string; why: string }>; recreated: string[]; parts: string[]; reused: number; outdated: number;
  mixes: Record<string, string>;
}
export interface RestoreResult { report: RestoreReport; label?: string; same?: boolean; work: Work; history: HistoryBrief }
export interface UndoResult { step: HistoryStep; report: RestoreReport; work: Work; history: HistoryBrief }
export interface EarlierVoice { profile_id: string; profile_name: string | null; kind: string | null; at: string; label: string; version?: string; step?: string }
export interface Inventory {
  work: string; title: string; parts: Array<{ id: string; title: string | null }>; takes: { count: number; bytes: number };
  mixes: { count: number; bytes: number }; exports: Array<ExportFile & { part: string; part_title: string | null; cut: string }>;
  exports_bytes: number; versions: number; in_versions: boolean; music: { count: number; bytes: number } | null; bytes: number;
}

export const VERSION_KINDS: Record<VersionKind, string> = {
  saved: 'saved by you', auto: 'safety point', export: 'exported', initial: 'start of this copy',
};

export function versionTitle(version: Pick<Version, 'name' | 'label'>): string {
  return version.name || version.label;
}

/** Versions newest first as rows: runs of unnamed, unpinned safety points fold into one line (nothing is hidden for
 * good; the line opens). The newest row and anything named, pinned, exported or current always stands alone. */
export type VersionRow = { kind: 'one'; version: Version } | { kind: 'folded'; versions: Version[] };
export function foldVersions(versions: Version[]): VersionRow[] {
  const rows: VersionRow[] = [];
  const quiet = (version: Version, index: number) => index > 0 && version.kind === 'auto' && !version.name && !version.pinned && !version.current;
  versions.forEach((version, index) => {
    const last = rows[rows.length - 1];
    if (!quiet(version, index)) {
      rows.push({ kind: 'one', version });
    } else if (last?.kind === 'folded') {
      last.versions.push(version);
    } else if (last?.kind === 'one' && quiet(last.version, index - 1)) {
      rows[rows.length - 1] = { kind: 'folded', versions: [last.version, version] };
    } else {
      rows.push({ kind: 'one', version });
    }
  });
  return rows;
}

/** A difference grouped the way the versions panel shows it: the cast and the work first, then each episode with its
 * script, music and passages. */
export function groupDiff(items: DiffItem[]): { cast: DiffItem[]; work: DiffItem[]; parts: Array<{ part: string; title: string; items: DiffItem[]; segments: DiffItem[] }> } {
  const parts = new Map<string, { part: string; title: string; items: DiffItem[]; segments: DiffItem[] }>();
  const cast: DiffItem[] = [];
  const work: DiffItem[] = [];
  for (const item of items) {
    if (item.kind === 'voice' || item.kind === 'character') { cast.push(item); continue; }
    if (item.kind === 'work' || !item.part) { work.push(item); continue; }
    const group = parts.get(item.part) ?? { part: item.part, title: item.part_title || item.part, items: [], segments: [] };
    (item.kind === 'segment' ? group.segments : group.items).push(item);
    parts.set(item.part, group);
  }
  cast.sort((a, b) => (a.kind === b.kind ? 0 : a.kind === 'voice' ? -1 : 1));
  return { cast, work, parts: [...parts.values()] };
}

/** What a restore did, in one sentence the user can act on. */
export function restoreMessage(report: RestoreReport, label: string): string {
  if (report.applied.length === 0) return 'Nothing to restore: that is already your working state.';
  const bits = [`${label}.`];
  if (report.reused > 0) bits.push(`${report.reused} passage${report.reused === 1 ? '' : 's'} took ${report.reused === 1 ? 'its' : 'their'} earlier take back.`);
  if (report.outdated > 0) bits.push(`${report.outdated} passage${report.outdated === 1 ? ' needs' : 's need'} a new take: Produce renders only ${report.outdated === 1 ? 'that one' : 'those'}.`);
  const mixes = Object.values(report.mixes);
  if (mixes.some((mix) => mix !== 'current' && mix !== 'outdated' && mix !== 'none')) bits.push('The mix from then plays again.');
  else if (mixes.includes('outdated') && report.outdated === 0) bits.push('Update the mix to hear it (seconds, nothing is rendered).');
  if (report.skipped.length > 0) bits.push(`${report.skipped.length} item${report.skipped.length === 1 ? '' : 's'} could not be brought back.`);
  return bits.join(' ');
}

/** "just now", "12 min ago", "3 h ago", "yesterday 14:02", else a short date. */
export function relativeTime(iso: string, now: number = Date.now()): string {
  const then = new Date(iso).getTime();
  if (!Number.isFinite(then)) return '';
  const seconds = Math.max(0, (now - then) / 1000);
  if (seconds < 50) return 'just now';
  if (seconds < 3600) return `${Math.round(seconds / 60)} min ago`;
  const clock = new Date(then).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
  if (seconds < 6 * 3600) return `${Math.round(seconds / 3600)} h ago`;
  const day = (value: number) => new Date(value).toDateString();
  if (day(then) === day(now)) return `today ${clock}`;
  if (day(then) === day(now - 86_400_000)) return `yesterday ${clock}`;
  return new Date(then).toLocaleString([], { dateStyle: 'short', timeStyle: 'short' });
}

export function stepTitle(step: HistoryStep | null, verb: 'Undo' | 'Redo'): string {
  if (!step) return verb === 'Undo' ? 'Nothing to undo' : 'Nothing to redo';
  return `${verb}: ${step.label}${step.count > 1 ? ` (${step.count} changes)` : ''}`;
}

export const musicUrl = (work: string, track: string) => `${BASE}${workPath(work)}/music/${enc(track)}/audio`;
export const soundUrl = (asset: string) => `${BASE}/sounds/${enc(asset)}/audio`;
export const takeUrl = (work: string, take: string) => `${BASE}${workPath(work)}/takes/${enc(take)}.wav`;
export const momentAudioUrl = (work: string, moment: string, stamp = '') => `${BASE}${workPath(work)}/moments/${enc(moment)}/audio${stamp ? `?v=${enc(stamp)}` : ''}`;
export const shortFileUrl = (work: string, short: string, cut: string, name: string, download = false) =>
  `${BASE}${workPath(work)}/shorts/${enc(short)}/cuts/${enc(cut)}/files/${enc(name)}${download ? '?download=1' : ''}`;
export const cutFileUrl = (work: string, part: string, cut: string, name: string, download = false) =>
  `${BASE}${partPath(work, part)}/cuts/${enc(cut)}/files/${enc(name)}${download ? '?download=1' : ''}`;

// ── pure helpers ─────────────────────────────────────────────────────────

/** Speaker colours: distinct on the dark Studio surface; the narrator keeps a quiet neutral. */
export const SPEAKER_COLOURS = ['#9b8cff', '#54d6ad', '#f3ba63', '#68a8ff', '#ff8fb1', '#7ee0e8', '#c9e265', '#ff9d6c', '#d39bff', '#8fd3a4'];
export const NARRATOR_COLOUR = '#8d95a3';

export function speakerColours(characters: Array<Pick<Character, 'id' | 'role'>>): Record<string, string> {
  const colours: Record<string, string> = {};
  let next = 0;
  for (const character of characters) {
    if (character.role === 'narrator') colours[character.id] = NARRATOR_COLOUR;
    else {
      colours[character.id] = SPEAKER_COLOURS[next % SPEAKER_COLOURS.length];
      next += 1;
    }
  }
  return colours;
}

export type EmotionFamily = 'calm' | 'warm' | 'bright' | 'tense' | 'hot' | 'low' | 'odd';

const FAMILIES: Array<[EmotionFamily, RegExp]> = [
  ['hot', /ang|furious|rage|indign|irritat|outrag|accus|contempt|scorn|defian|stern|reproach|sharp|cross|hostil|aggress/],
  ['tense', /fear|afraid|anxi|uneas|nerv|panic|tense|worr|alarm|dread|urgent|suspici|flustered|defensive|threat|menac/],
  ['low', /sad|sorrow|grief|mourn|weary|tired|gloom|disappoint|dismay|resign|melanch|tear|hurt|subdued|meek|crestfallen|drows|sleep/],
  ['bright', /joy|delight|excit|eager|happy|cheer|triumph|playful|amus|glee|enthusias|thrill|bright|laugh/],
  ['warm', /warm|tender|kind|gentle|affection|encourag|reassur|sympath|fond|loving|soothing|hope/],
  ['odd', /dry|deadpan|iron|sarcas|wry|smug|sly|mock|teas|myster|conspir|whisper|puzzl|curious|bewilder|probing|corrective|pointed|blunt/],
];

/** A coarse colour family for an emotion word, so a scene's dramaturgy is visible at a glance. */
export function emotionFamily(emotion: string | undefined): EmotionFamily {
  const word = (emotion || '').toLowerCase();
  for (const [family, pattern] of FAMILIES) if (pattern.test(word)) return family;
  return 'calm';
}

export function formatClock(seconds: number | null | undefined): string {
  if (seconds == null || !Number.isFinite(seconds)) return '–';
  const total = Math.max(0, Math.round(seconds));
  const minutes = Math.floor(total / 60);
  const hours = Math.floor(minutes / 60);
  const rest = String(total % 60).padStart(2, '0');
  return hours ? `${hours}:${String(minutes % 60).padStart(2, '0')}:${rest}` : `${minutes}:${rest}`;
}

export function formatBytes(bytes: number): string {
  if (bytes >= 1e9) return `${(bytes / 1e9).toFixed(1)} GB`;
  if (bytes >= 1e6) return `${(bytes / 1e6).toFixed(1)} MB`;
  return `${Math.max(1, Math.round(bytes / 1e3))} kB`;
}

/** Rough spoken length of a text (150 words per minute), for the estimate shown before producing. */
export function estimateMinutes(text: string): number {
  const words = text.trim().split(/\s+/).filter(Boolean).length;
  return words / 150;
}

/** Does this input read like a finished text, or like an idea to be developed? */
export function guessIntent(input: string): 'text' | 'idea' {
  const text = input.trim();
  if (!text) return 'text';
  const words = text.split(/\s+/).length;
  const lines = text.split('\n').filter((line) => line.trim());
  const scripted = lines.length >= 2 && lines.filter((line) => /^\s*\[?[\p{L}][\p{L}\d .'-]{0,38}\]?\s*(\([^)]*\))?\s*[:|]\s*\S/u.test(line)).length >= lines.length / 2;
  const asks = /^(write|create|make|develop|imagine|an? (story|episode|podcast|dialogue|play|scene)|schreib|erstelle|entwickle|mach|eine? (geschichte|folge|episode|podcast|h[öo]rspiel|szene)|ein h[öo]rspiel)\b/i.test(text);
  if (scripted) return 'text';
  if (asks) return 'idea';
  if (words >= 90 || lines.length >= 4) return 'text';
  if (/["“„»'‘]/.test(text) && words >= 30) return 'text';
  return words < 70 ? 'idea' : 'text';
}

export function stateLabel(segment: Pick<Segment, 'state'>): string {
  const state = segment.state;
  switch (state.state) {
    case 'ok':
      if (state.heard === 'again') return 'To record again';
      if (state.heard === 'wrong') return 'Wrong feeling';
      return state.level === 'fail' ? 'Take has a defect' : state.level === 'warn' ? 'Take to check' : state.heard === 'good' ? 'Heard: good' : 'Ready';
    case 'missing': return 'Not rendered yet';
    case 'pending': return 'Rendering';
    case 'stale': return state.why === 'voice' ? 'Voice changed' : state.why === 'text' ? 'Wording changed' : state.why === 'reading' ? 'Reading changed' : state.why === 'retake' ? 'Retake requested' : state.why === 'interruption' ? 'Interruption changed' : 'Direction changed';
    case 'unvoiced': return 'No voice yet';
    default: return 'Not spoken';
  }
}

export function partProgress(counts: PartCounts): { toRender: number; label: string } {
  const toRender = counts.missing + counts.stale;
  if (!counts.spoken) return { toRender: 0, label: 'Nothing to voice yet' };
  if (counts.unvoiced === counts.spoken) return { toRender: 0, label: `${counts.spoken} passages · no voices cast yet` };
  const parts = [`${counts.spoken} passages`];
  if (counts.ok) parts.push(`${counts.ok} ready`);
  if (toRender) parts.push(`${toRender} to render`);
  if (counts.unvoiced) parts.push(`${counts.unvoiced} without a voice`);
  return { toRender, label: parts.join(' · ') };
}

/** The picked take of a segment, if any. */
export function pickedTake(segment: Pick<Segment, 'takes' | 'pick'>): Take | undefined {
  return segment.takes.find((take) => take.id === segment.pick);
}

// ── listening queue ──────────────────────────────────────────────────────

/** `check`: what the screen doubts or cannot judge, and new takes; `unheard`: everything without a verdict. */
export type ListenMode = 'check' | 'unheard';

export interface ListenItem {
  segment: Segment;
  take: Take;
  /** The passage spoken just before, for the ear to arrive in the scene. */
  context?: { segment: Segment; take: Take };
  /** Why this take is worth hearing, in the screen's own words. */
  why: string[];
  /** The screen doubts it, cannot judge it, or it is a new take. */
  doubtful: boolean;
}

const NEW_TAKE: Record<string, string> = { retake: 'A new take.', revise: 'A new take after your note.' };

/** Every current pick of a part, in reading order, with the passage before it. */
export function listenItems(part: Pick<Part, 'segments'>): ListenItem[] {
  const items: ListenItem[] = [];
  let context: ListenItem['context'];
  for (const segment of part.segments) {
    const take = segment.state.state === 'ok' ? pickedTake(segment) : undefined;
    if (!take || take.status !== 'ok') continue;
    const reasons = take.screen?.reasons ?? [];
    const why = reasons.map((reason) => reason.message);
    if (NEW_TAKE[take.reason ?? '']) why.push(NEW_TAKE[take.reason ?? '']);
    const doubtful = take.screen?.level === 'warn' || take.screen?.level === 'fail' || reasons.some((reason) => reason.level === 'ear') || !!NEW_TAKE[take.reason ?? ''];
    items.push({ segment, take, context, why, doubtful });
    context = { segment, take };
  }
  return items;
}

/** The passages to listen to. A pick with a verdict has been heard and is left out. */
export function listenQueue(part: Pick<Part, 'segments'>, mode: ListenMode): ListenItem[] {
  return listenItems(part).filter((item) => !item.segment.state.heard && (mode === 'unheard' || item.doubtful));
}

export function listenSeconds(items: ListenItem[]): number {
  return items.reduce((total, item) => total + (item.take.duration ?? 0), 0);
}

export const HEARD_LABELS: Record<HeardVerdict, string> = { good: 'good', again: 'record again', wrong: 'wrong feeling' };

/** What a plan change does, in words, for the review list. */
export function describeChange(change: PlanChange, names: Record<string, string>): string {
  const parts: string[] = [];
  if (change.speaker) parts.push(`speaker → ${change.speaker.startsWith('new:') ? `${change.speaker.slice(4)} (new)` : names[change.speaker] || change.speaker}`);
  if (change.role) parts.push({ speech: 'speech', thought: 'a thought', narration: 'narration', tag: 'an attribution' }[change.role]);
  if (change.speak !== undefined) parts.push(change.speak ? 'heard (an exception)' : 'not heard');
  if (change.thought_voice) parts.push(change.thought_voice === 'narrator' ? 'thought voiced by the narrator' : 'thought voiced by the character');
  if (change.beats?.length) parts.push(`${change.beats.length} beats: ${change.beats.map((beat) => beat.direction.emotion || 'directed').join(' → ')}`);
  if (change.direction?.event) parts.push(EVENT_LABELS[change.direction.event]);
  if (change.direction) parts.push(change.direction.instruct ? `${change.direction.emotion || 'direction'}: ${change.direction.instruct}` : 'back to the natural delivery');
  if (change.text) parts.push('new wording');
  if (change.say) parts.push(`read as “${change.say}”`);
  if (change.gap_ms != null) parts.push(`pause ${change.gap_ms} ms before`);
  if (change.entry !== undefined) parts.push(change.entry ? ENTRY_LABELS[change.entry].label.toLowerCase() : 'an ordinary turn');
  if (change.tempo !== undefined) parts.push(change.tempo ? `from here on ${TEMPO_LABELS[change.tempo]}: ${TEMPO_HINTS[change.tempo]}` : 'the tempo of the scene again');
  if (change.retake && !parts.length) parts.push('record again');
  return parts.join(' · ');
}

export const EVENT_LABELS: Record<ExpressiveEvent, string> = { whisper: 'whispered', laugh: 'with a laugh', cry: 'crying' };

/** How a take was made, in the words the take list shows. */
export function takeMethod(take: Pick<Take, 'engine' | 'method' | 'donor' | 'runon'>): string {
  if (take.runon) return 'in full flow · runs on past the text here, the mix cuts it where the other voice comes in';
  if (take.method === 'performance') return take.donor?.kind === 'event' ? 'performed · a heard event, transferred' : 'performed · a designed donor, transferred';
  if (take.method === 'directed-fallback') return 'directed · expressive method unavailable';
  return take.engine === 'qwen' ? 'faithful' : 'directed';
}

const INTAKE_WORDS: Record<string, string> = {
  drop_lines: 'lines removed', join_hyphenated: 'split words joined', unwrap: 'line breaks joined', speaker_lines: 'speakers recognised',
  clean_characters: 'invisible characters removed', replace: 'layout fixes',
};

/** What the intake did, in one line ("12 split words joined · 3 lines removed"). */
export function intakeSummary(record: Pick<IntakeRecord, 'summary'>): string {
  return Object.entries(record.summary).map(([op, count]) => `${count} ${INTAKE_WORDS[op] ?? op}`).join(' · ');
}

/** The music's level under the voices, as the companion names it (music.MIX_LEVELS). */
export const MIX_LEVELS: Array<[number, string]> = [[-19, 'Low'], [-15, 'Medium'], [-11, 'High']];
export const SECTION_LEVEL_LABELS: Record<SectionLevel, string> = { quieter: 'quieter', normal: 'normal', louder: 'louder' };

// ── sound direction (ADR-0016) ───────────────────────────────────────────

export const STANCES: SoundStance[] = ['off', 'subtle', 'atmospheric', 'cinematic'];
export const STANCE_LABELS: Record<SoundStance, string> = { off: 'Voices only', subtle: 'Subtle', atmospheric: 'Atmospheric', cinematic: 'Cinematic' };
export const STANCE_HINTS: Record<SoundStance, string> = {
  off: 'No sound design is heard. The plan stays.',
  subtle: 'The places, quietly, and only the sounds the story needs.',
  atmospheric: 'The places and the sounds that add atmosphere.',
  cinematic: 'Everything the director planned, a little fuller.',
};
export const TIER_LABELS: Record<number, string> = { 1: 'the story needs it', 2: 'atmosphere', 3: 'ornament' };
/** The lowest stance at which an event of this tier is heard by itself. */
export const TIER_STANCE: Record<number, SoundStance> = { 1: 'subtle', 2: 'atmospheric', 3: 'cinematic' };
export const WHERE_LABELS: Record<SoundEvent['where'], string> = { before: 'before the line', under: 'under the line', after: 'after the line' };
export const LICENCE_LABELS: Record<string, string> = { cc0: 'CC0', pdm: 'Public domain', by: 'CC BY', own: 'Your file' };

/** Why an item is silent, in words for the author. */
export function silenceReason(item: { why_not?: SoundSilence; tier?: number }): string {
  switch (item.why_not) {
    case 'off': return 'sound is off';
    case 'muted': return 'switched off';
    case 'stance': return `heard from “${STANCE_LABELS[TIER_STANCE[item.tier ?? 3]]}”`;
    case 'waiting': return 'waiting for a recording';
    case 'passage': return 'its passage is muted';
    case 'dry': return 'no sound here';
    default: return '';
  }
}

/** The sounds this part would play at the current stance that have no recording yet. */
export function missingSounds(work: Pick<Work, 'sounds'>, scape: Soundscape | undefined): SoundEntry[] {
  if (!scape) return [];
  const waiting = new Set([...scape.ambiences, ...scape.events].filter((item) => item.why_not === 'waiting').map((item) => item.sound));
  return (work.sounds ?? []).filter((entry) => waiting.has(entry.id));
}

/** Ambiences and events grouped by the scene their passage is in, in the order of the text. */
export function soundByScene(part: Pick<Part, 'scenes' | 'segments' | 'score'>, scape: Soundscape | undefined):
  Array<{ scene: Scene; sections: ScoreSection[]; ambiences: Ambience[]; events: SoundEvent[] }> {
  const sceneOf = new Map(part.segments.map((segment) => [segment.id, segment.scene]));
  const index = new Map(part.segments.map((segment, k) => [segment.id, k]));
  const at = (id: string) => index.get(id) ?? 0;
  return part.scenes.map((scene) => ({
    scene,
    sections: (part.score?.sections ?? []).filter((section) => sceneOf.get(section.from) === scene.id),
    ambiences: (scape?.ambiences ?? []).filter((item) => sceneOf.get(item.from) === scene.id),
    events: (scape?.events ?? []).filter((item) => sceneOf.get(item.at) === scene.id).sort((a, b) => at(a.at) - at(b.at)),
  }));
}

export const KIND_LABELS: Record<WorkKind, string> = { story: 'Story', book: 'Book', podcast: 'Podcast', drama: 'Audio play', other: 'Text' };
export const partNoun = (kind: WorkKind): string => (kind === 'podcast' || kind === 'drama' ? 'episode' : kind === 'book' ? 'chapter' : 'part');


// ── books (ADR-0018) ─────────────────────────────────────────────────────

export const BOOK_ROLE_LABELS: Record<BookRole, string> = {
  body: 'Story', title: 'Title page', toc: 'Contents', dedication: 'Dedication', preface: 'Preface', afterword: 'Afterword or appendix',
  notes: 'Notes, glossary, index', about: 'About the author', colophon: 'Imprint, licence',
};

export const CHAPTER_STAGE_LABELS: Record<ChapterStage, string> = {
  imported: 'not prepared', prepared: 'prepared', previewed: 'preview ready', produced: 'produced', approved: 'approved',
};

/** People of a novel whose chapters nobody prepared yet and who have no voice: they are cast when one of their
 * chapters is prepared (ADR-0018), so they are not "open" now. */
export function laterInTheBook(work: Work): Set<string> {
  if (!work.book || work.book.form === 'collection') return new Set();
  const prepared = new Set(work.parts.filter((entry) => (entry.segments ?? 0) > 0).map((entry) => entry.id));
  return new Set(work.characters.filter((character) => !character.voice?.profile_id && (character.chapters?.length ?? 0) > 0
    && !character.chapters!.some((part) => prepared.has(part))).map((character) => character.id));
}

export interface BookStep {
  kind: 'read' | 'prepare' | 'review' | 'approve' | 'choose' | 'done';
  chapter?: ChapterState;
  noun: 'chapter' | 'tale';
}

/** The one next step of a book: read it (a novel, once), prepare the first chapter not approved, listen to its
 * voices and preview, produce it, approve it - then the next. A collection has no order: the tale in work comes
 * first, otherwise the author chooses one. */
export function nextBookStep(view: BookView): BookStep {
  const book = view.book;
  const noun = book.form === 'collection' ? 'tale' : 'chapter';
  const working = book.chapters.find((chapter) => chapter.stage === 'prepared' || chapter.stage === 'previewed');
  const produced = book.chapters.find((chapter) => chapter.stage === 'produced');
  if (book.form === 'collection') {
    if (working) return { kind: 'review', chapter: working, noun };
    if (produced) return { kind: 'approve', chapter: produced, noun };
    return book.chapters.length && book.chapters.every((chapter) => chapter.stage === 'approved') ? { kind: 'done', noun } : { kind: 'choose', noun };
  }
  const chapter = book.chapters.find((item) => item.stage !== 'approved');
  if (!chapter) return { kind: 'done', noun };
  if (!book.reading && book.chapters.every((item) => item.stage === 'imported')) return { kind: 'read', chapter, noun };
  if (chapter.stage === 'imported') return { kind: 'prepare', chapter, noun };
  if (chapter.stage === 'produced') return { kind: 'approve', chapter, noun };
  return { kind: 'review', chapter, noun };
}

// ── moments and shorts (ADR-0019) ────────────────────────────────────────

export type MomentStatus = 'saved' | 'proposed' | 'dismissed';
export type MomentBy = 'author' | 'director' | 'facts';
export type EvidenceLevel = 'heard' | 'mixed' | 'text';
export type Transition = 'cut' | 'pause' | 'crossfade' | 'dip' | 'music';
export type ShortFormat = 'short' | 'square' | 'landscape';

export interface MomentEvidence { level: EvidenceLevel; passages: number; heard_good?: number; strong?: number; doubts?: number; events?: string[]; speakers?: string[]; cut?: string | null }
export interface MomentPassage { id: string; speaker: string | null; role: string; text: string; heard: boolean; left_out: boolean; seconds?: number }
export interface Moment {
  id: string; part: string; from: string; to: string; skip: string[]; title: string; note?: string; kind?: string; hook?: string; why?: string; listen?: string;
  standalone?: number; spoiler?: 'none' | 'minor' | 'major'; by: MomentBy; status: MomentStatus; run?: string; request?: string;
  /** beat (works at once, to ~20 s) · scene · arc; the director's strength 1-5; what lands, and what a stranger hears first */
  form?: 'beat' | 'scene' | 'arc'; strength?: number | null; payoff?: string; opening?: string; echo?: string;
  seconds: number | null; measured: boolean; quote: string; evidence: MomentEvidence; passages: MomentPassage[]; part_title: string | null;
  anchor: 'ok' | 'part_gone' | 'passages_gone' | 'nothing_heard'; mix?: string | null; at?: { cut: string; start: number; end: number } | null;
  heard_in?: { cut?: string; at?: number }; created_at?: string; updated_at?: string;
}
export interface MomentMark { id: string; title: string; from: string; to: string; segments: string[]; by: MomentBy }
export interface IdeaClip { moment: string; transition: Transition; from?: string; to?: string; partial?: boolean; title?: string | null; part_title?: string | null; seconds?: number | null; level?: EvidenceLevel | null; missing?: boolean }
export interface MomentIdea {
  /** where the director thinks it works best: a story, a short for a feed, a listening sample, ... */
  use?: string;
  id: string; title: string; kind: 'standalone' | 'montage' | 'character' | 'trailer'; idea: string; why: string; clips: IdeaClip[]; music: string;
  length_s: number | null; hook: string; caption: string; end_card: string; by: MomentBy; status: 'proposed' | 'built' | 'dismissed'; short?: string | null;
  run?: string; request?: string; seconds: number; playable: boolean; created_at?: string;
}
export interface MomentRun { id: string; at: string; request: string; length: { min: number; max: number } | null; parts: string[]; by: 'director' | 'facts'; notes: Record<string, string>; problems: string[]; moments?: number; ideas?: number }
export interface ShortStyle { format: ShortFormat; track: string | null; level: 'low' | 'medium' | 'high'; end_card: string; target: { min: number; max: number } | null }
export interface ShortBrief {
  id: string; title: string; hook: string; format: ShortFormat; clips: number; parts: string[]; duration: number | null; render: string | null;
  exports: number; changed: number; updated_at: string; created_at: string; by: MomentBy;
}
export interface MusicChoice { id: string; title: string; duration_s?: number }
export interface MomentsView {
  moments: Moment[]; ideas: MomentIdea[]; runs: MomentRun[]; style: ShortStyle; dismissed: number; shorts: ShortBrief[];
  dismissed_list: Array<{ id: string; title: string; part: string; by: MomentBy }>;
  parts: Array<{ id: string; title: string; mixed: boolean; status: string }>; tracks: MusicChoice[]; jobs: CreatorJob[];
}
export interface ClipState { state: 'current' | 'same' | 'changed' | 'pending' | 'gone' | 'unmixed'; reasons: string[]; cut?: string; kept?: boolean }
export interface ShortClipRow {
  id: string; part: string; part_title: string | null; cut: string; source: string; from: string; to: string; start: number; end: number;
  voice_start: number; voice_end: number; transition: { kind: Transition; ms: number } | null; estimated_cut: boolean; music: boolean; sound: boolean;
}
export interface ShortClip {
  id: string; part: string; from: string; to: string; skip: string[]; moment: string | null; start_word: number; end_word: number | null;
  /** Seconds the voice takes to fade away after the end word, instead of stopping there (only with an end word). */
  end_fade?: number;
  keep_music: boolean; keep_sound: boolean; layers_db: number; gain_db: number; lead_s?: number; tail_s?: number;
  transition: { kind: Transition; ms: number }; source: string | null; part_title: string | null;
  passages: Array<{ id: string; speaker: string; speaker_id: string | null; role: string; text: string; left_out: boolean }>;
  around: { before: { id: string; text: string; speaker: string } | null; after: { id: string; text: string; speaker: string } | null };
  state: ClipState; recording: { cut: string; at: string; preview: boolean } | null; placed?: ShortClipRow;
}
export interface ShortBed { track: string | null; level: 'low' | 'medium' | 'high'; intro_s: number; outro_s: number; offset_s: number }
export interface Short {
  id: string; title: string; hook: string; caption: string; end_card: string; format: ShortFormat; target: { min: number; max: number } | null;
  bed: ShortBed; clips: ShortClip[]; created_at: string; updated_at: string; by: MomentBy; from_idea?: string | null;
}
export interface ShortRender {
  id: string; at: string; duration: number; signature: string; current: boolean; clips: ShortClipRow[];
  cues: Array<{ segment: string; start: number; end: number; speaker: string; text: string; clip: string; part: string; passage: string }>;
  envelope: number[]; credits: Array<{ title?: string; credit?: string | null; license?: string }>; bed: { track: string; title: string } | null;
  estimated: boolean; files: ExportFile[];
  /** What the render measures (moments.check): voice outside the kept lines, silences heard, loudness, true peak. */
  qa?: { ok: boolean; problems: string[]; lufs: number | null; true_peak_db: number | null; leak_db: number; clipped: number;
    silences: Array<{ clip: string; asked_ms: number; heard_ms: number }> } | null;
}
export interface ShortView {
  short: Short; render: ShortRender | null; renders: Array<{ id: string; at: string; duration: number; files: ExportFile[] }>;
  steps: { undo: string | null; redo: string | null }; speakers: Record<string, string>; tracks: MusicChoice[]; jobs: CreatorJob[];
  problems?: string[]; refreshed?: number; step?: string;
}
export interface ClipWords { passage: string; text: string; words: string[]; measured: boolean[]; estimated: boolean; first: boolean; last: boolean }

export const TRANSITION_LABELS: Record<Transition, string> = { cut: 'Hard cut', pause: 'Pause', crossfade: 'Crossfade', dip: 'Dip', music: 'Through the music' };
export const TRANSITION_HINTS: Record<Transition, string> = {
  cut: 'The next clip comes in at once: comedy, a sharp contrast, lines that follow on.',
  pause: 'A breath of silence between two places.',
  crossfade: 'The two places blend into each other under the pause.',
  dip: 'Fade to silence and back: time passes, the scene changes.',
  music: 'The music of the short carries across; the places step back.',
};
export const TRANSITION_MS: Record<Transition, number> = { cut: 250, pause: 900, crossfade: 1200, dip: 1000, music: 1600 };
export const EVIDENCE_LABELS: Record<EvidenceLevel, string> = { heard: 'heard by you', mixed: 'in the mix', text: 'text only' };
export const EVIDENCE_HINTS: Record<EvidenceLevel, string> = {
  heard: 'Every take in it was heard by you and kept.',
  mixed: 'Produced and in a mix; not every take was heard by you yet.',
  text: 'The chapter is not produced yet: a candidate from the text. Produce the chapter to hear it.',
};
export const LENGTH_PRESETS: Array<{ label: string; value: { min: number; max: number } | null }> = [
  { label: 'Director decides', value: null }, { label: '15–20 s', value: { min: 15, max: 20 } }, { label: '30–60 s', value: { min: 30, max: 60 } },
  { label: '60–90 s', value: { min: 60, max: 90 } }, { label: 'up to 2 min', value: { min: 90, max: 120 } },
];
export const MOMENT_BY: Record<MomentBy, string> = { author: 'yours', director: 'the director', facts: 'production facts' };

/** Where a short stands against the length it aims at: `short`, `fits` or `long`. */
export function lengthFit(seconds: number | null | undefined, target: { min: number; max: number } | null): 'short' | 'fits' | 'long' | null {
  if (seconds == null || !target) return null;
  if (seconds < target.min - 0.5) return 'short';
  if (seconds > target.max + 0.5) return 'long';
  return 'fits';
}

/** A passage for a card: whitespace folded, cut at a word with an ellipsis. */
export function passageQuote(text: string, limit = 120): string {
  const clean = text.replace(/\s+/g, ' ').trim();
  return clean.length > limit ? `${clean.slice(0, limit).replace(/\s+\S*$/, '')}…` : clean;
}

/** Which passages M marks while the mix plays: the one heard now, and the one before it when the current one began
 * less than `reaction` seconds ago (M is pressed after something was heard). `order`: the passages of the mix in
 * order with their start times. */
export function markRange(order: Array<{ segment: string; start: number }>, now: number, reaction = 1.5): string[] {
  let index = -1;
  for (let k = 0; k < order.length; k += 1) if (order[k].start <= now + 0.05) index = k;
  if (index < 0) return order.length ? [order[0].segment] : [];
  const current = order[index];
  return now - current.start < reaction && index > 0 ? [order[index - 1].segment, current.segment] : [current.segment];
}
