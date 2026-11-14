import * as Dialog from '@radix-ui/react-dialog';
import { AnimatePresence, motion } from 'framer-motion';
import { AlertTriangle, Check, ChevronDown, X } from 'lucide-react';
import { useState } from 'react';
import type { ButtonHTMLAttributes, PropsWithChildren, ReactNode } from 'react';
import { deliveryPresets, MAX_DIRECTION_CHARS, presetForInstruct } from './delivery';

export function Button({
  children,
  className = '',
  variant = 'secondary',
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: 'primary' | 'secondary' | 'ghost' | 'danger' }) {
  return (
    <button className={`studio-button ${variant} ${className}`} {...props}>
      {children}
    </button>
  );
}

export function Pill({ children, tone = 'neutral' }: PropsWithChildren<{ tone?: string }>) {
  return <span className={`studio-pill ${tone}`}>{children}</span>;
}

export function Field({
  label,
  hint,
  children,
  className = '',
}: PropsWithChildren<{ label: string; hint?: string; className?: string }>) {
  return (
    <label className={`studio-field ${className}`}>
      <span className="studio-label">{label}</span>
      {children}
      {hint && <span className="studio-hint">{hint}</span>}
    </label>
  );
}

export function SectionTitle({ eyebrow, title, description, action }: {
  eyebrow?: string;
  title: ReactNode;
  description?: string;
  action?: ReactNode;
}) {
  return (
    <div className="section-title">
      <div>
        {eyebrow && <span className="eyebrow">{eyebrow}</span>}
        <h1>{title}</h1>
        {description && <p>{description}</p>}
      </div>
      {action && <div className="section-action">{action}</div>}
    </div>
  );
}

export function Disclosure({
  title,
  summary,
  children,
  open = false,
}: PropsWithChildren<{ title: string; summary?: string; open?: boolean }>) {
  return (
    <details className="studio-disclosure" open={open}>
      <summary>
        <span>
          <strong>{title}</strong>
          {summary && <small>{summary}</small>}
        </span>
        <ChevronDown size={16} />
      </summary>
      <div className="disclosure-body">{children}</div>
    </details>
  );
}

export function Modal({
  open,
  onOpenChange,
  title,
  description,
  children,
}: PropsWithChildren<{
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description?: string;
}>) {
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="studio-overlay" />
        <Dialog.Content className="studio-modal">
          <Dialog.Close className="modal-close" aria-label="Close"><X size={18} /></Dialog.Close>
          <Dialog.Title>{title}</Dialog.Title>
          {description && <Dialog.Description>{description}</Dialog.Description>}
          {children}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

export function Notice({ children, tone = 'info' }: PropsWithChildren<{ tone?: 'info' | 'warning' | 'success' }>) {
  return (
    <div className={`studio-notice ${tone}`}>
      {tone === 'warning' ? <AlertTriangle size={17} /> : <Check size={17} />}
      <div>{children}</div>
    </div>
  );
}

export function Toast({ message }: { message: string | null }) {
  return (
    <AnimatePresence>
      {message && (
        <motion.div
          className="studio-toast"
          initial={{ opacity: 0, y: 18, scale: 0.98 }}
          animate={{ opacity: 1, y: 0, scale: 1 }}
          exit={{ opacity: 0, y: 10 }}
        >
          {message}
        </motion.div>
      )}
    </AnimatePresence>
  );
}

/** Delivery direction input with one-click presets (shared by Create, Voices, Design). */
export function DirectionField({ value, onChange, hint, label = 'Direction', onSuggest, suggestions = [], forClone = false }: {
  value: string;
  onChange: (value: string) => void;
  hint?: string;
  label?: string;
  /** Ask the assistant for directions that suit the current text. */
  onSuggest?: () => Promise<void>;
  suggestions?: Array<{ label: string; instruct: string; why?: string }>;
  /** Directed clone: hide presets that did not transfer to cloned voices. */
  forClone?: boolean;
}) {
  const active = presetForInstruct(value);
  const [suggesting, setSuggesting] = useState(false);
  return (
    // A <div>, not <Field>'s <label>: a label would forward clicks on its text
    // to the first preset button.
    <div className="studio-field direction-field">
      <span className="studio-label">{label}</span>
      <div className="trait-chips direction-chips">
        {deliveryPresets(forClone).map((preset) => (
          <button
            key={preset.id}
            type="button"
            className={`trait-chip${active?.id === preset.id ? ' active' : ''}`}
            aria-pressed={active?.id === preset.id}
            onClick={() => onChange(preset.instruct)}
          >{preset.label}</button>
        ))}
        {suggestions.map((suggestion) => (
          <button
            key={`s-${suggestion.label}-${suggestion.instruct.length}`}
            type="button"
            className={`trait-chip suggested${value.trim() === suggestion.instruct ? ' active' : ''}`}
            title={suggestion.why ? `${suggestion.instruct} (${suggestion.why})` : suggestion.instruct}
            onClick={() => onChange(suggestion.instruct)}
          >✦ {suggestion.label}</button>
        ))}
        {onSuggest && <button type="button" className="trait-chip" disabled={suggesting} onClick={async () => {
          setSuggesting(true);
          try { await onSuggest(); } finally { setSuggesting(false); }
        }}>{suggesting ? 'Thinking…' : 'Suggest for this text'}</button>}
      </div>
      <textarea
        value={value}
        onChange={(event) => onChange(event.target.value)}
        maxLength={MAX_DIRECTION_CHARS}
        rows={2}
        placeholder="e.g. Speak with quiet amazement that grows into excitement."
        aria-label={label}
      />
      {hint && <span className="studio-hint">{hint}</span>}
    </div>
  );
}
