import type { Generation, ModelStatus, Profile } from './types';

/**
 * Voice design domain logic for Studio.
 *
 * Product model ("Design then Clone", Qwen's documented workflow):
 *   brief (designed profile) -> takes (VoiceDesign generations, each a NEW
 *   random speaker) -> keep one take -> saved voice (cloned Qwen Base profile
 *   whose reference is that exact take + its exact text).
 *
 * A designed profile is a draft brief, not an identity. Everything that needs
 * a stable voice (Create, Batch, Podcast, MCP) uses the saved clone.
 */

export const DESIGN_ENGINE = 'qwen_voice_design' as const;
export const VOICE_DESIGN_MODEL = 'qwen-voice-design-1.7B';
export const MAX_DESIGN_LINE_CHARS = 350;
export const REFERENCE_MIN_SECONDS = 2;
export const REFERENCE_MAX_SECONDS = 30;
export const REFERENCE_IDEAL_MAX_SECONDS = 20;
/** Server accepts 2,000; long descriptions measured fine (LEARNINGS L-2026-11-10). */
export const MAX_BRIEF_CHARS = 1500;

const LANGUAGE_NAMES: Record<string, string> = {
  de: 'German', en: 'English', fr: 'French', es: 'Spanish', it: 'Italian',
  pt: 'Portuguese', zh: 'Chinese', ja: 'Japanese', ko: 'Korean', ru: 'Russian',
};

export function languageName(code: string): string {
  return LANGUAGE_NAMES[code] || code;
}

/**
 * Default test lines double as the saved voice's reference recording, so they
 * aim for ~8-15 s of varied, natural speech (questions, pauses, numbers).
 */
export const DEFAULT_DESIGN_LINES: Record<string, string> = {
  de: 'Schön, dass Sie da sind. Heute nehme ich Sie mit auf eine kleine Reise – zu Geschichten, Fragen und Ideen, die uns überraschen. Sind Sie bereit?',
  en: 'Welcome, I am glad you are here. Today I will take you on a short journey through stories, questions, and ideas that might surprise us. Ready?',
  fr: 'Bienvenue, je suis ravi de vous retrouver. Aujourd’hui, je vous emmène dans un petit voyage à travers des histoires et des idées surprenantes. Prêts ?',
  es: 'Bienvenidos, me alegra que estén aquí. Hoy les llevo de viaje por historias, preguntas e ideas que quizá nos sorprendan. ¿Están listos?',
  it: 'Benvenuti, sono contento che siate qui. Oggi vi porto in un piccolo viaggio tra storie, domande e idee che potrebbero sorprenderci. Pronti?',
  pt: 'Bem-vindos, que bom que estão aqui. Hoje vou levá-los numa pequena viagem por histórias, perguntas e ideias que podem nos surpreender. Prontos?',
  zh: '欢迎你来到这里。今天我想带你踏上一段小小的旅程，一起听故事、提问题，也许还会有一些意想不到的惊喜。准备好了吗？',
  ja: 'ようこそ、来てくれてうれしいです。今日は物語や疑問、思いがけないアイデアをめぐる小さな旅にご案内します。準備はいいですか？',
  ko: '와 주셔서 반갑습니다. 오늘은 이야기와 질문, 그리고 뜻밖의 아이디어로 가득한 작은 여행을 함께 떠나 보려고 합니다. 준비되셨나요?',
  ru: 'Добро пожаловать, я рад, что вы здесь. Сегодня я приглашаю вас в небольшое путешествие по историям, вопросам и неожиданным идеям. Готовы?',
};

export function defaultDesignLine(language: string): string {
  return DEFAULT_DESIGN_LINES[language] || DEFAULT_DESIGN_LINES.en;
}

export type TraitGroup = {
  label: string;
  /** Exclusive groups keep at most one option (e.g. a voice is male OR female). */
  exclusive?: boolean;
  options: Array<{ label: string; phrase: string }>;
};

/** English phrases: Qwen VoiceDesign is documented with English/Chinese briefs. */
export function traitGroups(language: string): TraitGroup[] {
  return [
    { label: 'Voice', exclusive: true, options: [
      { label: 'Female', phrase: 'female voice' },
      { label: 'Male', phrase: 'male voice' },
    ] },
    // Age needs audible acoustics: "in their sixties" alone sounds like forty
    // (LEARNINGS L-2026-11-10). Phrases avoid commas so toggling stays exact.
    { label: 'Age', exclusive: true, options: [
      { label: '20s', phrase: 'in their twenties with a youthful bright timbre' },
      { label: '40s', phrase: 'in their forties with a mature settled voice' },
      { label: '60s', phrase: 'in their late sixties with an aged voice: thinner slightly rough timbre and a slower tempo' },
      { label: '80+', phrase: 'about 85 years old with a frail thin quavering voice and slow hesitant speech' },
    ] },
    { label: 'Tone', options: [
      { label: 'Warm', phrase: 'warm timbre' },
      { label: 'Bright', phrase: 'bright, clear timbre' },
      { label: 'Deep', phrase: 'deep, resonant voice' },
      { label: 'Husky', phrase: 'slightly husky texture' },
    ] },
    { label: 'Delivery', options: [
      { label: 'Calm', phrase: 'calm, unhurried pace' },
      { label: 'Lively', phrase: 'lively, energetic delivery' },
      { label: 'Precise', phrase: 'clear, precise articulation' },
      { label: 'Intimate', phrase: 'soft, intimate delivery' },
    ] },
    { label: 'Character', options: [
      { label: 'Curious', phrase: 'curious and engaged' },
      { label: 'Friendly', phrase: 'friendly and approachable' },
      { label: 'Authoritative', phrase: 'confident and authoritative' },
      { label: 'Playful', phrase: 'playful with a light smile' },
    ] },
    { label: 'Accent', options: [
      { label: `Native ${languageName(language)}`, phrase: `native ${languageName(language)} speaker with standard pronunciation` },
    ] },
  ];
}

