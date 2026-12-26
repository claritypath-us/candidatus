<script lang="ts">
  import { untrack } from 'svelte';
  import { api, type Schemas } from '../api';
  import { employees, revenue } from '../labels';
  import Choice from '../parts/Choice.svelte';
  import Dialog from '../parts/Dialog.svelte';
  import { app, attempt } from '../state.svelte';

  /** Adds or edits, on a saved profile or (`onlocal`) in a resume review, a job. */
  interface Props { candidate?: string; job?: Schemas['PositionOut'] | Schemas['DraftPosition'] | undefined; onsaved?: (person: Schemas['CandidateOut']) => void; onlocal?: (values: Schemas['PositionIn']) => void; onclose: () => void }
  const { candidate, job, onsaved, onlocal, onclose }: Props = $props();
  /** The saved entry's id; an entry from a resume has none yet. */
  const saved = $derived(job && 'id' in job ? job.id : null);

  const start = (): Schemas['PositionIn'] => {
    if (!job) return { employer: '', title: '', is_current: false, board_experience: false, ma_experience: false };
    const { employer, title, ...rest } = job;
    const { id: _id, verification: _verification, source: _source, doubts: _doubts, ...values } = { id: '', verification: '', source: null, doubts: [], ...rest };
    return { ...values, employer: employer ?? '', title: title ?? '' };
  };
  let form = $state(untrack(start));
  let busy = $state(false);
  const DATE = { pattern: '(19|20)[0-9]{2}(-(0[1-9]|1[0-2]))?', placeholder: '2015 or 2015-03', title: 'A year such as 2015, or a year and month such as 2015-03' };
  const LISTS = [['function_id', 'function', 'Function'], ['industry_id', 'industry', 'Industry'], ['ownership_id', 'ownership', 'Company ownership']] as const;

  const submit = async (event: SubmitEvent) => {
    event.preventDefault();
    if (onlocal) { onlocal({ ...$state.snapshot(form), end_date: form.is_current ? null : form.end_date }); onclose(); return; }
    busy = true;
    const path = `/candidates/${candidate}/positions`;
    const data = { ...$state.snapshot(form), end_date: form.is_current ? null : form.end_date };
    const ok = await attempt(async () => onsaved?.(saved ? await api.put<Schemas['CandidateOut']>(`${path}/${saved}`, data) : await api.post<Schemas['CandidateOut']>(path, data)), 'Job saved.');
    busy = false;
    if (ok) onclose();
  };
</script>

<Dialog title={saved || onlocal ? 'Edit job' : 'Add job'} {onclose}>
  <form onsubmit={submit} class="space-y-5">
    <div class="grid gap-5 sm:grid-cols-2">
      <label class="field"><span>Title</span><input bind:value={form.title} required maxlength="300" /></label>
      <label class="field"><span>Employer</span><input bind:value={form.employer} required maxlength="300" /></label>
      <label class="field"><span>Started</span><input bind:value={form.start_date} {...DATE} /></label>
      <label class="field"><span>Ended</span><input bind:value={form.end_date} {...DATE} disabled={form.is_current} /></label>
    </div>
    <label class="tick"><input type="checkbox" bind:checked={form.is_current} />This is their current job</label>
    <label class="field"><span>Achievements</span><textarea bind:value={form.achievements} maxlength="20000"></textarea></label>
    <label class="field"><span>Responsibilities</span><textarea bind:value={form.responsibilities} maxlength="20000"></textarea></label>
    <div class="grid gap-5 sm:grid-cols-2">
      {#each LISTS as [field, kind, label] (field)}
        <label class="field"><span>{label}</span>
          <select bind:value={() => form[field] ?? '', (id) => (form[field] = id || null)}><option value="">Not known</option>{#each app.terms.filter((term) => term.kind === kind && (term.is_active || term.id === form[field])) as term (term.id)}<option value={term.id}>{term.name}</option>{/each}</select>
        </label>
      {/each}
      <label class="field"><span>Location</span><input bind:value={form.location} maxlength="300" /></label>
      <Choice label="Company revenue" labels={revenue} bind:value={form.revenue_band} empty="Not known" />
      <Choice label="Company employees" labels={employees} bind:value={form.employee_band} empty="Not known" />
      <label class="field"><span>Team size</span><input type="number" min="0" max="5000000" bind:value={form.team_size} /></label>
      <label class="field"><span>P&L responsibility</span><input bind:value={form.pnl_responsibility} maxlength="300" placeholder="$40M division" /></label>
      <label class="field"><span>Geographic scope</span><input bind:value={form.geographic_scope} maxlength="300" placeholder="North America" /></label>
    </div>
    <label class="tick"><input type="checkbox" bind:checked={form.ma_experience} />Included M&A work</label>
    <label class="tick"><input type="checkbox" bind:checked={form.board_experience} />Included board exposure</label>
    <button class="btn" disabled={busy}>{busy ? 'Saving…' : 'Save job'}</button>
  </form>
</Dialog>
