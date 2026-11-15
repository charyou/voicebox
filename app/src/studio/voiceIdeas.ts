/**
 * Voice discovery: paired VoiceDesign description (instruct) + audition script.
 *
 * Hypothesis E (LEARNINGS L-2026-11-11): the description says who speaks, the
 * script gives that person something characterful to say. Generating both
 * together lets an audition demonstrate the character (a dry joke for a dry
 * voice, Bavarian words for a Bavarian voice) instead of reading a neutral line.
 *
 * Product rules encoded here (contract-tested):
 * - Audition scripts aim for ~20–25 s of speech and never exceed 30 s. Pace
 *   differs by voice (VoiceDesign German: median 14.7, slow voices ~10 chars/s),
 *   so the budget is derived from an estimated or measured pace, not a fixed
 *   character cap. Scripts are cut only at sentence ends.
 * - Instruct and script stay independently editable and regenerable.
 * - Studio owns these prompts (ADR-0004); model knowledge comes from the
 *   server's engine guide (ADR-0005) so it can change per model version.
 * - Without any assistant, a curated library keeps the workflow usable.
 */

export type VariationLevel = 'close' | 'distinct' | 'wild';
export type Expressiveness = 'subtle' | 'balanced' | 'bold';
export type IdeaTarget = 'both' | 'instruct' | 'script';

export type StyleDirection = { id: string; label: string; prompt: string };

export const STYLE_DIRECTIONS: StyleDirection[] = [
  { id: 'conversation', label: 'Natural conversation', prompt: 'natural, relaxed everyday conversation, as if talking to a friend' },
  { id: 'documentary', label: 'Documentary', prompt: 'documentary narration with calm authority and vivid facts' },
  { id: 'curious', label: 'Curious storyteller', prompt: 'curious storytelling about a discovery, wonder that builds' },
  { id: 'dry_humor', label: 'Dry humor', prompt: 'dry humor, understatement and deadpan timing' },
  { id: 'emotional', label: 'Emotional arc', prompt: 'a clear emotional arc, moving from one feeling to a contrasting one' },
  { id: 'dramatic', label: 'Dramatic narration', prompt: 'dramatic narration with tension, pauses and release' },
  { id: 'dialect', label: 'Accent & dialect', prompt: 'distinctive pronunciation, regional colouring or dialect' },
  { id: 'character', label: 'Quirky character', prompt: 'an unusual, quirky character voice with a strong personality' },
];

export type VoiceIdea = {
  title: string;
  /** One line for the user: what this interpretation is about. */
  concept: string;
  /** VoiceDesign description (who speaks, how). */
  instruct: string;
  /** Audition script in the target language. */
  script: string;
  style?: string;
};

export type VoiceIdeaRequest = {
  idea: string;
  language: string;
  count: number;
  variation: VariationLevel;
  expressiveness: Expressiveness;
  styles: string[];
  target: IdeaTarget;
  /** Current values: kept when only the other field is regenerated, or used as the anchor for close variants. */
  currentInstruct?: string;
  currentScript?: string;
  /** Free-text feedback for iterative refinement ("older, more gravel"). */
  feedback?: string;
  targetSeconds?: number;
  /** Measured chars/second from earlier takes of this design, if any. */
  calibratedCps?: number | null;
  /** Recently shown scripts, so regeneration produces something new. */
  avoid?: string[];
};

// ── duration budget ─────────────────────────────────────────────────────

export const AUDITION_TARGET_SECONDS = 22;
export const AUDITION_MAX_SECONDS = 30;
/** Characters per second by pace class (VoiceDesign/Base German history: p10≈10.3, median≈14.7). */
const PACE_CPS: Record<'slow' | 'normal' | 'fast', number> = { slow: 10.5, normal: 13.5, fast: 15.5 };
const LANGUAGE_PACE_FACTOR: Record<string, number> = { de: 1, en: 1, fr: 1.05, es: 1.08, it: 1.05, pt: 1.05, ru: 0.95, zh: 0.3, ja: 0.45, ko: 0.4 };

