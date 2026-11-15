/**
 * Voice Lab (Designer Beta): pure domain logic, contract-tested.
 *
 * The Lab treats voice creation as an evolving family of takes. Every take is
 * a server generation; the Lab session (Studio Lab store, ADR-0007) records how
 * it came about: the *method*, the wish that triggered it, its parent takes and
 * — for vector methods — the voice recipe the server resolved and stored.
 *
 * Methods carry an honest maturity label derived from the research record
 * (LEARNINGS L-2026-11-09…23, harvest §11–13). Listening evidence collected in
 * Research (Listening Lab) is shown next to it; a method only graduates when
 * that evidence supports it (ADR-0007).
 */

import { deliveryPresets } from './delivery.ts';
import { AUDITION_MAX_SECONDS, AUDITION_TARGET_SECONDS, extractJson, LANGUAGE_NAMES, scriptBudget } from './voiceIdeas.ts';
import type { AssistPrompt, VariationLevel } from './voiceIdeas.ts';

export type Maturity = 'stable' | 'beta' | 'experimental';
export type LabEngine = 'qwen_voice_design' | 'qwen_custom_voice' | 'qwen_hybrid';
export type LabMethodId =
  | 'describe' | 'variations' | 'redescribe' | 'anchored' | 'nudge' | 'direct'
  | 'blend' | 'discover' | 'siblings' | 'hybrid-design' | 'hybrid-direct';

export type LabMethod = {
  id: LabMethodId;
  label: string;
  verb: string;
  description: string;
  maturity: Maturity;
  engine: LabEngine;
  /** The result is meant to stay the same person as its parent. */
  keepsIdentity: boolean;
  /** Needs a selected parent take. */
  needsParent: boolean;
  /** Needs server voice recipes (speaker space). */
  needsRecipes: boolean;
  research: string;
};

export const LAB_METHODS: Record<LabMethodId, LabMethod> = {
  describe: {
    id: 'describe', label: 'Describe', verb: 'Cast from a description', maturity: 'stable', engine: 'qwen_voice_design',
    keepsIdentity: false, needsParent: false, needsRecipes: false,
    description: 'VoiceDesign invents a new speaker from an English description. Every take is a different person.',
    research: 'Measured on 100+ takes; owner listening: detailed descriptions work best (L-2026-11-18).',
  },
  variations: {
    id: 'variations', label: 'Variations', verb: 'Close variations', maturity: 'stable', engine: 'qwen_voice_design',
    keepsIdentity: false, needsParent: true, needsRecipes: false,
    description: 'The assistant rewrites the description in small steps; same script for a fair comparison. New people, similar type.',
    research: 'Same engine as Describe.',
  },
  redescribe: {
    id: 'redescribe', label: 'Re-describe', verb: 'New person, adjusted description', maturity: 'stable', engine: 'qwen_voice_design',
    keepsIdentity: false, needsParent: true, needsRecipes: false,
    description: 'Applies your wish to the description and casts again. Reliable, but the person changes.',
    research: 'Same engine as Describe.',
  },
  anchored: {
    id: 'anchored', label: 'Same person, but…', verb: 'Redesign with an identity anchor', maturity: 'experimental', engine: 'qwen_voice_design',
    keepsIdentity: true, needsParent: true, needsRecipes: true,
    description: 'VoiceDesign receives the parent’s speaker vector as an anchor; the description acts on that identity (“the same voice, but older”).',
    research: 'H8: identity 0.48–0.67 to the source vs ≈0 without anchor; “older” clearly slower. n = 2 per cell, not yet listened.',
  },
  nudge: {
    id: 'nudge', label: 'Nudge', verb: 'Move along age/gender', maturity: 'experimental', engine: 'qwen_custom_voice',
    keepsIdentity: true, needsParent: true, needsRecipes: true,
    description: 'Moves the voice along learned speaker-space axes (age, gender) and renders it with CustomVoice.',
    research: 'H7: age +1 kept identity for Emma (0.82 → 0.75), less for Jakob (0.74 → 0.61). Axes are learned from your design takes.',
  },
  direct: {
    id: 'direct', label: 'Direct', verb: 'Same voice, new delivery', maturity: 'beta', engine: 'qwen_custom_voice',
    keepsIdentity: true, needsParent: true, needsRecipes: true,
    description: 'Keeps the speaker vector and changes delivery (emotion, pace, attitude) with CustomVoice.',
    research: 'Directed clones: rank-1 identity 100 % across 60 takes; owner: “works very well in many cases”. Whisper inconsistent.',
  },
  blend: {
    id: 'blend', label: 'Blend', verb: 'Mix two voices', maturity: 'experimental', engine: 'qwen_custom_voice',
    keepsIdentity: false, needsParent: true, needsRecipes: true,
    description: 'Mixes the speaker vectors of two takes (norm-preserving) — a new voice between them.',
    research: 'Blends are smooth in vector space (L-2026-11-15); listening pending.',
  },
  siblings: {
    id: 'siblings', label: 'Relatives', verb: 'Similar voices around this one', maturity: 'experimental', engine: 'qwen_custom_voice',
    keepsIdentity: false, needsParent: true, needsRecipes: true,
    description: 'Draws voices close to the selected one in the speaker space: same family, small differences in timbre and character.',
    research: 'Measured 2026-11-15: below ≈0.9σ the rendered voice is indistinguishable from the source by the encoder (≈0.6, CustomVoice rendering ceiling); 1.2σ → 0.52, 1.8σ → 0.40, ≥2.5σ may flip gender. Not yet listened.',
  },
  discover: {
    id: 'discover', label: 'Discover', verb: 'Draw new voices from the speaker space', maturity: 'experimental', engine: 'qwen_custom_voice',
    keepsIdentity: false, needsParent: false, needsRecipes: true,
    description: 'Samples speakers that never existed from the space learned from your voices. Reproducible: the vector is stored.',
    research: 'H12: 10/10 sampled voices intelligible (WER ≤ 0.04), both genders, distinct. Plausibility not yet listened.',
  },
  'hybrid-design': {
    id: 'hybrid-design', label: 'Hybrid cast', verb: 'Cast with the merged model', maturity: 'experimental', engine: 'qwen_hybrid',
    keepsIdentity: false, needsParent: false, needsRecipes: false,
    description: 'The merged CustomVoice/VoiceDesign model designs from the description — one model that can also direct.',
    research: 'H10B: at t = 0.3 text-only design worked (WER 0); listening and a comparison against VoiceDesign pending.',
  },
  'hybrid-direct': {
    id: 'hybrid-direct', label: 'Hybrid direct', verb: 'Direct with the merged model', maturity: 'experimental', engine: 'qwen_hybrid',
    keepsIdentity: true, needsParent: true, needsRecipes: true,
    description: 'Directs the parent voice with the merged model (identity + description-level control).',
    research: 'H10B: identity 0.63 at t = 0.3 vs 0.83 pure CustomVoice; follows “older”.',
  },
};

