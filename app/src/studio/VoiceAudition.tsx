import { LoaderCircle, Play, RefreshCw, Shuffle } from 'lucide-react';
import { useEffect, useState } from 'react';
import { audioUrl, studioApi, studioFeatureAvailability } from './api';
import type { VoiceboxServerCapabilities } from './api';
import { Button, Field, Notice } from './components';
import { comparisonText, DELIVERY_PRESETS, deliveryPresets } from './delivery';
import type { Generation, Profile } from './types';
import { isClonedVoice } from './voices';

const PENDING = new Set(['loading_model', 'generating']);
const DEFAULT_DIRECTIONS = ['excited', 'sad', 'angry'];

type Row = { label: string; engine: string; generation: Generation };

/**
 * Audition one saved voice in several deliveries with the same words.
 * Faithful = Qwen Base with the reference (cloned voices only); every other
 * card = CustomVoice with that direction. A fixed comparison text keeps A/B
 * fair; "New text" asks the assistant for a fresh script in the voice's style.
 */
export function VoiceAudition({ profile, capabilities, notify, refresh }: {
  profile: Profile;
  capabilities: VoiceboxServerCapabilities | null;
  notify: (message: string) => void;
  refresh: () => Promise<void>;
}) {
  const available = studioFeatureAvailability(capabilities);
  const cloned = isClonedVoice(profile);
  const directable = (cloned && available.expressiveClone) || profile.preset_engine === 'qwen_custom_voice';
  const [text, setText] = useState(() => comparisonText(profile.language));
  const [includeFaithful, setIncludeFaithful] = useState(true);
  const [directions, setDirections] = useState<string[]>(DEFAULT_DIRECTIONS);
  const [rows, setRows] = useState<Row[]>([]);
  const [pending, setPending] = useState(false);
  const [writing, setWriting] = useState(false);

  useEffect(() => { setText(comparisonText(profile.language)); setRows([]); }, [profile.id, profile.language]);
  const anyPending = rows.some((row) => PENDING.has(row.generation.status));
  useEffect(() => {
    if (!anyPending) return;
    const timer = window.setInterval(async () => {
      const next = await Promise.all(rows.map(async (row) => PENDING.has(row.generation.status)
        ? { ...row, generation: await studioApi.generation(row.generation.id).catch(() => row.generation) }
        : row));
      setRows(next);
    }, 1500);
    return () => window.clearInterval(timer);
  }, [anyPending, rows]);

  if (!directable && !cloned) return null;

  const toggle = (id: string) => setDirections((current) => current.includes(id)
    ? current.filter((value) => value !== id)
    : [...current, id].slice(-4));

  const newText = async () => {
    setWriting(true);
    try {
      const result = await studioApi.voiceIdeas({
        idea: profile.origin?.instruct || profile.description || profile.name,
        language: profile.language,
        count: 1,
        variation: 'close',
        expressiveness: 'bold',
        styles: [],
        target: 'script',
        currentInstruct: profile.origin?.instruct || profile.description || profile.name,
        avoid: [text],
      });
      if (result.ideas[0]) setText(result.ideas[0].script);
    } catch (error) {
      notify(error instanceof Error ? error.message : 'No new text this time.');
    } finally {
      setWriting(false);
    }
  };

  const audition = async () => {
    const clean = text.trim();
    if (!clean) return notify('Add a text to compare.');
    const chosen = DELIVERY_PRESETS.filter((preset) => directions.includes(preset.id));
    if (!chosen.length && !(cloned && includeFaithful)) return notify('Choose at least one delivery.');
    setPending(true);
    try {
      const seed = Math.floor(Math.random() * 2_000_000_000);
      const next: Row[] = [];
      if (cloned && includeFaithful) {
        const generation = await studioApi.generate({
          profile_id: profile.id, text: clean, language: profile.language, seed, engine: 'qwen',
          optimization_mode: 'upstream', max_chunk_chars: 800, crossfade_ms: 50, normalize: true,
        });
        next.push({ label: 'Faithful (reference)', engine: 'qwen', generation });
      }
      if (chosen.length && directable) {
        const result = await studioApi.directedTakes({
          profileId: profile.id, language: profile.language, text: clean, seed, instructs: chosen.map((preset) => preset.instruct),
        });
        result.generations.forEach((generation, index) => next.push({ label: chosen[index]?.label || 'Directed', engine: 'qwen_custom_voice', generation }));
      }
      setRows(next);
      await refresh();
    } catch (error) {
      notify(error instanceof Error ? error.message : 'Audition failed to start.');
    } finally {
      setPending(false);
    }
  };

  return (
    <div className="voice-audition">
      <div className="voice-group-heading"><h2>Try deliveries</h2><span>same words, different direction</span></div>
      {!directable && <Notice tone="info">This server cannot direct cloned voices yet; only the faithful rendering is available.</Notice>}
      <Field label="Text" hint="The fixed comparison text keeps A/B listening fair. “New text” writes a fresh script for this voice.">
        <textarea rows={3} value={text} onChange={(event) => setText(event.target.value)} />
      </Field>
      <div className="direction-chips">
        {cloned && <button type="button" className={`trait-chip ${includeFaithful ? 'active' : ''}`} aria-pressed={includeFaithful} onClick={() => setIncludeFaithful(!includeFaithful)}>Faithful</button>}
        {directable && deliveryPresets(cloned).filter((preset) => preset.id !== 'neutral').map((preset) => (
          <button key={preset.id} type="button" className={`trait-chip ${directions.includes(preset.id) ? 'active' : ''}`} aria-pressed={directions.includes(preset.id)} onClick={() => toggle(preset.id)}>{preset.label}</button>
        ))}
      </div>
      <div className="form-actions">
        <Button variant="ghost" onClick={() => setText(comparisonText(profile.language))}><RefreshCw size={14} /> Comparison text</Button>
        <Button variant="ghost" onClick={newText} disabled={writing}>{writing ? <LoaderCircle className="spin" size={14} /> : <Shuffle size={14} />} New text</Button>
        <Button variant="primary" onClick={audition} disabled={pending || anyPending}>{pending || anyPending ? <LoaderCircle className="spin" size={15} /> : <Play size={15} />} Audition</Button>
      </div>
      {rows.length > 0 && <div className="audition-grid">
        {rows.map((row) => (
          <article className="take-card" key={row.generation.id}>
            <div className="take-head"><div><strong>{row.label}</strong><span>{row.generation.status === 'completed' ? `${row.generation.duration?.toFixed(1)} s` : row.generation.status === 'failed' ? 'Failed' : 'Rendering…'}</span></div></div>
            {row.generation.status === 'completed' && <audio controls preload="none" src={audioUrl(row.generation.id)} />}
            {row.generation.error && <p className="take-error">{row.generation.error}</p>}
          </article>
        ))}
      </div>}
      {directable && cloned && <small className="studio-hint">Directed cards use CustomVoice with this voice's speaker vector: expressive, but identity can drift. Faithful stays closest to the reference.</small>}
    </div>
  );
}