// JS \b is ASCII-only even with /u, so "älter" needs an explicit letter lookbehind.
const SLOW_WORDS = /(?<!\p{L})(slow|unhurried|deliberate|measured|elderly|old|aged|sixties|seventies|eighties|frail|tired|sad|sorrow|melanchol|calm|gentle|drawl|langsam|bedächtig|ruhig|alt|älter|greis|senior|müde|traurig|whisper|flüster)/iu;
const FAST_WORDS = /(?<!\p{L})(fast|quick|rapid|hurried|energetic|excited|lively|nervous|frantic|breathless|schnell|hastig|aufgeregt|lebhaft|energisch)/iu;

export function paceClass(instruct: string): 'slow' | 'normal' | 'fast' {
  const slow = SLOW_WORDS.test(instruct);
  const fast = FAST_WORDS.test(instruct);
  if (slow && !fast) return 'slow';
  if (fast && !slow) return 'fast';
  return 'normal';
}

export function estimatedCps(language: string, instruct: string, calibratedCps?: number | null): number {
  if (calibratedCps && Number.isFinite(calibratedCps) && calibratedCps > 2) return calibratedCps;
  return PACE_CPS[paceClass(instruct)] * (LANGUAGE_PACE_FACTOR[language] ?? 1);
}

export function estimateSeconds(text: string, language: string, instruct = '', calibratedCps?: number | null): number {
  return text.trim().length / estimatedCps(language, instruct, calibratedCps);
}

export type ScriptBudget = { targetChars: number; maxChars: number; targetWords: number; cps: number };

/**
 * Character budget for an audition script. ``maxChars`` keeps even a slower
 * than expected take under 30 s: it uses the slow pace for unknown voices.
 */
export function scriptBudget(language: string, instruct: string, targetSeconds = AUDITION_TARGET_SECONDS, calibratedCps?: number | null): ScriptBudget {
  const cps = estimatedCps(language, instruct, calibratedCps);
  const safeCps = calibratedCps ? cps * 0.92 : Math.min(cps, PACE_CPS.slow * (LANGUAGE_PACE_FACTOR[language] ?? 1) * 1.1);
  const target = Math.min(targetSeconds, AUDITION_MAX_SECONDS);
  const targetChars = Math.round(cps * target);
  const maxChars = Math.max(80, Math.round(Math.max(safeCps * AUDITION_MAX_SECONDS, targetChars)));
  const charsPerWord = language === 'de' ? 6.6 : 5.8;
  return { targetChars, maxChars: Math.min(maxChars, Math.round(cps * AUDITION_MAX_SECONDS)), targetWords: Math.round(targetChars / charsPerWord), cps };
}

/** Measured pace of completed takes (chars per second), for calibration. */
export function measuredCps(takes: Array<{ text: string; duration?: number | null; status?: string }>): number | null {
  const rates = takes
    .filter((take) => take.status === 'completed' && take.duration && take.duration > 1)
    .map((take) => take.text.trim().length / (take.duration as number))
    .sort((a, b) => a - b);
  if (!rates.length) return null;
  return rates[Math.floor(rates.length / 2)];
}