export const MATURITY_LABEL: Record<Maturity, string> = { stable: 'Stable', beta: 'Beta', experimental: 'Experimental' };

export type SpeakerRecipe = {
  sources?: Array<{ generation_id?: string; profile_id?: string; preset?: string; weight?: number; via?: 'auto' | 'audio' | 'conditioning' }>;
  sample?: { seed: number; spread?: number; gender?: 'f' | 'm'; around?: { generation_id?: string; profile_id?: string } };
  moves?: { age?: number; gender?: number };
  label?: string;
};

export type LabTake = {
  generation_id: string;
  /** Lab flag variant (e.g. brief-en / brief-zh, engine-vd / engine-hybrid). */
  variant?: string;
  /** Takes rendered from the same candidate share a pair key (A/B pairs). */
  pair_key?: string;
  method: LabMethodId;
  label: string;
  engine: LabEngine;
  text: string;
  instruct?: string | null;
  recipe?: SpeakerRecipe | null;
  /** Lineage: takes this one was derived from. */
  parent_ids: string[];
  /** The take whose identity this one is meant to keep (identity trials). */
  identity_of?: string | null;
  why?: string;
};

export type LabRound = {
  id: string;
  at: string;
  kind: LabMethodId | 'mixed' | 'cast';
  wish?: string;
  understanding?: string;
  source?: string;
  takes: LabTake[];
  /** Lab-flag comparisons: the same candidate rendered two ways. */
  pairs?: Array<{ a: string; b: string; factor: string }>;
};

export type LabSession = {
  schema_version: 1;
  id: string;
  title: string;
  idea: string;
  language: string;
  draft_profile_id?: string | null;
  script: string;
  scripts: Array<{ text: string; source: string; at: string }>;
  rounds: LabRound[];
  shortlist: string[];
  kept: Array<{ generation_id: string; profile_id: string; name: string }>;
  notes?: string;
  revision?: number;
  created_at?: string;
  updated_at?: string;
};

export type LabMove = {
  method: LabMethodId;
  label: string;
  /** VoiceDesign/Hybrid description (English). */
  brief?: string;
  /** CustomVoice/Hybrid delivery direction (English). */
  delivery?: string;
  moves?: { age?: number; gender?: number };
  blendWith?: string;
  blendWeight?: number;
  sample?: { seed: number; spread?: number; gender?: 'f' | 'm' };
  /** "Same person, but …": the change in a few English words (composed into the brief). */
  change?: string;
  /** Root a saved voice (profile) instead of a take. */
  fromProfile?: string;
  variant?: string;
  pairKey?: string;
  why?: string;
  enabled: boolean;
};

export type LabCapabilities = { recipes: boolean; hybrid: boolean; designer: boolean };

export function newSessionId(): string {
  const random = typeof crypto !== 'undefined' && 'randomUUID' in crypto
    ? crypto.randomUUID().replace(/-/g, '').slice(0, 12)
    : Math.random().toString(36).slice(2, 14);
  return `vl-${random}`;
}

export function emptySession(idea: string, language: string, script = ''): LabSession {
  return {
    schema_version: 1, id: newSessionId(), title: titleFromIdea(idea), idea, language, draft_profile_id: null,
    script, scripts: script ? [{ text: script, source: 'initial', at: new Date().toISOString() }] : [],
    rounds: [], shortlist: [], kept: [],
  };
}

export function titleFromIdea(idea: string): string {
  const clean = idea.replace(/\s+/g, ' ').trim();
  if (!clean) return 'Untitled voice';
  return clean.length <= 60 ? clean : `${clean.slice(0, 57).replace(/\s+\S*$/, '')}…`;
}

