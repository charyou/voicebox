import type {
  BatchSummary,
  Generation,
  HistoryJobSummary,
  PodcastJobDetail,
} from './types';

export function mergeGenerationHistory(
  current: Generation[],
  incoming: Generation[],
): Generation[] {
  const byId = new Map(current.map((generation) => [generation.id, generation]));
  incoming.forEach((generation) => byId.set(generation.id, generation));
  return [...byId.values()].sort(
    (left, right) => Date.parse(right.created_at) - Date.parse(left.created_at),
  );
}

function jobStatus(generations: Generation[]): HistoryJobSummary['status'] {
  if (generations.some((generation) => !['completed', 'failed'].includes(generation.status))) return 'active';
  if (generations.some((generation) => generation.status === 'failed')) return 'attention';
  return 'complete';
}

function jobPerformance(generations: Generation[]): { seconds: number; rtf?: number } {
  let seconds = 0;
  const tensorGroups = new Map<string, number>();
  generations.forEach((generation) => {
    const performance = generation.performance;
    if (!performance) return;
    if (generation.batch_id && performance.batch_group_index != null && performance.batch_inference_seconds != null) {
      tensorGroups.set(`${generation.batch_id}:${performance.batch_group_index}`, performance.batch_inference_seconds);
    } else if (performance.inference_seconds != null) {
      seconds += performance.inference_seconds;
    }
  });
  seconds += [...tensorGroups.values()].reduce((total, value) => total + value, 0);
  const duration = generations.reduce((total, generation) => total + (generation.duration || 0), 0);
  return { seconds, ...(duration > 0 ? { rtf: seconds / duration } : {}) };
}

/**
 * Reconstruct Studio jobs from the core Voicebox generation ledger.
 *
 * `batch_id` is the durable job identity. Recent-batch summaries classify jobs
 * made by Studio, while Podcast snapshots supply titles and replacement-take
 * membership. No grouped-history server extension is required.
 */
export function buildStudioHistoryJobs(
  generations: Generation[],
  recentBatches: BatchSummary[],
  podcastDetails: Record<string, PodcastJobDetail> = {},
): HistoryJobSummary[] {
  const batchMetadata = new Map(recentBatches.map((batch) => [batch.batch_id, batch]));
  const podcastMembership = new Map<string, string>();
  Object.values(podcastDetails).forEach(({ job }) => {
    job.rows.forEach((row) => {
      if (row.generationId) podcastMembership.set(row.generationId, job.batchId);
      row.previousGenerationIds.forEach((id) => podcastMembership.set(id, job.batchId));
    });
  });

  const grouped = new Map<string, Generation[]>();
  generations.forEach((generation) => {
    const batchId = generation.batch_id || podcastMembership.get(generation.id);
    const key = batchId ? `batch:${batchId}` : `clip:${generation.id}`;
    grouped.set(key, [...(grouped.get(key) || []), generation]);
  });

  return [...grouped.entries()].map(([id, allGenerations]) => {
    const batchId = id.startsWith('batch:') ? id.slice('batch:'.length) : null;
    const podcastDetail = batchId ? podcastDetails[batchId] : undefined;
    const currentPodcastIds = new Set(
      podcastDetail?.job.rows.map((row) => row.generationId).filter((value): value is string => Boolean(value)) || [],
    );
    const currentGenerations = currentPodcastIds.size
      ? allGenerations.filter((generation) => currentPodcastIds.has(generation.id))
      : allGenerations;
    const jobGenerations = currentGenerations.length ? currentGenerations : allGenerations;
    const ordered = [...jobGenerations].sort(
      (left, right) => Date.parse(right.created_at) - Date.parse(left.created_at),
    );
    const latest = ordered[0];
    const metadata = batchId ? batchMetadata.get(batchId) : undefined;
    const source = podcastDetail ? 'studio_podcast' : metadata?.source || latest.source || (batchId ? 'studio_batch' : 'manual');
    const kind = source === 'studio_podcast' ? 'podcast' : batchId ? 'batch' : 'clip';
    const performance = jobPerformance(jobGenerations);
    const completed = metadata?.completed ?? jobGenerations.filter((row) => row.status === 'completed').length;
    const failed = metadata?.failed ?? jobGenerations.filter((row) => row.status === 'failed').length;
    const active = metadata?.active ?? Math.max(0, jobGenerations.length - completed - failed);
    const total = metadata?.total ?? jobGenerations.length;
    const preview = latest.text.replace(/\s+/g, ' ').trim();
    const title = podcastDetail?.job.title
      || (kind === 'podcast' ? `Podcast · ${batchId?.slice(0, 8)}` : null)
      || (kind === 'batch' ? `Batch · ${total} outputs` : null)
      || preview.slice(0, 80)
      || 'Untitled clip';

    return {
      id,
      kind,
      batch_id: batchId,
      primary_generation_id: latest.id,
      title,
      preview: preview.slice(0, 180),
      source,
      profile_names: [...new Set(jobGenerations.map((row) => row.profile_name || row.profile_id))].sort(),
      created_at: jobGenerations.reduce(
        (oldest, row) => Date.parse(row.created_at) < Date.parse(oldest) ? row.created_at : oldest,
        latest.created_at,
      ),
      updated_at: latest.created_at,
      total,
      completed,
      failed,
      active,
      status: active > 0 ? 'active' : failed > 0 ? 'attention' : jobStatus(jobGenerations),
      duration_seconds: jobGenerations.reduce((sum, row) => sum + (row.duration || 0), 0),
      inference_seconds: metadata?.inference_seconds ?? performance.seconds,
      inference_rtf: metadata?.inference_rtf ?? performance.rtf,
    } satisfies HistoryJobSummary;
  }).sort((left, right) => Date.parse(right.updated_at) - Date.parse(left.updated_at));
}
