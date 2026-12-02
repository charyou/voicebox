/**
 * Listening Lab (Research): pure helpers over Lab-store experiments.
 *
 * The store (tools/studio/lab_store.py) owns manifests, feedback and
 * aggregation; this module only decides presentation: trial order, blind A/B
 * sides, which answers exist, and how a Voice Lab shortlist becomes a blind
 * comparison experiment. Contract-tested (app/tests/studio-contracts.test.mjs).
 */

import type { LabSession, LabTake } from './voiceLab.ts';

export type CriterionId = 'preference' | 'naturalness' | 'identity' | 'expressiveness' | 'fit' | 'usability' | 'pull';

export type CriterionInfo = { label: string; scale: 'ab' | '1-5'; low?: string; high?: string };

export type ExperimentArm = { id: string; label: string; role: 'baseline' | 'candidate' | 'reference'; description?: string; method?: string };

export type ExperimentTake = {
  id: string;
  arm?: string;
  label?: string;
  audio: { file?: string; run?: string; generation_id?: string };
  text?: string | null;
  instruct?: string | null;
  voice?: string | null;
  method?: string;
  metrics?: Record<string, number | boolean>;
  /** Why this take exists, in the words of whoever made it (e.g. what the director said about a short). Shown where
   * the take is not blind: in the take list, in a rating trial, after an A/B answer is revealed. */
  note?: string;
};

export type ExperimentTrial = {
  id: string;
  kind: 'ab' | 'rate' | 'identity';
  question?: string;
  note?: string;
  a?: string;
  b?: string;
  take?: string;
  reference?: string;
  criterion?: string;
  criteria?: CriterionId[];
  blind?: boolean;
};

export type ExperimentManifest = {
  schema_version: 1;
  id: string;
  title: string;
  kind?: string;
  status?: string;
  hypothesis?: string;
  priority?: number;
  question?: string;
  why?: string;
  baseline?: string;
  novelty?: string;
  listen_for?: string[];
  promising_if?: string;
  decision?: string;
  automated?: { summary?: string };
  publishable?: boolean;
  publish_note?: string;
  source?: { kind?: string; run?: string; session_id?: string };
  arms: ExperimentArm[];
  takes: ExperimentTake[];
  trials: ExperimentTrial[];
};

export type FeedbackEvent = {
  id: string;
  at: string;
  experiment_id: string;
  kind: 'choice' | 'rating' | 'comment' | 'verdict' | 'flag';
  trial_id?: string;
  take_id?: string;
  criterion?: string;
  value?: string | number;
  comment?: string;
  rater?: string;
};

export type ArmResult = ExperimentArm & {
  wins: number; losses: number; ties: number; both_bad: number; cannot_judge: number;
  mean: Record<string, number>; n: Record<string, number>;
};

export type ExperimentDetail = {
  manifest: ExperimentManifest;
  feedback: FeedbackEvent[];
  results: {
    progress: { answered: number; total: number };
    trials: Array<{ id: string; answers: FeedbackEvent[]; complete: boolean }>;
    arms: ArmResult[];
    verdict: FeedbackEvent | null;
    comments: FeedbackEvent[];
  };
  swap: Record<string, boolean>;
  criteria: Record<string, CriterionInfo>;
  editable: boolean;
};

export type ExperimentSummary = {
  id: string;
  title: string;
  question?: string;
  hypothesis?: string;
  kind?: string;
  status: string;
  priority?: number;
  decision?: string;
  progress: { answered: number; total: number };
  verdict?: string | null;
  last_feedback_at?: string | null;
};

export type MethodEvidence = {
  judgments: number; positive: number; negative: number; neutral: number;
  flags: Record<string, number>; experiments: string[]; mean: Record<string, number>;
};

export const CHOICE_OPTIONS: Array<{ value: 'same' | 'both_bad' | 'cannot_judge'; label: string; key: string }> = [
  { value: 'same', label: 'No audible difference', key: 's' },
  { value: 'both_bad', label: 'Both bad', key: 'x' },
  { value: 'cannot_judge', label: 'Can’t judge', key: '?' },
];