export function methodAvailable(method: LabMethod, caps: LabCapabilities, hasParent: boolean): { ok: boolean; reason?: string } {
  if (!caps.designer && method.engine === 'qwen_voice_design') return { ok: false, reason: 'VoiceDesign is not available on this server.' };
  if (method.needsRecipes && !caps.recipes) return { ok: false, reason: 'This server has no voice recipes (speaker space).' };
  if (method.engine === 'qwen_hybrid' && !caps.hybrid) return { ok: false, reason: 'The Hybrid engine is not available.' };
  if (method.needsParent && !hasParent) return { ok: false, reason: 'Select a take first.' };
  return { ok: true };
}

/**
 * The palette by user intent (owner feedback 2026-11-15: "Make older" is
 * immediately clear, method names are not). Methods stay the implementation.
 */
export const METHOD_GROUPS: Array<{ title: string; hint: string; items: Array<{ method: LabMethodId; label: string; hint: string }> }> = [
  {
    title: 'Keep this person', hint: 'Same speaker, something changes',
    items: [
      { method: 'anchored', label: 'Change something…', hint: 'Say what should change; the voice keeps its identity anchor.' },
      { method: 'nudge', label: 'Older / younger', hint: 'Moves the speaker along the age axis.' },
      { method: 'direct', label: 'Other deliveries', hint: 'Same speaker, warm / excited / dry.' },
      { method: 'hybrid-direct', label: 'Direct (Hybrid)', hint: 'Delivery with the merged model.' },
    ],
  },
  {
    title: 'Find relatives', hint: 'New people close to this one',
    items: [
      { method: 'siblings', label: 'Relatives', hint: 'Voices near this one in the speaker space.' },
      { method: 'variations', label: 'More takes', hint: 'Same description, new people.' },
      { method: 'redescribe', label: 'Re-describe', hint: 'Edit the description, cast again.' },
    ],
  },
  {
    title: 'Mix', hint: 'Combine voices',
    items: [{ method: 'blend', label: 'Blend with…', hint: 'A voice between this take and another.' }],
  },
];

const FEMALE_WORDS = /(?<![\p{L}])(woman|female|girl|lady|she|her|frau|weiblich|mädchen|oma|\p{L}*(?:frau|wirtin|mutter|tante|oma|\p{L}erin))(?![\p{L}])/iu;
// German compounds count too (Gastwirt, Hausmeister, Staatsbürger).
const MALE_WORDS = /(?<![\p{L}])(man|male|boy|he|his|mann|männlich|junge|herr|\p{L}*(?:mann|wirt|herr|bürger|meister|vater|onkel|opa|grantler|erzähler|bauer))(?![\p{L}])/iu;

/**
 * Where in the speaker space a description points: gender side and an age
 * step. Used by Discover so the description steers which voices are drawn.
 */
export function regionFromIdea(idea: string): { gender?: 'f' | 'm'; ageStep: number; age?: number } {
  const female = FEMALE_WORDS.test(idea);
  const male = MALE_WORDS.test(idea);
  const gender = female === male ? undefined : female ? 'f' : 'm';
  const years = idea.match(/(?<!\d)([1-9]\d)(?:\s*(?:years?|jahre|jährig|er\b|ern\b|s\b)|(?=\s|,|$))/i);
  const decadeWords: Record<string, number> = { zwanzig: 25, dreißig: 35, vierzig: 45, fünfzig: 55, sechzig: 65, siebzig: 75, achtzig: 85, twenties: 25, thirties: 35, forties: 45, fifties: 55, sixties: 65, seventies: 75, eighties: 85 };
  let age = years ? Number(years[1]) : undefined;
  if (age === undefined) {
    const word = Object.keys(decadeWords).find((key) => idea.toLowerCase().includes(key));
    if (word) age = decadeWords[word];
  }
  if (age === undefined && /(?<![\p{L}])(alt|alte|alter|altes|älter|ältere|älterer|old|older|elderly|greis|greisin)(?![\p{L}])/iu.test(idea)) age = 72;
  if (age === undefined && /(?<![\p{L}])(jung|junge|young|teen)(?![\p{L}])/iu.test(idea)) age = 24;
  const ageStep = age === undefined ? 0 : age >= 65 ? 1 : age >= 55 ? 0.5 : age <= 30 ? -1 : age <= 40 ? -0.5 : 0;
  return { gender, ageStep, age };
}

export function allTakes(session: LabSession): LabTake[] {
  return session.rounds.flatMap((round) => round.takes);
}

export function findTake(session: LabSession, generationId: string | null | undefined): LabTake | null {
  if (!generationId) return null;
  return allTakes(session).find((take) => take.generation_id === generationId) || null;
}

/** Human letter code of a take within the whole session (A1, B3 …): round letter + index. */
export function takeCode(session: LabSession, generationId: string): string {
  const rounds = [...session.rounds].reverse(); // oldest first
  for (const [roundIndex, round] of rounds.entries()) {
    const index = round.takes.findIndex((take) => take.generation_id === generationId);
    if (index >= 0) return `${String.fromCharCode(65 + (roundIndex % 26))}${index + 1}`;
  }
  return '?';
}

/** Ancestors from the root to the take (inclusive). */
export function lineage(session: LabSession, generationId: string): LabTake[] {
  const chain: LabTake[] = [];
  const seen = new Set<string>();
  let current = findTake(session, generationId);
  while (current && !seen.has(current.generation_id)) {
    chain.unshift(current);
    seen.add(current.generation_id);
    current = findTake(session, current.parent_ids[0]);
  }
  return chain;
}

// ── moves → batch requests ─────────────────────────────────────────────

