/**
 * Delivery direction: how a voice speaks a line (emotion, pace, energy, style),
 * separate from who speaks (the voice identity) and what is said (the text).
 *
 * Engines differ in how direction is expressed. Qwen3-TTS CustomVoice takes a
 * natural-language ``instruct``; Qwen Base has no direction input. A saved
 * (cloned) voice can therefore be rendered two ways:
 *   - faithful: Qwen Base with the reference audio + transcript (ICL), the
 *     most identity-faithful path, no direction;
 *   - directed: Qwen CustomVoice conditioned on the voice's speaker vector,
 *     with a direction. Expressive, but identity can drift (see LEARNINGS).
 */

export type DeliveryMode = 'faithful' | 'directed';

export type DeliveryPreset = {
  id: string;
  label: string;
  /** English: Qwen3-TTS instructs are documented and trained in English/Chinese. */
  instruct: string;
  /** False when the direction did not transfer to directed clones (LEARNINGS L-2026-11-09). */
  clones?: boolean;
};

/** Directions that the CustomVoice probe rendered audibly (see LEARNINGS L-2026-11-09). */
export const DELIVERY_PRESETS: DeliveryPreset[] = [
  { id: 'neutral', label: 'Neutral', instruct: '' },
  { id: 'warm', label: 'Warm narrator', instruct: 'Speak warmly and calmly, like a trusted narrator, with gentle pauses.' },
  { id: 'excited', label: 'Excited', instruct: 'Speak with growing excitement and joy, energetic, bright and fast.' },
  { id: 'sad', label: 'Sad', instruct: 'Speak in a sad, quiet voice, slow and heavy, close to tears.' },
  { id: 'ironic', label: 'Dry irony', instruct: 'Speak in a dry, ironic, deadpan tone, unimpressed.' },
  { id: 'whisper', label: 'Whisper', instruct: 'Whisper softly and secretively, very quiet and breathy.', clones: false },
  { id: 'angry', label: 'Angry', instruct: 'Speak angrily, loud, sharp and tense.' },
  { id: 'dramatic', label: 'Dramatic', instruct: 'Speak like a dramatic movie-trailer narrator, deep, slow and intense.' },
];

export const MAX_DIRECTION_CHARS = 500;

/** Presets offered for a voice: directed clones skip directions that did not transfer. */
export function deliveryPresets(forClone: boolean): DeliveryPreset[] {
  return forClone ? DELIVERY_PRESETS.filter((preset) => preset.clones !== false) : DELIVERY_PRESETS;
}

export function presetForInstruct(instruct: string): DeliveryPreset | null {
  const clean = instruct.trim();
  return DELIVERY_PRESETS.find((preset) => preset.instruct === clean) || null;
}

/** Engine that renders a cloned voice in the chosen delivery mode. */
export function clonedVoiceEngine(mode: DeliveryMode, expressiveCloneAvailable: boolean): 'qwen' | 'qwen_custom_voice' {
  return mode === 'directed' && expressiveCloneAvailable ? 'qwen_custom_voice' : 'qwen';
}

/**
 * Fixed comparison texts: the same words for every delivery and every voice,
 * so A/B listening compares voices and directions, not texts. Neutral enough
 * for any direction, varied enough (question, numbers, pause) to be revealing.
 */
export const COMPARISON_TEXTS: Record<string, string> = {
  de: 'Ich muss Ihnen etwas erzählen. Gestern Abend, kurz nach neun, stand plötzlich ein Fremder vor meiner Tür. Er hielt einen alten Brief in der Hand und fragte nur: Sind Sie sicher, dass Sie das lesen wollen?',
  en: 'I have to tell you something. Last night, just after nine, a stranger suddenly stood at my door. He held an old letter in his hand and only asked: are you sure you want to read this?',
};

export function comparisonText(language: string): string {
  return COMPARISON_TEXTS[language] || COMPARISON_TEXTS.en;
}

// ── Assistant: suggest directions for a given text ───────────────────────

export type SuggestedDirection = { label: string; instruct: string; why?: string };

/** Prompt for 3 contrasting delivery directions that suit a text (CustomVoice). */
export function buildDirectionPrompt(text: string, language: string, voiceHint: string, guide: string): { system: string; prompt: string } {
  const system = [
    'You are a voice director for a text-to-speech model that follows short English delivery directions.',
    'MODEL KNOWLEDGE (tested behaviour, follow it):',
    guide.trim() || 'Use short English directions about emotion, pace, loudness and style. Do not change who speaks.',
    '',
    'Task: read the text and propose exactly 3 contrasting but fitting ways to perform it.',
    'Each direction: one or two English sentences, concrete (emotion + pace + loudness/pitch movement + style), max 200 characters.',
    'Never change the speaker identity (age, gender, accent). Prefer directions the text itself supports.',
    'Output only JSON: {"directions":[{"label":"2-3 words","instruct":"...","why":"short reason in the language of the text"}]}',
  ].join('\n');
  const prompt = [
    `Text (${language}): ${text.trim().slice(0, 4000)}`,
    voiceHint.trim() ? `Voice: ${voiceHint.trim().slice(0, 300)}` : '',
  ].filter(Boolean).join('\n');
  return { system, prompt };
}

export function parseDirections(raw: string): SuggestedDirection[] {
  const clean = raw.replace(/<think>[\s\S]*?<\/think>/gi, '').replace(/```(?:json)?/gi, '');
  const start = clean.indexOf('{');
  const end = clean.lastIndexOf('}');
  if (start < 0 || end <= start) return [];
  try {
    const value = JSON.parse(clean.slice(start, end + 1)) as { directions?: unknown };
    if (!Array.isArray(value.directions)) return [];
    return value.directions
      .filter((item): item is Record<string, unknown> => Boolean(item) && typeof item === 'object')
      .map((item) => ({
        label: String(item.label || 'Direction').slice(0, 40),
        instruct: String(item.instruct || '').replace(/\s+/g, ' ').trim().slice(0, MAX_DIRECTION_CHARS),
        why: item.why ? String(item.why).slice(0, 200) : undefined,
      }))
      .filter((item) => item.instruct.length > 0)
      .slice(0, 3);
  } catch {
    return [];
  }
}