export const VERDICT_OPTIONS: Array<{ value: 'promising' | 'not_promising' | 'inconclusive'; label: string }> = [
  { value: 'promising', label: 'Promising' },
  { value: 'inconclusive', label: 'Inconclusive' },
  { value: 'not_promising', label: 'Not promising' },
];

export function trialCriteria(trial: ExperimentTrial): string[] {
  return trial.kind === 'ab' ? [trial.criterion || 'preference'] : (trial.criteria || []);
}

/** Latest answer per criterion for one trial (the store keeps history). */
export function trialAnswers(detail: ExperimentDetail, trialId: string): Record<string, FeedbackEvent> {
  const answers: Record<string, FeedbackEvent> = {};
  for (const event of detail.feedback) {
    if (event.trial_id !== trialId || (event.kind !== 'choice' && event.kind !== 'rating') || !event.criterion) continue;
    answers[event.criterion] = event;
  }
  return answers;
}

/** Saved notes for one trial, oldest first (comment events and answers that carried a note). */
export function trialNotes(detail: ExperimentDetail, trialId: string): FeedbackEvent[] {
  return detail.feedback.filter((event) => event.trial_id === trialId && !!event.comment?.trim());
}

export function trialComplete(detail: ExperimentDetail, trial: ExperimentTrial): boolean {
  const answers = trialAnswers(detail, trial.id);
  return trialCriteria(trial).every((criterion) => answers[criterion] !== undefined);
}

/** Index of the first unanswered trial (or 0 when everything is answered). */
export function nextOpenTrial(detail: ExperimentDetail, from = 0): number {
  const trials = detail.manifest.trials;
  for (let offset = 0; offset < trials.length; offset += 1) {
    const index = (from + offset) % trials.length;
    if (!trialComplete(detail, trials[index])) return index;
  }
  return Math.min(from, Math.max(0, trials.length - 1));
}

/** Left/right takes for an A/B trial: hidden, stable swap from the store. */
export function abSides(detail: ExperimentDetail, trial: ExperimentTrial): [string, string] {
  const a = trial.a || '';
  const b = trial.b || '';
  return detail.swap[trial.id] ? [b, a] : [a, b];
}

export function takeById(detail: ExperimentDetail, takeId: string | undefined): ExperimentTake | undefined {
  return detail.manifest.takes.find((take) => take.id === takeId);
}

export function armOf(detail: ExperimentDetail, takeId: string | undefined): ExperimentArm | undefined {
  const take = takeById(detail, takeId);
  return detail.manifest.arms.find((arm) => arm.id === take?.arm);
}

const METRIC_LABELS: Record<string, [string, (value: number) => string]> = {
  duration_s: ['Duration', (v) => `${v.toFixed(1)} s`],
  lufs: ['Loudness', (v) => `${v.toFixed(1)} LUFS`],
  wer: ['Word error', (v) => `${Math.round(v * 100)} %`],
  gender_score: ['Gender axis', (v) => `${v > 0 ? '+' : ''}${v.toFixed(2)} (${v > 0 ? 'female' : 'male'} side)`],
  f0_median: ['Pitch (F0)', (v) => `${Math.round(v)} Hz`],
  f0_iqr: ['Pitch range', (v) => `${Math.round(v)} Hz`],
  rms_db_mean: ['Loudness', (v) => `${v.toFixed(1)} dB`],
  centred_sim: ['Identity (encoder)', (v) => v.toFixed(2)],
};

export function formatMetrics(metrics: Record<string, number | boolean> | undefined): Array<{ label: string; value: string }> {
  if (!metrics) return [];
  return Object.entries(metrics).flatMap(([key, value]) => {
    const entry = METRIC_LABELS[key];
    if (!entry || typeof value !== 'number') return [];
    return [{ label: entry[0], value: entry[1](value) }];
  });
}