export type LabBatchItem = {
  profile_id: string;
  text: string;
  language: string;
  instruct?: string;
  speaker?: SpeakerRecipe;
};

export type LabBatchRequest = {
  engine: LabEngine;
  items: LabBatchItem[];
  meta: Array<Omit<LabTake, 'generation_id'>>;
};

export type MoveContext = {
  draftProfileId: string;
  script: string;
  language: string;
  parent: LabTake | null;
  /** Description of the parent (its instruct) or the session idea. */
  parentBrief: string;
};

function sourceOf(take: LabTake): NonNullable<SpeakerRecipe['sources']>[number] {
  return { generation_id: take.generation_id };
}

function moveLabel(move: LabMove): string {
  return move.label?.trim() || LAB_METHODS[move.method].label;
}

/** Translate enabled moves into one batch request per engine (each ≤ 4 rows). */
export function buildMoveRequests(moves: LabMove[], context: MoveContext, findById: (id: string) => LabTake | null): LabBatchRequest[] {
  const byEngine = new Map<LabEngine, LabBatchRequest>();
  const push = (engine: LabEngine, item: LabBatchItem, meta: Omit<LabTake, 'generation_id'>) => {
    const request = byEngine.get(engine) || { engine, items: [], meta: [] };
    request.items.push(item);
    request.meta.push(meta);
    byEngine.set(engine, request);
  };
  const parent = context.parent;
  for (const move of moves.filter((item) => item.enabled)) {
    const method = LAB_METHODS[move.method];
    if (!method) continue;
    if (method.needsParent && !parent && !(move.fromProfile && (move.method === 'direct' || move.method === 'hybrid-direct'))) continue;
    const text = context.script.trim();
    if (!text) continue;
    const base = { profile_id: context.draftProfileId, text, language: context.language };
    const brief = (move.brief || '').trim();
    const delivery = (move.delivery || '').trim();
    const lineageIds = parent ? [parent.generation_id] : [];
    const meta = (extra: Partial<Omit<LabTake, 'generation_id'>>): Omit<LabTake, 'generation_id'> => ({
      method: move.method, label: moveLabel(move), engine: method.engine, text, parent_ids: lineageIds,
      identity_of: method.keepsIdentity && parent ? parent.generation_id : null, why: move.why,
      ...(move.variant ? { variant: move.variant } : {}), ...(move.pairKey ? { pair_key: move.pairKey } : {}), ...extra,
    });
    switch (move.method) {
      case 'describe':
      case 'variations':
      case 'redescribe':
      case 'hybrid-design': {
        const instruct = brief || context.parentBrief;
        if (!instruct.trim()) continue;
        push(method.engine, { ...base, instruct }, meta({ instruct, recipe: null }));
        break;
      }
      case 'anchored': {
        const change = (move.change || '').trim();
        const instruct = change ? `The same voice, but ${change.replace(/^but\s+/i, '')}. ${context.parentBrief}`.slice(0, 1500) : brief || `The same voice. ${context.parentBrief}`;
        const recipe: SpeakerRecipe = { sources: [sourceOf(parent!)], label: moveLabel(move) };
        push(method.engine, { ...base, instruct, speaker: recipe }, meta({ instruct, recipe }));
        break;
      }
      case 'nudge': {
        const steps = { age: clampStep(move.moves?.age), gender: clampStep(move.moves?.gender) };
        const recipe: SpeakerRecipe = { sources: [sourceOf(parent!)], moves: pruneMoves(steps), label: moveLabel(move) };
        push(method.engine, { ...base, ...(delivery ? { instruct: delivery } : {}), speaker: recipe }, meta({ instruct: delivery || null, recipe }));
        break;
      }
      case 'direct':
      case 'hybrid-direct': {
        const source = move.fromProfile && !parent ? { profile_id: move.fromProfile } : sourceOf(parent!);
        const recipe: SpeakerRecipe = { sources: [source], label: moveLabel(move) };
        push(method.engine, { ...base, ...(delivery ? { instruct: delivery } : {}), speaker: recipe }, meta({ instruct: delivery || null, recipe }));
        break;
      }
      case 'siblings': {
        const sample = move.sample || { seed: randomSeed(), spread: 1.2 };
        const recipe: SpeakerRecipe = { sample: { seed: sample.seed, spread: sample.spread ?? 1.2, around: sourceOf(parent!) }, label: moveLabel(move) };
        push(method.engine, { ...base, ...(delivery ? { instruct: delivery } : {}), speaker: recipe }, meta({ instruct: delivery || null, recipe, identity_of: null }));
        break;
      }
      case 'blend': {
        const other = move.blendWith ? findById(move.blendWith) : null;
        if (!other || other.generation_id === parent!.generation_id) continue;
        const weight = Math.min(0.9, Math.max(0.1, move.blendWeight ?? 0.5));
        const recipe: SpeakerRecipe = {
          sources: [{ ...sourceOf(parent!), weight: round2(1 - weight) }, { ...sourceOf(other), weight: round2(weight) }],
          label: moveLabel(move),
        };
        push(method.engine, { ...base, ...(delivery ? { instruct: delivery } : {}), speaker: recipe },
          meta({ instruct: delivery || null, recipe, parent_ids: [parent!.generation_id, other.generation_id], identity_of: null }));
        break;
      }
      case 'discover': {
        const sample = move.sample || { seed: randomSeed(), spread: 1 };
        const steps = pruneMoves({ age: clampStep(move.moves?.age), gender: clampStep(move.moves?.gender) });
        const recipe: SpeakerRecipe = {
          sample: { seed: sample.seed, spread: sample.spread ?? 1, ...(sample.gender ? { gender: sample.gender } : {}) },
          ...(steps && Object.keys(steps).length ? { moves: steps } : {}),
          label: moveLabel(move),
        };
        push(method.engine, { ...base, ...(delivery ? { instruct: delivery } : {}), speaker: recipe },
          meta({ instruct: delivery || null, recipe, parent_ids: [], identity_of: null }));
        break;
      }
      default:
        break;
    }
  }
  // Each request becomes one tensor batch; split engines with more than 4 rows.
  const requests: LabBatchRequest[] = [];
  for (const request of byEngine.values()) {
    for (let offset = 0; offset < request.items.length; offset += 4) {
      requests.push({ engine: request.engine, items: request.items.slice(offset, offset + 4), meta: request.meta.slice(offset, offset + 4) });
    }
  }
  return requests;
}