function escapeRegExp(value: string): string {
  return value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

/** Whole-phrase match: "male voice" must not match inside "female voice". */
export function briefHasPhrase(brief: string, phrase: string): boolean {
  return new RegExp(`(^|[^\\p{L}])${escapeRegExp(phrase)}($|[^\\p{L}])`, 'iu').test(brief);
}

/**
 * Toggle a trait phrase in a comma-separated brief without duplicating it.
 * ``siblings`` are the other options of an exclusive group; selecting one
 * removes them.
 */
export function toggleTrait(brief: string, phrase: string, siblings: string[] = []): string {
  const parts = brief.split(',').map((part) => part.trim()).filter(Boolean);
  const lower = phrase.toLowerCase();
  if (parts.some((part) => part.toLowerCase() === lower)) {
    return parts.filter((part) => part.toLowerCase() !== lower).join(', ');
  }
  if (briefHasPhrase(brief, phrase)) return brief;
  const others = new Set(siblings.map((sibling) => sibling.toLowerCase()).filter((sibling) => sibling !== lower));
  const kept = parts.filter((part) => !others.has(part.toLowerCase()));
  return [...kept, phrase].join(', ').slice(0, MAX_BRIEF_CHARS);
}

export type ReferenceFit = 'pending' | 'too-short' | 'good' | 'long' | 'too-long';

export function referenceFit(durationSeconds: number | null | undefined): ReferenceFit {
  if (!durationSeconds) return 'pending';
  if (durationSeconds < REFERENCE_MIN_SECONDS) return 'too-short';
  if (durationSeconds > REFERENCE_MAX_SECONDS) return 'too-long';
  if (durationSeconds > REFERENCE_IDEAL_MAX_SECONDS) return 'long';
  return 'good';
}

export function referenceFitMessage(fit: ReferenceFit): string {
  switch (fit) {
    case 'too-short': return 'Too short to become a voice (needs at least 2 s).';
    case 'too-long': return 'Too long to become a voice (30 s maximum). Use a shorter test line.';
    case 'long': return 'Works, but references over 20 s slow down every later generation.';
    case 'good': return 'Good reference length.';
    default: return '';
  }
}

export type DesignRound = {
  key: string;
  brief: string;
  text: string;
  language: string;
  createdAt: string;
  takes: Generation[];
};

/** Group a draft's VoiceDesign generations into rounds, newest first. */
export function groupDesignRounds(generations: Generation[]): DesignRound[] {
  const rounds = new Map<string, DesignRound>();
  const ordered = generations
    .filter((generation) => generation.engine === DESIGN_ENGINE)
    .slice()
    .sort((left, right) => left.created_at.localeCompare(right.created_at));
  for (const generation of ordered) {
    const minute = generation.created_at.slice(0, 16);
    const key = generation.batch_id || `${generation.instruct || ''}\u0000${generation.text}\u0000${minute}`;
    const round = rounds.get(key) || {
      key,
      brief: generation.instruct || '',
      text: generation.text,
      language: generation.language,
      createdAt: generation.created_at,
      takes: [],
    };
    round.takes.push(generation);
    rounds.set(key, round);
  }
  for (const round of rounds.values()) {
    round.takes.sort((left, right) => (left.batch_index ?? 0) - (right.batch_index ?? 0)
      || left.created_at.localeCompare(right.created_at));
  }
  return [...rounds.values()].sort((left, right) => right.createdAt.localeCompare(left.createdAt));
}

export function takeLabel(index: number): string {
  return String.fromCharCode(65 + (index % 26));
}

export function isDesignDraft(profile: Profile): boolean {
  return profile.voice_type === 'designed';
}

export function isDesignedVoice(profile: Profile): boolean {
  return (profile.voice_type || 'cloned') === 'cloned' && profile.origin?.kind === 'voice_design';
}

function compact(text: string, max: number): string {
  const clean = text.replace(/\s+/g, ' ').trim();
  return clean.length <= max ? clean : `${clean.slice(0, max - 1).trimEnd()}…`;
}

export function uniqueName(base: string, existing: Iterable<string>): string {
  const taken = new Set([...existing].map((name) => name.toLowerCase()));
  const root = base.trim() || 'Designed voice';
  if (!taken.has(root.toLowerCase())) return root;
  for (let index = 2; index < 1000; index += 1) {
    const candidate = `${root} ${index}`;
    if (!taken.has(candidate.toLowerCase())) return candidate;
  }
  return `${root} ${Date.now()}`;
}

/** Name for the internal draft that holds a brief and its takes. */
export function draftName(brief: string, existing: Iterable<string>, now = new Date()): string {
  const stamp = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')} ${String(now.getHours()).padStart(2, '0')}:${String(now.getMinutes()).padStart(2, '0')}`;
  return uniqueName(`Design · ${compact(brief, 40)} · ${stamp}`, existing).slice(0, 100);
}

const NAME_TRAITS = ['curious', 'friendly', 'authoritative', 'playful', 'warm', 'bright', 'deep', 'husky', 'calm', 'lively', 'precise', 'intimate', 'confident', 'gentle', 'raspy'];

/** A friendly default name for a saved voice, derived from the brief. */
export function suggestVoiceName(brief: string, existing: Iterable<string>): string {
  // Prefer recognizable traits ("Curious German Male Voice") over the first
  // clause, which is often an accent or age phrase.
  const trait = NAME_TRAITS.find((word) => briefHasPhrase(brief, word));
  const gender = briefHasPhrase(brief, 'female') || briefHasPhrase(brief, 'woman') ? 'Female'
    : briefHasPhrase(brief, 'male') || briefHasPhrase(brief, 'man') ? 'Male' : null;
  const native = brief.match(/native\s+(\p{L}+)/iu)?.[1];
  if (trait && gender) {
    const words = [trait, native, gender, 'Voice'].filter(Boolean) as string[];
    return uniqueName(words.map((word) => word.charAt(0).toUpperCase() + word.slice(1)).join(' '), existing);
  }
  const firstClause = brief.split(/[,.;\n]/)[0] || brief;
  const words = firstClause.trim().split(/\s+/).filter(Boolean).slice(0, 4);
  const base = words.map((word) => word.charAt(0).toUpperCase() + word.slice(1)).join(' ');
  return uniqueName(compact(base || 'Designed voice', 40), existing);
}

export function voiceDesignModel(models: ModelStatus[] | null): ModelStatus | null {
  return models?.find((model) => model.model_name === VOICE_DESIGN_MODEL) || null;
}

/** Local-LLM brief refinement: concise, attribute-complete, English. */
export function buildBriefRefinementRequest(brief: string, language: string) {
  return {
    system: [
      'You write voice descriptions for a text-to-speech voice-design model.',
      'Rewrite the user\'s idea as ONE English description of 25 to 60 words.',
      'Cover: gender, approximate age, pitch and timbre, pace and energy, attitude or emotion,',
      `and accent: the voice is a native ${languageName(language)} speaker unless the user says otherwise.`,
      'Keep every concrete detail the user gave. Do not invent a name or a backstory.',
      'Output only the description, no quotes, no preamble.',
    ].join(' '),
    prompt: brief.trim(),
    max_tokens: 160,
    temperature: 0.4,
    model_size: '1.7B',
  };
}

export function sanitizeRefinedBrief(text: string): string {
  const stripQuotes = (value: string) => value.trim().replace(/^["'“”„]+|["'“”„]+$/g, '').trim();
  let clean = text.replace(/<think>[\s\S]*?<\/think>/gi, '').replace(/\s+/g, ' ');
  clean = stripQuotes(clean);
  clean = clean.replace(/^(voice description|description)\s*:\s*/i, '');
  return stripQuotes(clean).slice(0, MAX_BRIEF_CHARS);
}

/** Word-level edit distance / reference length (same normalization as the Python harness). */
export function normalizeWords(text: string): string[] {
  return text.normalize('NFKC').toLowerCase().replace(/[^\p{L}\p{N}\s]/gu, ' ').split(/\s+/).filter(Boolean);
}

export function wordErrorRate(reference: string, hypothesis: string): number {
  const ref = normalizeWords(reference);
  const hyp = normalizeWords(hypothesis);
  if (!ref.length) return hyp.length ? 1 : 0;
  let previous = Array.from({ length: hyp.length + 1 }, (_, index) => index);
  ref.forEach((word, i) => {
    const current = [i + 1];
    hyp.forEach((candidate, j) => {
      current[j + 1] = Math.min(previous[j + 1] + 1, current[j] + 1, previous[j] + (word === candidate ? 0 : 1));
    });
    previous = current;
  });
  return previous[hyp.length] / ref.length;
}

export type TranscriptVerdict = 'match' | 'minor' | 'mismatch';

/**
 * A kept take's text becomes the clone's exact reference transcript, so a take
 * that skips words must not silently become a voice. ASR noise (names,
 * numbers, compounds) stays well below the mismatch threshold.
 */
export function transcriptVerdict(wer: number): TranscriptVerdict {
  if (wer <= 0.15) return 'match';
  if (wer <= 0.3) return 'minor';
  return 'mismatch';
}