const SENTENCE_END = /[.!?…]["'“”»«)]?(?=\s|$)/gu;

/** Trim to the last complete sentence within ``maxChars`` (never mid-sentence). */
export function fitScript(script: string, maxChars: number): { text: string; trimmed: boolean; fits: boolean } {
  const clean = script.replace(/\s+/g, ' ').trim();
  if (clean.length <= maxChars) return { text: clean, trimmed: false, fits: true };
  let cut = -1;
  for (const match of clean.matchAll(SENTENCE_END)) {
    const end = (match.index ?? 0) + match[0].length;
    if (end <= maxChars) cut = end; else break;
  }
  if (cut < 0) return { text: clean, trimmed: false, fits: false };
  return { text: clean.slice(0, cut).trim(), trimmed: true, fits: true };
}

// ── prompt ──────────────────────────────────────────────────────────────

export const LANGUAGE_NAMES: Record<string, string> = {
  de: 'German', en: 'English', fr: 'French', es: 'Spanish', it: 'Italian',
  pt: 'Portuguese', zh: 'Chinese', ja: 'Japanese', ko: 'Korean', ru: 'Russian',
};

const VARIATION_TEXT: Record<VariationLevel, string> = {
  close: 'Stay close to the anchor: keep its core identity (gender, age range, accent, character) and vary only secondary traits such as texture, pace, energy or attitude. Each candidate should still be distinguishable by ear.',
  distinct: 'Make the candidates clearly different interpretations of the idea: vary age, pitch, timbre, temperament, pace and speaking context, while all of them still fit the idea.',
  wild: 'Be bold and surprising: stretch the idea in unexpected but usable directions (unusual temperaments, strong textures, characterful pronunciation). Never ignore an explicit requirement of the idea.',
};

const EXPRESSIVENESS_TEXT: Record<Expressiveness, string> = {
  subtle: 'Keep delivery restrained and natural; small emotional colour only.',
  balanced: 'Give the delivery a clear but natural emotional colour.',
  bold: 'Give the delivery wide emotional range: contrasts, energy changes, a noticeable arc within the script.',
};

export type AssistPrompt = { system: string; prompt: string };

export function buildVoiceIdeasPrompt(request: VoiceIdeaRequest, guide: string): AssistPrompt {
  const language = LANGUAGE_NAMES[request.language] || request.language;
  const anchorInstruct = request.currentInstruct?.trim() || '';
  const budget = scriptBudget(request.language, anchorInstruct || request.idea, request.targetSeconds, request.calibratedCps);
  const paceBudgets = (['slow', 'normal', 'fast'] as const).map((pace) => [pace, scriptBudget(request.language, pace === 'normal' ? '' : pace, request.targetSeconds)] as const);
  const seconds = Math.round(Math.min(request.targetSeconds ?? AUDITION_TARGET_SECONDS, AUDITION_MAX_SECONDS));
  const lengthRule = request.calibratedCps
    ? `- Script length: about ${budget.targetWords} words / ${budget.targetChars} characters (~${seconds} seconds at this voice's measured pace). Never more than ${budget.maxChars} characters. End with a complete sentence.`
    : `- Script length depends on the pace of the voice you describe, so each script lasts ~${seconds} seconds: slow, elderly or calm voices about ${paceBudgets[0][1].targetChars} characters; normal pace about ${paceBudgets[1][1].targetChars}; fast or energetic voices about ${paceBudgets[2][1].targetChars}. Never more than ${paceBudgets[2][1].maxChars} characters. End with a complete sentence.`;
  const styles = STYLE_DIRECTIONS.filter((style) => request.styles.includes(style.id));
  const count = Math.max(1, Math.min(4, request.count));
  const system = [
    'You are a casting director and dialogue writer for a text-to-speech voice-design model.',
    'You design voices and write short audition scripts that show each voice at its best.',
    '',
    'MODEL KNOWLEDGE (follow it; it reflects tested behaviour of the model):',
    guide.trim() || 'Write voice descriptions in English. Describe gender, age, pitch, timbre, pace, energy, emotion, accent and personality concretely.',
    '',
    'OUTPUT: only JSON, no markdown, of the form',
    '{"ideas":[{"title":"2-4 words","concept":"one short sentence in the user\'s language","instruct":"...","script":"...","style":"style id or empty"}]}',
    `Return exactly ${count} ideas.`,
    '',
    'RULES:',
    `- "instruct" is the voice description in English. Start with who speaks (gender, age, native ${language} speaker or the requested accent), then acoustic qualities, then delivery and personality. Concrete acoustic words beat abstract adjectives. Keep every explicit requirement of the user.`,
    `- "script" is spoken by that voice, in ${language}, written for speaking: natural sentence rhythm, contractions and interjections where they fit, no stage directions, no brackets, no emojis, no speaker labels.`,
    lengthRule,
    '- Make instruct and script fit each other: the script must give this particular voice something characterful to do (an attitude, a turn, a small story), so a listener can judge timbre, range and personality.',
    '- Avoid clichés, brand names, real people, and generic welcome lines. Each script must be new and specific.',
    `- ${VARIATION_TEXT[request.variation]}`,
    `- ${EXPRESSIVENESS_TEXT[request.expressiveness]}`,
  ].join('\n');

  const parts = [
    request.idea.trim() ? `Voice idea from the user: ${request.idea.trim()}` : 'The user has no specific idea yet: propose varied, interesting voices.',
    styles.length ? `Explore these directions (spread them across the ideas): ${styles.map((style) => style.prompt).join('; ')}.` : '',
    anchorInstruct ? `Anchor description (current): ${anchorInstruct}` : '',
    request.currentScript?.trim() ? `Current script: ${request.currentScript.trim()}` : '',
    request.feedback?.trim() ? `Listener feedback to apply: ${request.feedback.trim()}` : '',
    request.target === 'script' && anchorInstruct ? 'Keep "instruct" exactly as the anchor description in every idea; write only new scripts that suit it.' : '',
    request.target === 'instruct' && request.currentScript?.trim() ? 'Keep "script" exactly as the current script in every idea; write only new voice descriptions that would perform it well.' : '',
    request.avoid?.length ? `Do not reuse these earlier scripts or their topics: ${request.avoid.slice(0, 6).map((text) => `"${text.slice(0, 80)}"`).join(', ')}.` : '',
    `Variation seed: ${Math.random().toString(36).slice(2, 8)}`,
  ];
  return { system, prompt: parts.filter(Boolean).join('\n') };
}

export function extractJson(text: string): unknown {
  const clean = text.replace(/<think>[\s\S]*?<\/think>/gi, '').replace(/```(?:json)?/gi, '').trim();
  try { return JSON.parse(clean); } catch { /* fall through */ }
  const start = clean.search(/[[{]/);
  if (start < 0) return null;
  for (let end = clean.length; end > start; end -= 1) {
    const char = clean[end - 1];
    if (char !== '}' && char !== ']') continue;
    try { return JSON.parse(clean.slice(start, end)); } catch { /* keep shrinking */ }
  }
  return null;
}

/** Parse and validate model output; drops incomplete ideas. */
export function parseVoiceIdeas(text: string): VoiceIdea[] {
  const value = extractJson(text) as { ideas?: unknown } | unknown[] | null;
  const list = Array.isArray(value) ? value : Array.isArray((value as { ideas?: unknown })?.ideas) ? (value as { ideas: unknown[] }).ideas : [];
  const ideas: VoiceIdea[] = [];
  for (const item of list) {
    if (!item || typeof item !== 'object') continue;
    const record = item as Record<string, unknown>;
    const instruct = typeof record.instruct === 'string' ? record.instruct.replace(/\s+/g, ' ').trim() : '';
    const script = typeof record.script === 'string' ? record.script.replace(/\s+/g, ' ').trim() : '';
    if (!instruct || !script) continue;
    ideas.push({
      title: typeof record.title === 'string' && record.title.trim() ? record.title.trim().slice(0, 60) : 'Voice idea',
      concept: typeof record.concept === 'string' ? record.concept.trim().slice(0, 240) : '',
      instruct: instruct.slice(0, 2000),
      script,
      style: typeof record.style === 'string' ? record.style : undefined,
    });
  }
  return ideas;
}

/** Enforce the request's fixed fields and the duration budget on parsed ideas. */
export function finalizeIdeas(ideas: VoiceIdea[], request: VoiceIdeaRequest): Array<VoiceIdea & { estSeconds: number; trimmed: boolean; fits: boolean }> {
  return ideas.slice(0, Math.max(1, request.count)).map((idea) => {
    const instruct = request.target === 'script' && request.currentInstruct?.trim() ? request.currentInstruct.trim() : idea.instruct;
    const rawScript = request.target === 'instruct' && request.currentScript?.trim() ? request.currentScript.trim() : idea.script;
    const budget = scriptBudget(request.language, instruct, request.targetSeconds, request.calibratedCps);
    const fitted = request.target === 'instruct' ? { text: rawScript, trimmed: false, fits: true } : fitScript(rawScript, budget.maxChars);
    return {
      ...idea,
      instruct,
      script: fitted.text,
      trimmed: fitted.trimmed,
      fits: fitted.fits,
      estSeconds: estimateSeconds(fitted.text, request.language, instruct, request.calibratedCps),
    };
  });
}

// ── offline library ─────────────────────────────────────────────────────

type LibraryEntry = { style: string; title: string; concept: string; instruct: string; scripts: Record<string, string> };

/**
 * Hand-written audition pairs: the no-assistant path, and a quality reference
 * for the prompt. Instructs in English (Qwen3-TTS convention), scripts per
 * language; each script is ~20–25 s at its voice's pace.
 */
export const VOICE_IDEA_LIBRARY: LibraryEntry[] = [
  {
    style: 'conversation', title: 'Bus stop story', concept: 'Warm, amused everyday storyteller.',
    instruct: 'A warm, relaxed woman in her thirties, native German speaker, natural conversational tone with a light smile in her voice, medium pace, friendly and unpretentious.',
    scripts: {
      de: 'Weißt du, was mir heute passiert ist? Ich stehe an der Bushaltestelle, und neben mir fängt ein älterer Herr an, Vogelstimmen nachzumachen. Ganz ernst, ganz konzentriert. Und nach zwei Minuten antwortet tatsächlich eine Amsel. Wir haben uns angeschaut und laut gelacht.',
      en: 'You know what happened to me today? I am standing at the bus stop, and the old man next to me starts imitating bird calls. Completely serious, completely focused. And after two minutes, a blackbird actually answers him. We looked at each other and burst out laughing.',
    },
  },
  {
    style: 'documentary', title: 'Under the ice', concept: 'Calm documentary authority.',
    instruct: 'A calm, authoritative male narrator in his fifties, native German speaker, deep and resonant voice, measured pace with deliberate pauses, documentary style, quietly fascinated.',
    scripts: {
      de: 'Tief unter dem Eis der Antarktis liegt ein See, den seit Millionen Jahren kein Sonnenstrahl erreicht hat. Und doch ist er nicht leer. Forscher fanden dort Mikroben, die ganz ohne Licht überleben. Sie zeigen uns, wie zäh das Leben ist.',
      en: 'Deep beneath the Antarctic ice lies a lake that no ray of sunlight has reached for millions of years. And yet it is not empty. Researchers found microbes there that survive without any light at all. They show us how stubborn life really is.',
    },
  },
  {
    style: 'curious', title: 'The fossil stone', concept: 'Starts dry and ironic, becomes excited.',
    instruct: 'A curious science storyteller, man in his forties, native German speaker, bright mid-range voice, begins dry and slightly ironic, then becomes audibly more excited and faster as the discovery unfolds.',
    scripts: {
      de: 'Ein Stein. Ein ganz gewöhnlicher, grauer Stein, dachte ich zumindest. Bis ich ihn umgedreht habe. Auf der Unterseite: winzige, perfekt geformte Spiralen. Fossilien, über hundert Millionen Jahre alt! Und ich hätte ihn beinahe in den Gartenteich geworfen.',
      en: 'A stone. A perfectly ordinary grey stone, or so I thought. Until I turned it over. On the underside: tiny, perfectly formed spirals. Fossils, more than a hundred million years old! And I almost threw it into the garden pond.',
    },
  },
  {
    style: 'dry_humor', title: 'The confident navigator', concept: 'Deadpan understatement.',
    instruct: 'A dry, deadpan man in his sixties, native German speaker, low and slightly gravelly voice, slow unhurried pace, understated irony, never laughs at his own jokes.',
    scripts: {
      de: 'Mein Navi sagte, ich solle rechts abbiegen. Rechts war ein See. Ich habe dem Navi vertraut, so wie man eben Dingen vertraut, die sehr selbstsicher klingen. Das Auto steht jetzt am Ufer. Ganz knapp. Und das Navi sagt: Sie haben Ihr Ziel erreicht.',
      en: 'My navigation system told me to turn right. On the right was a lake. I trusted it, the way you trust anything that sounds very sure of itself. The car is now parked at the water’s edge. Just barely. And the voice says: you have reached your destination.',
    },
  },
  {
    style: 'emotional', title: 'The letter', concept: 'From hesitant fear to relief.',
    instruct: 'A gentle young woman in her twenties, native German speaker, soft voice that starts hesitant and anxious, then turns into warm, breathless, hopeful relief.',
    scripts: {
      de: 'Ich habe den Brief drei Tage lang nicht geöffnet. Ich hatte einfach Angst vor dem, was drinsteht. Heute Morgen habe ich tief durchgeatmet und ihn aufgemacht. Und da stand: Wir freuen uns, Ihnen mitteilen zu können. Ich habe es geschafft. Wirklich geschafft.',
      en: 'I did not open the letter for three days. I was simply afraid of what it would say. This morning I took a deep breath and opened it. And there it was: we are pleased to inform you. I made it. I really made it.',
    },
  },
  {
    style: 'dramatic', title: 'The longest night', concept: 'Dark, theatrical suspense.',
    instruct: 'An intense, dramatic narrator, man in his forties, native German speaker, dark resonant voice, slow build-up of tension with theatrical pauses, almost whispering at the climax.',
    scripts: {
      de: 'Es war die längste Nacht des Winters. Der Sturm riss an den Fensterläden, und im Turm brannte nur noch eine Kerze. Dann, kurz nach Mitternacht, klopfte es. Dreimal. Langsam. Niemand im Dorf wagte es, die Tür zu öffnen. Niemand außer dem alten Uhrmacher.',
      en: 'It was the longest night of winter. The storm tore at the shutters, and in the tower only a single candle was still burning. Then, just after midnight, there was a knock. Three times. Slowly. No one in the village dared to open the door. No one except the old clockmaker.',
    },
  },
  {
    style: 'dialect', title: 'Bavarian afternoon', concept: 'Hearty Upper Bavarian warmth; the script carries the dialect.',
    instruct: 'A friendly, hearty man in his sixties from Upper Bavaria, speaking German with a strong Bavarian accent, rolled r, broad open vowels, relaxed rhythm, warm and humorous.',
    scripts: {
      de: 'Servus miteinand! Also, i sag’s euch, wia’s is: A gscheide Brotzeit, a frische Brezn und a kühles Bier, mehr braucht’s ned zum Glücklichsein. Und wenn dann no d’Sonn über de Berg scheint, dann bleib i einfach sitzn. Pressiern tuat’s eh nia.',
      en: 'Well now, let me tell you how it is: a proper snack, a fresh pretzel and a cold beer, that is all a man needs to be happy. And when the sun shines over the mountains, I just stay sitting right here. There is never any hurry anyway.',
    },
  },
  {
    style: 'character', title: 'The inventor', concept: 'Eccentric, nervous energy.',
    instruct: 'An eccentric, theatrical old inventor in his seventies, native German speaker, thin high voice with a slight crackle, fast nervous bursts followed by sudden dramatic pauses.',
    scripts: {
      de: 'Nicht anfassen! Nein, nein, nein, das ist kein Toaster. Das ist ein Zeitverschiebungsapparat. Na gut, er toastet auch. Aber rückwärts! Ich lege eine Scheibe Toast hinein, drücke diesen Knopf, und heraus kommt ein ganzes Brot. Revolutionär, nicht wahr?',
      en: 'Do not touch that! No, no, no, that is not a toaster. That is a time displacement device. Well, fine, it also toasts. But backwards! I put in one slice of toast, press this button, and out comes a whole loaf of bread. Revolutionary, isn’t it?',
    },
  },
];

/** Deterministic offline ideas: preferred styles first, then a rotation. */
export function libraryIdeas(request: VoiceIdeaRequest, rotation = 0): VoiceIdea[] {
  const preferred = VOICE_IDEA_LIBRARY.filter((entry) => request.styles.includes(entry.style));
  const rest = VOICE_IDEA_LIBRARY.filter((entry) => !request.styles.includes(entry.style));
  const ordered = [...preferred, ...rest];
  const start = ordered.length ? rotation % ordered.length : 0;
  const rotated = [...ordered.slice(start), ...ordered.slice(0, start)];
  const native = LANGUAGE_NAMES[request.language] || 'German';
  return rotated.slice(0, Math.max(1, request.count)).map((entry) => ({
    title: entry.title,
    concept: entry.concept,
    instruct: request.currentInstruct?.trim() && request.target === 'script'
      ? request.currentInstruct.trim()
      : entry.instruct.replace(/native German speaker/g, `native ${native} speaker`),
    script: entry.scripts[request.language] || entry.scripts.en,
    style: entry.style,
  }));
}