function clampStep(value: number | undefined): number {
  if (!Number.isFinite(value)) return 0;
  return Math.max(-3, Math.min(3, Math.round((value as number) * 10) / 10));
}

function round2(value: number): number {
  return Math.round(value * 100) / 100;
}

function pruneMoves(moves: { age: number; gender: number }): SpeakerRecipe['moves'] {
  const result: SpeakerRecipe['moves'] = {};
  if (moves.age) result.age = moves.age;
  if (moves.gender) result.gender = moves.gender;
  return result;
}

/** A/B pairs of a round: takes that share a pair key (first two). */
export function pairsOf(takes: LabTake[], factor: string): Array<{ a: string; b: string; factor: string }> {
  const groups = new Map<string, LabTake[]>();
  for (const take of takes) if (take.pair_key) groups.set(take.pair_key, [...(groups.get(take.pair_key) || []), take]);
  return [...groups.values()].filter((group) => group.length >= 2).map((group) => ({ a: group[0].generation_id, b: group[1].generation_id, factor }));
}

export function randomSeed(): number {
  return Math.floor(Math.random() * 2_000_000_000);
}

export function batchSizeFor(rows: number): 1 | 2 | 4 {
  return rows <= 1 ? 1 : rows <= 2 ? 2 : 4;
}

export function recipeSummary(recipe: SpeakerRecipe | null | undefined, code: (id: string) => string): string {
  if (!recipe) return 'Description only';
  const parts: string[] = [];
  if (recipe.sample?.around) parts.push(`relative of ${recipe.sample.around.generation_id ? code(recipe.sample.around.generation_id) : 'a saved voice'} · seed ${recipe.sample.seed} · ${recipe.sample.spread ?? 0.35}σ`);
  else if (recipe.sample) parts.push(`new voice · seed ${recipe.sample.seed} · ${recipe.sample.spread ?? 1}σ${recipe.sample.gender ? ` · ${recipe.sample.gender === 'f' ? 'female' : 'male'} side` : ''}`);
  if (recipe.sources?.length) {
    parts.push(recipe.sources.map((source) => {
      const name = source.generation_id ? code(source.generation_id) : source.profile_id ? 'saved voice' : source.preset || '?';
      return recipe.sources!.length > 1 ? `${name} ${Math.round((source.weight ?? 1) * 100)}%` : name;
    }).join(' + '));
  }
  if (recipe.moves?.age) parts.push(`age ${recipe.moves.age > 0 ? '+' : ''}${recipe.moves.age}`);
  if (recipe.moves?.gender) parts.push(`gender ${recipe.moves.gender > 0 ? '+' : ''}${recipe.moves.gender}`);
  return parts.join(' · ');
}

// ── wishes ───────────────────────────────────────────────────────────────

export const WISH_CHIPS: Array<{ label: string; wish: string }> = [
  { label: 'Younger', wish: 'a bit younger' },
  { label: 'Older', wish: 'a bit older' },
  { label: 'More character', wish: 'more character and personality' },
  { label: 'Warmer', wish: 'warmer and friendlier' },
  { label: 'Less dialect', wish: 'less dialect, closer to standard pronunciation' },
  { label: 'More dialect', wish: 'a stronger regional accent' },
  { label: 'More energy', wish: 'more energy and drive' },
  { label: 'Calmer', wish: 'calmer and more relaxed' },
  { label: 'Other deliveries', wish: 'this exact speaker with three different deliveries' },
];

