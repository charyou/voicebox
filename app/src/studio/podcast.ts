import type { ScriptRow } from './types';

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
        pauseMs: Math.min(5000, Math.max(0, pauseMs)),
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

export function buildPodcastPrompt(input: {
  topic: string;
  targetLength: string;
  tone: string;
  speakers: Array<{ name: string; role: string }>;
}): string {
  const speakers = input.speakers.filter((speaker) => speaker.name.trim());
  if (!speakers.length) throw new Error('Add at least one named speaker.');
  const setup = speakers.map((speaker) => `- ${speaker.name}: ${speaker.role || 'Guest'}`).join('\n');
  return `Create a complete podcast transcript for later text-to-speech production.

Topic: ${input.topic.trim() || 'Develop a focused topic from the available context.'}
Target length: ${input.targetLength.trim() || '10 minutes'}
Tone and format: ${input.tone.trim() || 'Natural, modern, concise, with clear handoffs.'}

Speakers:
${setup}

Output only UTF-8 CSV inside one code block with exactly these columns:
order,speaker,text,pause_ms,language

Rules:
- speaker must be one of: ${speakers.map((speaker) => speaker.name).join(', ')}
- one row is one natural speaking turn and stays below 800 characters
- language is an optional language code such as de or en; leave it blank to use the production default
- pause_ms is normally 200-650 and may be larger only for section transitions
- create a coherent arc: cold open, introduction, substantive sections, recap, closing
- write spoken text only; no markdown or stage directions inside text cells
- quote and escape CSV fields correctly, especially commas and line breaks`;
}
