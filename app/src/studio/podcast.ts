import type { ScriptRow } from './types';
import { migratePodcastContract } from './podcastContracts';
import type { FormatPreset } from './podcastContracts';

function parseCsvRecords(value: string): string[][] {
  const records: string[][] = [];
  let record: string[] = [];
  let field = '';
  let quoted = false;
  for (let index = 0; index < value.length; index += 1) {
    const char = value[index];
    if (char === '"') {
      if (quoted && value[index + 1] === '"') {
        field += '"';
        index += 1;
      } else {
        quoted = !quoted;
      }
    } else if (char === ',' && !quoted) {
      record.push(field.trim());
      field = '';
    } else if ((char === '\n' || char === '\r') && !quoted) {
      if (char === '\r' && value[index + 1] === '\n') index += 1;
      record.push(field.trim());
      field = '';
      if (record.some(Boolean)) records.push(record);
      record = [];
    } else {
      field += char;
    }
  }
  record.push(field.trim());
  if (record.some(Boolean)) records.push(record);
  if (quoted) throw new Error('The CSV ends inside a quoted field.');
  return records;
}

export function parsePodcastScript(value: string): ScriptRow[] {
  const cleaned = value.trim();
  if (!cleaned) throw new Error('Paste or import a script first.');
  const records = parseCsvRecords(cleaned.replace(/^```(?:csv)?\s*/i, '').replace(/\s*```$/, ''));
  const header = records[0]?.map((field) => field.toLowerCase());
  if (header?.includes('speaker') && header.includes('text')) {
    const indexes = Object.fromEntries(header.map((field, index) => [field, index]));
    return records.slice(1).map((fields, index) => {
      const speaker = fields[indexes.speaker]?.trim();
      const text = fields[indexes.text]?.trim();
      if (!speaker || !text) throw new Error(`CSV row ${index + 2} needs speaker and text.`);
      const rawPause = fields[indexes.pause_ms] || '350';
      const pauseMs = Number.parseInt(rawPause, 10);
      if (!Number.isFinite(pauseMs)) throw new Error(`CSV row ${index + 2} has an invalid pause_ms.`);
      return {
        sourceOrder: Number.parseInt(fields[indexes.order] || String(index + 1), 10) || index + 1,
        speaker,
        text,
        language: (fields[indexes.language] || '').trim().toLowerCase(),
        pauseMs: Math.min(5000, Math.max(-5000, pauseMs)),
      };
    });
  }

  return cleaned
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean)
    .map((line, index) => {
      const match = line.match(/^(?:\[([^\]]+)\]|([^:|]+))\s*[:|]\s*(.+)$/);
      if (!match) throw new Error(`Line ${index + 1} must look like "[Speaker]: text".`);
      return {
        sourceOrder: index + 1,
        speaker: (match[1] || match[2]).trim(),
        text: match[3].trim(),
        language: '',
        pauseMs: 350,
      };
    });
}

export function splitTurn(text: string, maxChars = 800): string[] {
  const cleaned = text.replace(/\s+/g, ' ').trim();
  if (cleaned.length <= maxChars) return [cleaned];
  const sentences = cleaned.split(/(?<=[.!?…])\s+/).filter(Boolean);
  const chunks: string[] = [];
  let current = '';
  for (const sentence of sentences) {
    if (sentence.length > maxChars) {
      if (current) chunks.push(current);
      current = '';
      for (let offset = 0; offset < sentence.length; offset += maxChars) {
        chunks.push(sentence.slice(offset, offset + maxChars).trim());
      }
    } else if (!current) current = sentence;
    else if (`${current} ${sentence}`.length <= maxChars) current = `${current} ${sentence}`;
    else {
      chunks.push(current);
      current = sentence;
    }
  }
  if (current) chunks.push(current);
  return chunks;
}