/** Offline planner: keyword rules when no assistant is available. */
export function localPlan(wish: string, parent: LabTake | null, caps: LabCapabilities): { moves: LabMove[]; understanding: string } {
  const text = wish.toLowerCase();
  const moves: LabMove[] = [];
  const brief = parent?.instruct || '';
  const has = (...words: string[]) => words.some((word) => text.includes(word));
  const age = has('younger', 'jünger', 'junger', 'jugendlich') ? -1 : has('older', 'älter', 'alter', 'aged') ? 1 : 0;
  const gender = has('female', 'weiblich', 'frau', 'woman') ? 1.5 : has('male', 'männlich', 'mann ') ? -1.5 : 0;
  if (age || gender) {
    if (caps.recipes) moves.push({ method: 'nudge', label: age ? (age < 0 ? 'Younger · nudge' : 'Older · nudge') : 'Gender · nudge', moves: { age, gender }, enabled: true, why: 'Moves the same speaker along a learned axis.' });
    const change = age < 0 ? 'but younger: brighter, lighter and quicker' : age > 0 ? 'but older: thinner, slightly rough, slower, less breath support' : gender > 0 ? 'but as a woman' : 'but as a man';
    if (caps.recipes && brief) moves.push({ method: 'anchored', label: 'Same person, adjusted', brief: `The same voice, ${change}. ${brief}`.slice(0, 1500), enabled: true, why: 'Keeps the identity anchor, lets the description change it.' });
  }
  const preset = deliveryPresets(true).find((item) => item.id !== 'neutral' && (text.includes(item.id) || text.includes(item.label.toLowerCase())));
  const deliveryWords: Array<[string[], string]> = [
    [['traurig', 'sad'], 'sad'], [['fröhlich', 'happy', 'freude', 'excited', 'begeist'], 'excited'],
    [['ironisch', 'trocken', 'dry', 'ironic'], 'ironic'], [['wütend', 'angry'], 'angry'],
    [['ruhig', 'calm', 'warm'], 'warm'], [['dramat'], 'dramatic'],
  ];
  const keyword = deliveryWords.find(([words]) => has(...words));
  const deliveryPreset = preset || (keyword ? deliveryPresets(true).find((item) => item.id === keyword[1]) : undefined);
  if (has('deliver', 'betonung', 'stimmung', 'emotion') && caps.recipes && parent) {
    for (const id of ['warm', 'excited', 'ironic']) {
      const item = deliveryPresets(true).find((entry) => entry.id === id)!;
      moves.push({ method: 'direct', label: item.label, delivery: item.instruct, enabled: true });
    }
  } else if (deliveryPreset && caps.recipes && parent) {
    moves.push({ method: 'direct', label: deliveryPreset.label, delivery: deliveryPreset.instruct, enabled: true });
  }
  if (!moves.length && parent) {
    moves.push({ method: 'redescribe', label: 'Re-describe', brief: `${brief} ${wish}`.trim().slice(0, 1500), enabled: true, why: 'Simple planner: appends the wish to the description.' });
    if (caps.recipes) moves.push({ method: 'anchored', label: 'Same person, adjusted', brief: `The same voice, but ${wish}. ${brief}`.slice(0, 1500), enabled: true });
  }
  return { moves: moves.slice(0, 4), understanding: 'Simple planner (no assistant): keyword rules. Connect ChatGPT for model-aware plans.' };
}

const METHOD_GUIDE = (caps: LabCapabilities) => (Object.values(LAB_METHODS) as LabMethod[])
  .filter((method) => methodAvailable(method, caps, true).ok)
  .map((method) => `- ${method.id} [${method.maturity}${method.keepsIdentity ? ', keeps identity' : ', new person'}]: ${method.description} Evidence: ${method.research}`)
  .join('\n');

export type DirectorRequest = {
  idea: string;
  language: string;
  wish: string;
  script: string;
  parent: LabTake | null;
  caps: LabCapabilities;
  evidence?: Record<string, { judgments: number; positive: number; negative: number }>;
  designGuide?: string;
  deliveryGuide?: string;
};

/** ChatGPT as voice director: turn a wish into 2–4 model-appropriate moves. */
export function buildDirectorPrompt(request: DirectorRequest): AssistPrompt {
  const language = LANGUAGE_NAMES[request.language] || request.language;
  const budget = scriptBudget(request.language, request.parent?.instruct || request.idea, AUDITION_TARGET_SECONDS);
  const evidence = Object.entries(request.evidence || {})
    .map(([method, item]) => `${method}: ${item.judgments} listening judgements, ${item.positive} positive, ${item.negative} negative`)
    .join('; ');
  const system = [
    'You are the voice director of a text-to-speech voice lab (Qwen3-TTS).',
    'The user listens to a voice and says what should change. You choose HOW to achieve it with the methods below,',
    'and you write the exact model inputs. Prefer methods that keep the person when the user wants to refine *this* voice;',
    'offer one reliable alternative when the identity-keeping methods are experimental.',
    '',
    'METHODS (id [maturity]):',
    METHOD_GUIDE(request.caps),
    '',
    'MODEL KNOWLEDGE (tested behaviour; follow it):',
    (request.designGuide || 'VoiceDesign descriptions are English; concrete acoustic words (pitch, timbre, pace, breath, texture) work; a stated age alone does not age a voice.').trim().slice(0, 3500),
    (request.deliveryGuide || 'Delivery directions are English and describe emotion, pace, loudness and attitude.').trim().slice(0, 2000),
    '',
    'OUTPUT: only JSON, no markdown:',
    '{"understanding":"one sentence in the user\'s language: what you will try","moves":[{"method":"id","label":"2-4 words","brief":"for describe/redescribe/variations/anchored/hybrid-design","delivery":"for direct/nudge/hybrid-direct (optional for nudge)","age":0,"gender":0,"why":"one short sentence in the user\'s language"}],"script":null}',
    '',
    'RULES:',
    '- 2 to 4 moves. Each move is one take; make them genuinely different attempts.',
    '- "brief" is English. For anchored, start with "The same voice, but …" and describe the change acoustically, then keep the rest of the description.',
    '- For redescribe/variations write a complete standalone description that keeps everything the user did not ask to change.',
    '- nudge: "age" and "gender" are axis steps between -2 and 2 (1 = one typical difference; younger is negative age; female is positive gender).',
    '- "delivery" is an English delivery direction (emotion, pace, loudness, attitude). Whisper is unreliable on cloned voices.',
    `- Only set "script" when the wish is about the words, dialect words or content. Then write it in ${language}, spoken style, about ${budget.targetChars} characters, never more than ${budget.maxChars}.`,
    '- Never invent methods that are not listed.',
  ].join('\n');
  const parent = request.parent;
  const prompt = [
    `Voice idea: ${request.idea || '(none)'}`,
    parent ? `Selected take: method ${parent.method}; description: ${parent.instruct || '(vector voice, no description)'}` : 'No take selected yet.',
    parent?.recipe ? `Its voice recipe: ${JSON.stringify(parent.recipe)}` : '',
    `Audition script (${language}): ${request.script}`,
    evidence ? `Listening evidence so far: ${evidence}` : '',
    `Wish: ${request.wish}`,
  ].filter(Boolean).join('\n');
  return { system, prompt };
}

