import { Check, Sparkles, X } from 'lucide-react';
import { useCallback, useEffect, useMemo, useState } from 'react';
import { Button, Pill } from './components';
import { creatorApi } from './creator';
import type { BracketKind, BracketsView, Part, Work } from './creator';

type Act = <T>(operation: () => Promise<T>) => Promise<T | null>;

const KIND_TONES: Record<BracketKind, string> = { gloss: 'info', aside: 'neutral', quote: 'neutral', direction: 'warning', omit: 'warning' };

function marked(text: string) {
  return text.split(/(\([^()]*\))/g).map((piece, index) => (piece.startsWith('(') && piece.endsWith(')') ? <mark key={index}>{piece}</mark> : piece));
}

/**
 * Round brackets read aloud (`tools/studio/creator/brackets.py`): a listener hears no bracket. Every passage of the
 * chapter with one, how it is heard now, what each bracket is, and a reading to take. A new interpretation reads them
 * by itself; passages that already have takes only get a proposal here, because a new reading needs a new take.
 */
export function BracketsPanel({ work, part, act, busy, onClose }: { work: Work; part: Part; act: Act; busy: boolean; onClose: () => void }) {
  const [view, setView] = useState<BracketsView | null>(null);
  // what the panel shows changes with the readings of these passages (a reading taken, the assistant's proposals)
  const signature = useMemo(() => part.segments.filter((segment) => segment.text.includes('('))
    .map((segment) => `${segment.id}:${segment.spoken ?? ''}:${(segment as { bracket_proposal?: { by?: string } }).bracket_proposal?.by ?? ''}`).join('|'), [part.segments]);
  const load = useCallback(() => creatorApi.brackets(work.id, part.id).then(setView).catch(() => setView(null)), [work.id, part.id]);
  useEffect(() => { void load(); }, [load, signature]);
  const use = async (ids: string[]) => {
    const result = await act(() => creatorApi.brackets(work.id, part.id, { use: ids }));
    if (result) setView(result);
  };
  if (!view) return null;
  const waiting = view.brackets.filter((row) => row.literal);
  const withTakes = waiting.filter((row) => row.takes > 0).length;
  const pills = (kinds: BracketKind[]) => kinds.map((kind, index) => <Pill key={`${kind}-${index}`} tone={KIND_TONES[kind]}>{view.kinds[kind] ?? kind}</Pill>);
  return (
    <section className="cr-brackets" aria-label="Brackets">
      <header>
        <strong>Brackets</strong>
        <span>A listener hears no bracket: each one explains a word, is an aside, quotes, or says how something is done - and is read that way. The text, the subtitles and the exports keep every bracket.</span>
        <button type="button" className="cr-icon-button" onClick={onClose} aria-label="Close"><X size={14} /></button>
      </header>
      {waiting.length > 0 && (
        <div className="cr-brackets-actions">
          <Button variant="primary" disabled={busy} onClick={() => void use(waiting.map((row) => row.id))}>
            <Check size={14} /> Use {waiting.length === 1 ? 'this reading' : `these ${waiting.length} readings`}
          </Button>
          {view.assistant && (
            <Button disabled={busy} onClick={() => void act(() => creatorApi.brackets(work.id, part.id, { ask: true }))}
              title="The assistant reads the brackets of these passages (text only); its readings are checked against the words and shown here. Nothing changes until you take them.">
              <Sparkles size={14} /> Ask the assistant
            </Button>
          )}
          {withTakes > 0 && <span className="studio-hint">{withTakes === 1 ? 'One of them has' : `${withTakes} of them have`} a take: reading differently needs a new take.</span>}
        </div>
      )}
      {view.brackets.length === 0 && <p className="studio-hint">No heard passage of this chapter has round brackets.</p>}
      <ol>
        {view.brackets.map((row) => (
          <li key={row.id} className={row.literal ? 'waiting' : 'read'}>
            <p className="cr-brackets-text">{marked(row.text)}</p>
            {row.literal && row.proposal ? (
              <>
                <p className="cr-brackets-heard"><small>heard now</small>{row.heard}</p>
                <p className="cr-brackets-reading"><small>proposal · {row.proposal.by === 'assistant' ? 'the assistant' : 'rules'}</small>{row.proposal.spoken}</p>
                <div className="cr-brackets-row">
                  {pills(row.proposal.kinds)}
                  <Button disabled={busy} onClick={() => void use([row.id])}><Check size={13} /> Use{row.takes ? ' (needs a new take)' : ''}</Button>
                </div>
              </>
            ) : (
              <>
                <p className="cr-brackets-reading"><small>read as · {row.by === 'author' ? 'yours' : row.by === 'assistant' ? 'the assistant' : 'rules'}</small>{row.heard}</p>
                <div className="cr-brackets-row">{pills(row.kinds)}</div>
              </>
            )}
          </li>
        ))}
      </ol>
    </section>
  );
}