const LEGACY_PODCAST_FORMAT_PRESETS = [
  {
    id: 'writers-room',
    name: 'Universal writer’s room',
    brief: 'An uncut, scene-driven conversation with a cold open, changing relationships, genuine disagreement, callbacks, and a final thematic button.',
  },
  {
    id: 'interview-debate',
    name: 'Interview & debate',
    brief: 'A host-led interview that develops into a fair but forceful debate. Guests receive credible arguments, the host actively tests claims, and the midpoint changes the frame.',
  },
  {
    id: 'narrative-documentary',
    name: 'Narrative documentary',
    brief: 'A narrated documentary with carefully motivated scenes, primary-source moments, restrained explanation, and an evidence-led emotional arc.',
  },
  {
    id: 'comedy-panel',
    name: 'Comedy panel',
    brief: 'Fast ensemble comedy with distinct joke engines, strategic interruptions, escalating motifs, earned callbacks, and enough sincere tension to keep the satire grounded.',
  },
] as const;

export const PODCAST_FORMAT_PRESETS: FormatPreset[] = LEGACY_PODCAST_FORMAT_PRESETS.map(
  (preset) => migratePodcastContract('format-preset', preset) as FormatPreset,
);

export function buildPodcastPrompt(input: {
  topic: string;
  targetLength: string;
  tone: string;
  speakers: Array<{ name: string; role: string }>;
  formatBrief?: string;
  seriesName?: string;
  existingSeries?: boolean;
}): string {
  const speakers = input.speakers.filter((speaker) => speaker.name.trim());
  if (!speakers.length) throw new Error('Add at least one named speaker.');
  const setup = speakers.map((speaker) => `- ${speaker.name}: ${speaker.role || 'Guest'}`).join('\n');
  const formatBrief = input.formatBrief?.trim() || PODCAST_FORMAT_PRESETS[0].brief;
  const seriesMode = Boolean(input.existingSeries && formatBrief);
  const formatContract = seriesMode
    ? `This is an episode of the existing series “${input.seriesName?.trim() || 'Untitled series'}”. The SERIES FORMAT below is authoritative. Skip format invention and format-worldbuilding; preserve its recurring structure, identities, running devices, audience promise, and production rules while creating a genuinely new episode.`
    : `This starts or redefines a podcast series. Internally develop a precise reusable format before drafting. Your final response must begin with a JSON code block named PODCAST_FORMAT containing: series_name, one_sentence_promise, audience, tone, recurring_structure, host_function, speaker_rules, pacing_rules, recurring_devices, visual_or_audio_identity, prohibited_habits, and episode_variation_rules. That block is saved by the production interface for future episodes.`;

  return `# UNIVERSAL PODCAST WRITER'S ROOM

You are a senior podcast writer, story editor, comedy editor, dramaturg, continuity supervisor, fact-checker, and TTS dialogue specialist. Build a finished episode, not a topic list expanded into dialogue. Think through every development phase internally and revise until the script feels performed rather than written.

## SERIES / FORMAT CONTRACT

${formatContract}

<SERIES_FORMAT>
${formatBrief}
</SERIES_FORMAT>

## EPISODE BRIEF

Topic, premise, facts, required beats, and editorial angle:
${input.topic.trim() || 'Develop a focused topic from the available context.'}

Target runtime: ${input.targetLength.trim() || '10 minutes'}
Tone and production form: ${input.tone.trim() || 'Natural, modern, scene-driven conversation with clear handoffs.'}

Editorial identities (never replace these with local voice-profile IDs):
${setup}

Only these exact speaker names may appear in transcript rows:
${speakers.map((speaker) => speaker.name).join(', ')}

## WRITER'S ROOM PROCESS — DO INTERNALLY

1. FORMAT ORIENTATION
   ${seriesMode ? 'Use the supplied series format without reinventing it. Identify which recurring elements this episode activates and where it deliberately varies.' : 'Define the show’s audience promise, recurring structure, host function, speaker ecology, pacing grammar, repeatable motifs, and what future episodes may vary.'}

2. WORLD, FACT, AND CONTINUITY MAP
   Separate hard facts, supplied fiction, reasonable inference, open creative space, and forbidden contradictions. Do not silently import assumptions that break the brief. Research is not available unless the brief supplies it, so never fabricate precise citations or current facts.

3. CHARACTER ENGINES
   Give every speaker a private objective, worldview, pressure point, verbal rhythm, sentence-length tendency, conflict strategy, blind spot, and capacity to change tactics. Nobody exists merely to feed another speaker perfect setups. Opposition must receive at least one legitimate argument.

4. DRAMATIC QUESTION AND ARC
   State the dramatic question internally. Design a cold open that demonstrates the real premise within the first minute. Build cause-and-effect scenes, not sequential subtopics. Include at least two genuine re-engagements, a midpoint change of energy or frame, and an ending mechanism prepared earlier.

5. TENSION AND RELATIONSHIP TRACK
   Map who trusts, misunderstands, amuses, irritates, challenges, or protects whom at the beginning, midpoint, and end. At least one character must change strategy because the prior strategy failed. Let additional information fail when the deeper conflict is identity, incentives, fear, status, or values.

6. COMEDY / RHETORIC MAP
   If humor is requested, vary engines: misunderstanding, status reversal, literalism, escalation, undercut, callback, analogy, over-specificity, silence, and character-based contradiction. Do not repeat the same joke with new nouns. A callback must evolve or gain a different meaning.

7. SCENE OUTLINE
   For every sequence know: purpose, entering tension, new information, tactic, reversal, exit energy, setup planted, and later payoff. Cut scenes that merely restate the premise. Avoid stacking multiple conclusions after the strongest ending has already landed.

8. DIALOGUE PASS
   Write spoken language with interruptions, repairs, fragments, uneven eloquence, varied turn length, and reactions that answer the actual prior line. Avoid essay dialogue, host reaction filler, serial monologues, frictionless agreement, and characters announcing the theme.

9. ADVERSARIAL REVIEW
   After Draft V1, diagnose the slowest exposition, weakest scene, repeated rhythm, straw-man argument, unused setup, unearned reversal, out-of-character line, obvious thesis statement, and false ending. Make concrete structural revisions in Draft V2. Repeat until every major sequence earns its place.

10. TTS PERFORMANCE PASS
   Pause duration is dramatic timing, not punctuation conversion. Use:
   - -500 to -40 ms for an intentional interruption where the next speaker cuts in before the prior turn finishes;
   - 0–80 ms for immediate rebuttal, ping-pong, escalation, or near-simultaneous reaction;
   - 80–180 ms for quick handoff and banter;
   - 180–300 ms for a normal response;
   - 300–500 ms for a punchline, reveal, or meaningful beat;
   - 500–750 ms for a major reversal or transition;
   - 800+ ms only for a true scene break.
   Do not assign uniform pauses. Negative pauses are powerful and rare: use them only when interruption changes status, pressure, or comic rhythm.

## FINAL QUALITY GATE

Before serialization, verify internally:
- the first 30 seconds contain the episode’s central promise;
- the first minute demonstrates the actual premise;
- the dramatic question is clear without being stated mechanically;
- relationships and strategies change;
- credible opposition survives contact with the argument;
- the midpoint changes energy;
- every setup either pays off or is removed;
- references serve character, argument, analogy, or callback;
- the strongest callback changes meaning;
- the theme emerges from events rather than a speech;
- the final button lands once and the episode stops;
- spoken timing varies intentionally;
- target runtime is plausible at normal speech speed.

## DELIVERY CONTRACT

${seriesMode ? 'Output only the final transcript.' : 'Output the reusable PODCAST_FORMAT JSON block first, then the final transcript.'}
The transcript must be UTF-8 CSV inside exactly one code block with exactly these columns:

order,speaker,text,pause_ms,language

Rules:
- order starts at 1 and increments sequentially;
- speaker exactly matches one supplied name;
- one row is one natural speaking turn;
- text stays below 800 characters;
- language is the actual spoken-language code, such as de or en;
- pause_ms is the pause after that turn and may be negative for a deliberate interruption;
- spoken text only: no stage directions, Markdown, sound-effect notation, or speaker labels inside text;
- quote and escape CSV fields correctly, including quotation marks, commas, and line breaks;
- mechanically validate columns, order, speakers, languages, text length, CSV quoting, target runtime, and absence of stage directions.

No development notes, ratings, explanations, alternate drafts, or prose outside the required format block (new series only) and transcript CSV.`;
}