export function parseDirectorPlan(text: string, caps: LabCapabilities, hasParent: boolean): { understanding: string; moves: LabMove[]; script: string | null } {
  const raw = extractJson(text) as { understanding?: unknown; moves?: unknown; script?: unknown } | null;
  if (!raw || !Array.isArray(raw.moves)) return { understanding: '', moves: [], script: null };
  const moves: LabMove[] = [];
  for (const entry of raw.moves as Array<Record<string, unknown>>) {
    const method = LAB_METHODS[String(entry.method) as LabMethodId];
    if (!method || !methodAvailable(method, caps, hasParent).ok) continue;
    const move: LabMove = {
      method: method.id,
      label: String(entry.label || method.label).slice(0, 40),
      enabled: true,
      why: entry.why ? String(entry.why).slice(0, 240) : undefined,
    };
    if (typeof entry.brief === 'string' && entry.brief.trim()) move.brief = entry.brief.trim().slice(0, 1500);
    if (typeof entry.delivery === 'string' && entry.delivery.trim()) move.delivery = entry.delivery.trim().slice(0, 600);
    const age = Number(entry.age);
    const gender = Number(entry.gender);
    if (method.id === 'nudge') move.moves = { age: Number.isFinite(age) ? clampStep(age) : 0, gender: Number.isFinite(gender) ? clampStep(gender) : 0 };
    const needsBrief = ['describe', 'variations', 'redescribe', 'anchored', 'hybrid-design'].includes(method.id);
    if (needsBrief && !move.brief) continue;
    if ((method.id === 'direct' || method.id === 'hybrid-direct') && !move.delivery) continue;
    if (method.id === 'nudge' && !move.moves?.age && !move.moves?.gender) continue;
    moves.push(move);
  }
  const script = typeof raw.script === 'string' && raw.script.trim() ? raw.script.trim() : null;
  return { understanding: String(raw.understanding || '').slice(0, 400), moves: moves.slice(0, 4), script };
}

// ── casting (first round) ──────────────────────────────────────────────────

export type CastingRequest = {
  idea: string;
  language: string;
  count: number;
  variation: VariationLevel;
  script?: string;
  guide?: string;
  /** Lab flag: also write each brief in Chinese (Qwen documents EN and ZH descriptions; H4). */
  chinese?: boolean;
};

export type CastingResult = { title: string; script: string; candidates: Array<{ label: string; brief: string; concept: string; briefZh?: string }> };

export function buildCastingPrompt(request: CastingRequest): AssistPrompt {
  const language = LANGUAGE_NAMES[request.language] || request.language;
  const budget = scriptBudget(request.language, request.idea, AUDITION_TARGET_SECONDS);
  const count = Math.max(2, Math.min(4, request.count));
  const variation = {
    close: 'Keep the candidates close to the idea; vary secondary traits (texture, pace, attitude).',
    distinct: 'Make the candidates clearly different interpretations (age, pitch, timbre, temperament, pace).',
    wild: 'Be bold: stretch the idea in surprising but usable directions; never drop an explicit requirement.',
  }[request.variation];
  const system = [
    'You are a casting director for a text-to-speech voice-design model (Qwen3-TTS VoiceDesign).',
    'You turn a voice idea into several candidate voice descriptions plus ONE audition script that every candidate will speak,',
    'so the listener compares voices fairly. The script must show the character (attitude, humour, dialect words if requested).',
    '',
    'MODEL KNOWLEDGE (follow it):',
    (request.guide || 'Descriptions in English; concrete acoustic words; name accent and native language; describe age acoustically.').trim().slice(0, 4000),
    '',
    'OUTPUT: only JSON, no markdown:',
    request.chinese
      ? '{"title":"2-5 words naming the voice","script":"...","candidates":[{"label":"2-4 words","brief":"English description","brief_zh":"the same description in natural Simplified Chinese","concept":"one short sentence in the user\'s language"}]}'
      : '{"title":"2-5 words naming the voice","script":"...","candidates":[{"label":"2-4 words","brief":"English description","concept":"one short sentence in the user\'s language"}]}',
    `Return exactly ${count} candidates.`,
    'RULES:',
    `- "brief": who speaks (gender, age, native ${language} speaker or requested accent), then acoustic qualities, then delivery and personality.`,
    `- "script" in ${language}, spoken style, no stage directions, about ${budget.targetChars} characters (~${AUDITION_TARGET_SECONDS} s), never more than ${budget.maxChars}. End with a complete sentence.`,
    `- ${variation}`,
    request.script?.trim() ? '- Keep the given script exactly; write only the candidates.' : '',
    request.chinese ? '- "brief_zh" says exactly the same as "brief" in natural Simplified Chinese (keep accent and language names; the voice still speaks the script language).' : '',
  ].filter(Boolean).join('\n');
  const prompt = [
    `Voice idea: ${request.idea}`,
    request.script?.trim() ? `Script to keep: ${request.script.trim()}` : '',
    `Variation seed: ${Math.random().toString(36).slice(2, 8)}`,
  ].filter(Boolean).join('\n');
  return { system, prompt };
}

