/**
 * "Surprise me": random persona sparks for voice discovery.
 *
 * A spark is a short English persona (who speaks, how they sound, what kind of
 * character) composed from local pools, so it works without any assistant.
 * With an assistant the spark is expanded into a coherent VoiceDesign
 * description (and optionally a matching script). Absurd sparks break roles on
 * purpose ("a medieval herald announcing supermarket offers"): the role is
 * what makes delivery distinctive, while timbre stays physically plausible.
 *
 * Conventions from the VoiceDesign guide: English, concrete acoustics, age as
 * audible traits, dialect named here but carried by the script. No real
 * people, brands or franchises.
 */

export type SurpriseLevel = 'grounded' | 'playful' | 'absurd';

type Rng = () => number;

/** Small deterministic PRNG so tests and "same spark again" are reproducible. */
export function seededRandom(seed: number): Rng {
  // Scramble the seed: neighbouring seeds must not yield correlated first draws.
  let state = (Math.imul((seed >>> 0) ^ 0x9e3779b9, 0x85ebca6b) >>> 0) || 1;
  return () => {
    state = (state + 0x6d2b79f5) >>> 0;
    let t = state;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const pick = <T,>(rng: Rng, items: readonly T[]): T => items[Math.floor(rng() * items.length) % items.length];

const ROLES = [
  'retired ferry captain', 'night-shift radio host', 'museum curator', 'mountain guide', 'beekeeper',
  'crime novelist', 'tram driver', 'former opera singer', 'kindergarten teacher', 'sports commentator',
  'lighthouse keeper', 'startup founder', 'antique bookseller', 'meteorologist', 'jazz club owner',
  'forest ranger', 'hotel concierge', 'documentary narrator', 'street-food cook', 'astronomer',
] as const;

const AGES = [
  { label: (p: string) => `in ${p} twenties`, traits: 'a youthful, bright timbre' },
  { label: (p: string) => `in ${p} thirties`, traits: 'a settled, clear timbre' },
  { label: (p: string) => `in ${p} forties`, traits: 'a mature, grounded voice' },
  { label: (p: string) => `in ${p} late fifties`, traits: 'a slightly weathered voice' },
  { label: () => 'about 70 years old', traits: 'an aged voice: thinner, slightly rough timbre and a slower tempo' },
  { label: () => 'about 85 years old', traits: 'a frail, thin, quavering voice and slow, hesitant speech' },
] as const;

const GENDERS = ['man', 'woman'] as const;

const TEMPERAMENTS = [
  'deadpan and dry', 'serene and patient', 'mischievous', 'melancholic', 'overenthusiastic', 'gruff but kind',
  'nervous and quick', 'regal and composed', 'warm and chatty', 'sardonic', 'dreamy', 'fiercely precise',
] as const;

const TEXTURES = [
  'raspy', 'velvety', 'slightly nasal', 'breathy', 'booming chest voice', 'thin and reedy', 'smoky',
  'crisp and bright', 'gravelly', 'soft and husky', 'resonant baritone-like', 'clear and ringing',
] as const;

const ACCENTS_DE = [
  'native German speaker with standard pronunciation', 'native German speaker with a noticeable Bavarian accent',
  'native German speaker with a light Swabian colouring', 'native German speaker with a Berlin twang',
  'native German speaker with a North German Hamburg accent', 'native German speaker with a soft Viennese lilt',
  'native German speaker with a Saxon accent',
] as const;

const QUIRKS = [
  'who treats every sentence like a cliffhanger', 'who speaks as if sharing a precious secret',
  'who cannot hide a constant quiet amusement', 'who sounds permanently slightly out of breath from excitement',
  'who pauses dramatically before every important word', 'who narrates everything like a nature documentary',
] as const;

const ABSURD = [
  'a fairy-tale princess narrating tax regulations with sparkling sincerity',
  'a medieval herald announcing supermarket offers',
  'a noir detective describing a sandwich',
  'a dramatic opera villain reading the weather forecast',
  'an overly polite castle ghost giving a guided tour',
  'a space-station computer on its very first day of having feelings',
  'a pirate captain teaching a calm yoga class',
  'a sports commentator live-reporting a snail race',
  'a gloomy poet reviewing breakfast cereals',
  'a royal butler explaining how to use a smartphone',
  'a sleepy dragon who reads bedtime stories',
  'a game-show host announcing the results of a library audit',
] as const;

export type Spark = { spark: string; level: SurpriseLevel; seed: number };

/** One random persona sentence for the given language and level. */
export function surpriseSpark(level: SurpriseLevel, language: string, seed = Math.floor(Math.random() * 2 ** 31)): Spark {
  const rng = seededRandom(seed);
  const gender = pick(rng, GENDERS);
  const pronoun = gender === 'man' ? 'his' : 'her';
  const age = pick(rng, AGES);
  const ageLabel = age.label(pronoun);
  const accent = language === 'de' ? pick(rng, ACCENTS_DE) : `native ${LANGUAGE_NAMES[language] || 'English'} speaker`;
  const texture = pick(rng, TEXTURES);
  const temperament = pick(rng, TEMPERAMENTS);
  let spark: string;
  if (level === 'absurd') {
    spark = `${capitalize(pick(rng, ABSURD))}: a ${gender} ${ageLabel} with ${age.traits}; ${texture}; ${accent}.`;
  } else {
    const role = pick(rng, ROLES);
    const quirk = level === 'playful' ? ` ${pick(rng, QUIRKS)}` : '';
    spark = `A ${temperament} ${role}, a ${gender} ${ageLabel} with ${age.traits}; ${texture}; ${accent}${quirk}.`;
  }
  return { spark, level, seed };
}

const LANGUAGE_NAMES: Record<string, string> = {
  de: 'German', en: 'English', fr: 'French', es: 'Spanish', it: 'Italian',
  pt: 'Portuguese', zh: 'Chinese', ja: 'Japanese', ko: 'Korean', ru: 'Russian',
};

function capitalize(text: string): string {
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** Offline expansion: the spark already follows the guide's order; add delivery cues. */
export function sparkToInstruct(spark: Spark): string {
  const delivery = spark.level === 'absurd'
    ? 'Commit fully to the role with expressive, theatrical delivery, but keep the voice natural and intelligible.'
    : spark.level === 'playful'
      ? 'Lively, characterful delivery with natural pauses.'
      : 'Natural, unhurried delivery.';
  return `${spark.spark} ${delivery}`;
}

/** Idea text sent to the assistant so it expands, not replaces, the spark. */
export function sparkIdea(spark: Spark): string {
  return [
    `Surprise persona (keep its core, make it coherent and audible): ${spark.spark}`,
    spark.level === 'absurd'
      ? 'This is deliberately absurd: let the role drive attitude and delivery, keep the timbre physically plausible.'
      : '',
  ].filter(Boolean).join(' ');
}
