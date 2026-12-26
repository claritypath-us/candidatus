import type { Schemas } from './api';

type Batch = Schemas['ImportOut'];
type Status = Schemas['ItemStatus'];

/** How many files or rows have any of these statuses. */
export function count(batch: Batch, ...statuses: Status[]): number {
  return statuses.reduce((sum, status) => sum + (batch.counts[status] ?? 0), 0);
}

/** How many files or rows no longer wait for the computer. */
export function finished(batch: Batch): number {
  return batch.total - count(batch, 'waiting', 'reading');
}

/** Says whether a batch will change by itself. */
export function active(batch: Batch): boolean {
  return count(batch, 'reading') > 0 || (batch.state === 'running' && count(batch, 'waiting') > 0);
}

/** Describes a batch in a few words. */
export function standing(batch: Batch): string {
  const thing = batch.is_list ? 'rows' : 'files';
  const left = count(batch, 'waiting', 'reading');
  const parts = [`${batch.total.toLocaleString()} ${batch.total === 1 ? thing.slice(0, -1) : thing}`];
  if (batch.state === 'cancelled') parts.push('cancelled');
  else if (left) parts.push(batch.state === 'paused' ? 'paused' : `${left.toLocaleString()} still to do`);
  const check = count(batch, 'review');
  if (check) parts.push(`${check.toLocaleString()} to check`);
  const failed = count(batch, 'failed');
  if (failed) parts.push(`${failed.toLocaleString()} failed`);
  if (parts.length === 1 && batch.total) parts.push('finished');
  return parts.join(', ');
}
