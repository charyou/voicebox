import { useEffect, useRef, useState } from 'react';

/** A text that is edited in place and saved when the field is left (Enter leaves a one-line field). */
export function InlineText({ value, onSave, className = '', placeholder, multiline = false }: {
  value: string; onSave: (value: string) => void; className?: string; placeholder?: string; multiline?: boolean;
}) {
  const [text, setText] = useState(value);
  useEffect(() => setText(value), [value]);
  const commit = () => { if (text.trim() !== value.trim()) onSave(text.trim()); };
  return multiline
    ? <textarea className={`cr-inline ${className}`} value={text} rows={2} placeholder={placeholder} onChange={(event) => setText(event.target.value)} onBlur={commit} />
    : <input className={`cr-inline ${className}`} value={text} placeholder={placeholder} onChange={(event) => setText(event.target.value)} onBlur={commit}
      onKeyDown={(event) => { if (event.key === 'Enter') (event.target as HTMLInputElement).blur(); }} />;
}

/** One audition at a time: `toggle(key, url)` plays a sound or stops the one that is playing. */
export function useAudition() {
  const audio = useRef<HTMLAudioElement | null>(null);
  const [playing, setPlaying] = useState<string | null>(null);
  useEffect(() => () => { audio.current?.pause(); }, []);
  const toggle = (key: string, url: string) => {
    if (!audio.current) {
      // a search result that is not fetched yet is previewed from where it lives; the browser tells that server
      // nothing but this page's local origin
      audio.current = new Audio();
      audio.current.addEventListener('ended', () => setPlaying(null));
      audio.current.addEventListener('error', () => setPlaying(null));
    }
    if (playing === key) {
      audio.current.pause();
      setPlaying(null);
      return;
    }
    audio.current.src = url;
    void audio.current.play().then(() => setPlaying(key)).catch(() => setPlaying(null));
  };
  return { playing, toggle };
}

export type Audition = ReturnType<typeof useAudition>;