export function statusLabel(summary: Pick<ExperimentSummary, 'status' | 'progress' | 'verdict'>): { label: string; tone: string } {
  if (summary.verdict) {
    return { label: summary.verdict.replace('_', ' '), tone: summary.verdict === 'promising' ? 'success' : summary.verdict === 'not_promising' ? 'danger' : 'warning' };
  }
  if (summary.progress.answered >= summary.progress.total && summary.progress.total) return { label: 'Listened · verdict open', tone: 'active' };
  if (summary.progress.answered) return { label: `${summary.progress.answered}/${summary.progress.total} listened`, tone: 'active' };
  return { label: 'Needs listening', tone: 'warning' };
}

export function audioSrc(experimentId: string, take: ExperimentTake): string {
  if (take.audio.generation_id) return `/api/audio/${encodeURIComponent(take.audio.generation_id)}`;
  return `/studio-control/lab/experiments/${encodeURIComponent(experimentId)}/audio/${encodeURIComponent(take.id)}`;
}

/**
 * A blind comparison experiment from Voice Lab takes: every pair of the
 * shortlist becomes one A/B trial ("which fits the idea better?"), plus a
 * naturalness/usability rating per take.
 */
export function shortlistExperiment(session: LabSession, takeIds: string[], code: (id: string) => string): ExperimentManifest {
  const takes = takeIds
    .map((id) => session.rounds.flatMap((round) => round.takes).find((take) => take.generation_id === id))
    .filter((take): take is LabTake => Boolean(take))
    .slice(0, 6);
  const arms = takes.map((take) => ({
    id: `arm-${take.generation_id.slice(0, 12)}`,
    label: `${code(take.generation_id)} · ${take.label}`,
    role: 'candidate' as const,
    method: take.method,
    description: take.instruct || undefined,
  }));
  const manifestTakes: ExperimentTake[] = takes.map((take, index) => ({
    id: take.generation_id,
    arm: arms[index].id,
    label: `${code(take.generation_id)} · ${take.label}`,
    method: take.method,
    audio: { generation_id: take.generation_id },
    text: take.text,
    instruct: take.instruct,
  }));
  const trials: ExperimentTrial[] = [];
  for (let i = 0; i < takes.length; i += 1) {
    for (let j = i + 1; j < takes.length; j += 1) {
      trials.push({
        id: `ab-${i}-${j}`, kind: 'ab', a: takes[i].generation_id, b: takes[j].generation_id, blind: true,
        criterion: 'preference', question: `Which voice fits “${session.idea || session.title}” better?`,
      });
    }
  }
  for (const take of takes) {
    trials.push({ id: `rate-${take.generation_id.slice(0, 12)}`, kind: 'rate', take: take.generation_id, criteria: ['naturalness', 'usability'] });
  }
  const stamp = new Date().toISOString().replace(/[-:T]/g, '').slice(0, 12);
  return {
    schema_version: 1,
    id: `lab-compare-${session.id.replace(/^vl-/, '').slice(0, 10)}-${stamp}`,
    title: `Blind comparison · ${session.title}`,
    kind: 'lab-comparison',
    status: 'needs-listening',
    question: `Which candidate is the best voice for “${session.idea || session.title}” — judged blind?`,
    why: 'Blind listening removes the bias of knowing which method or take produced a voice.',
    baseline: 'No fixed baseline: every candidate competes with every other.',
    novelty: `Candidates from ${new Set(takes.map((take) => take.method)).size} Voice Lab method(s).`,
    listen_for: ['Which voice fits the idea?', 'Naturalness: breath, rhythm, no artefacts.', 'Would you use it in a production?'],
    decision: 'The winner is a good candidate to keep as a voice; method wins feed the Lab’s method evidence.',
    source: { kind: 'lab-session', session_id: session.id },
    arms,
    takes: manifestTakes,
    trials,
  };
}