export function parseCasting(text: string, request: CastingRequest): CastingResult | null {
  const raw = extractJson(text) as { title?: unknown; script?: unknown; candidates?: unknown } | null;
  if (!raw || !Array.isArray(raw.candidates)) return null;
  const candidates = (raw.candidates as Array<Record<string, unknown>>)
    .map((item) => ({
      label: String(item.label || '').trim().slice(0, 40) || 'Candidate',
      brief: String(item.brief || '').trim().slice(0, 1500),
      concept: String(item.concept || '').trim().slice(0, 240),
      ...(typeof item.brief_zh === 'string' && item.brief_zh.trim() ? { briefZh: item.brief_zh.trim().slice(0, 1500) } : {}),
    }))
    .filter((item) => item.brief.length >= 20)
    .slice(0, Math.max(2, Math.min(4, request.count)));
  const script = request.script?.trim() || String(raw.script || '').trim();
  if (!candidates.length || !script) return null;
  return { title: String(raw.title || '').trim().slice(0, 80) || titleFromIdea(request.idea), script, candidates };
}

export function auditionSecondsLimit(): number {
  return AUDITION_MAX_SECONDS;
}


// ── recovery from server history ──────────────────────────────────────────

type HistoryTake = {
  id: string; text: string; instruct?: string | null; engine?: string | null; status: string;
  batch_id?: string | null; created_at: string;
  conditioning?: { recipe?: Record<string, any>; resolved?: { sources?: Array<{ kind: string; ref: string }> } } | null;
};

function inferMethod(take: HistoryTake): LabMethodId {
  const recipe = take.conditioning?.recipe as SpeakerRecipe | undefined;
  if (take.engine === 'qwen_hybrid') return recipe ? 'hybrid-direct' : 'hybrid-design';
  if (take.engine === 'qwen_voice_design') return recipe ? 'anchored' : 'describe';
  if (recipe?.sample?.around) return 'siblings';
  if (recipe?.sample) return 'discover';
  if ((recipe?.sources?.length || 0) > 1) return 'blend';
  if (recipe?.moves && Object.keys(recipe.moves).length) return 'nudge';
  return 'direct';
}

/**
 * Rebuild a Voice Lab session from a Lab draft profile and its takes when the
 * session document is missing (e.g. a stale companion could not save it).
 * History is authoritative for takes; lineage comes from stored recipes.
 */
export function sessionFromHistory(profile: { id: string; name: string; language: string; design_prompt?: string | null }, takes: HistoryTake[]): LabSession {
  const done = takes.filter((take) => take.status === 'completed').sort((a, b) => a.created_at.localeCompare(b.created_at));
  const byBatch = new Map<string, HistoryTake[]>();
  for (const take of done) {
    const key = take.batch_id || take.id;
    byBatch.set(key, [...(byBatch.get(key) || []), take]);
  }
  const scripts = new Map<string, number>();
  for (const take of done) scripts.set(take.text, (scripts.get(take.text) || 0) + 1);
  const script = [...scripts.entries()].sort((a, b) => b[1] - a[1])[0]?.[0] || '';
  const idea = (profile.design_prompt || '').trim();
  const rounds: LabRound[] = [...byBatch.values()].map((group, index) => {
    const methods = new Set(group.map(inferMethod));
    return {
      id: `recovered-${index}`,
      at: group[0].created_at,
      kind: (index === 0 ? 'cast' : methods.size === 1 ? [...methods][0] : 'mixed') as LabRound['kind'],
      source: 'recovered from History',
      takes: group.map((take) => {
        const method = inferMethod(take);
        const recipe = (take.conditioning?.recipe as SpeakerRecipe | undefined) || null;
        const parents = (take.conditioning?.resolved?.sources || []).filter((source) => source.kind === 'generation').map((source) => source.ref);
        return {
          generation_id: take.id, method, label: LAB_METHODS[method].label, engine: LAB_METHODS[method].engine,
          text: take.text, instruct: take.instruct ?? null, recipe, parent_ids: parents,
          identity_of: LAB_METHODS[method].keepsIdentity ? parents[0] || null : null,
        } satisfies LabTake;
      }),
    };
  }).reverse();
  const name = profile.name.replace(/^Voice Lab · /, '').replace(/ · \d{4}$/, '');
  return {
    schema_version: 1, id: `vl-${profile.id.replace(/-/g, '').slice(0, 12)}`, title: titleFromIdea(name || idea), idea,
    language: profile.language || 'de', draft_profile_id: profile.id, script,
    scripts: script ? [{ text: script, source: 'recovered', at: done[0]?.created_at || new Date().toISOString() }] : [],
    rounds, shortlist: [], kept: [],
  };
}

export function isLabDraft(profile: { name: string; voice_type?: string | null }): boolean {
  return (profile.voice_type || '') === 'designed' && profile.name.startsWith('Voice Lab · ');
}
