<script lang="ts">
  import { api, message, type Schemas } from '../api';
  import { moment } from '../format';
  import { busy, progress } from '../labels';
  import { active, standing } from '../imports';
  import Confirm from '../parts/Confirm.svelte';
  import Drop from '../parts/Drop.svelte';
  import { attempt } from '../state.svelte';

  /** Adds candidates from resumes, and lists the resumes that still need a review. */
  interface Props { target?: string | undefined }
  const { target }: Props = $props();

  let queue = $state.raw<Schemas['ResumeQueue'] | null>(null);
  let batches = $state.raw<Schemas['ImportOut'][]>([]);
  let person = $state.raw<Schemas['CandidateOut'] | null>(null);
  let problem = $state('');
  let removing = $state<Schemas['DocumentOut'] | null>(null);

  const load = async () => {
    try { [queue, batches] = await Promise.all([api.get<Schemas['ResumeQueue']>('/documents'), api.get<Schemas['ImportOut'][]>('/imports')]); problem = ''; }
    catch (error) { problem = message(error); }
  };
  $effect(() => {
    void load();
    if (target) api.get<Schemas['CandidateOut']>(`/candidates/${target}`).then((found) => (person = found), (error) => (problem = message(error)));
    const timer = setInterval(() => { if (!document.hidden && (queue?.items.some((row) => busy(row.status)) || batches.some(active))) void load(); }, 3000);
    return () => clearInterval(timer);
  });
  const remove = async () => {
    const wanted = removing;
    if (wanted && (await attempt(() => api.delete(`/documents/${wanted.id}`), 'Resume removed.'))) { removing = null; await load(); }
  };
</script>

<div class="max-w-4xl space-y-6">
  <div>
    <h1 class="wrap-anywhere">{target ? `Add a resume for ${person?.display_name ?? '…'}` : 'Add candidates'}</h1>
    <p class="mt-1 text-muted">Upload a resume and the profile is filled in for you. You check it before anything is saved.</p>
  </div>

  {#if problem}<p class="error" role="alert">{problem}</p>{/if}
  {#if queue}
    <Drop {target} limit={queue.max_megabytes} onuploaded={load} />
    <p class="hint">
      {#if queue.reader.cloud}<strong class="text-alert">Resume text is sent to {queue.reader.provider}</strong> to be read by {queue.reader.model}.
      {:else}Read on your own server by {queue.reader.model}. Nothing is sent anywhere else.{/if}
    </p>
    {#if !target}<p class="flex flex-wrap items-center gap-x-6"><a class="link" href="#/new/list">Import a spreadsheet</a><a class="link" href="#/new/by-hand">Enter a candidate by hand</a></p>{/if}

    {#if queue.items.length}
      <section class="panel">
        <h2 class="mb-1">Waiting for you</h2>
        <ul class="rows">
          {#each queue.items as row (row.id)}
            <li class="flex flex-wrap items-center gap-x-4 gap-y-1 py-3">
              <div class="min-w-0 flex-1 basis-60">
                <p class="font-medium wrap-anywhere">{row.filename}</p>
                <p class={row.status === 'failed' ? 'hint error' : 'hint'}>{progress[row.status]}{row.status === 'failed' && row.error ? `: ${row.error}` : `, uploaded ${moment(row.uploaded_at)}`}</p>
              </div>
              <a class={row.status === 'review' ? 'btn' : 'btn-quiet'} href="#/resume/{row.id}" aria-label="{row.status === 'review' ? 'Review' : 'Open'} {row.filename}">{row.status === 'review' ? 'Review' : 'Open'}</a>
              <button type="button" class="link" aria-label="Remove {row.filename}" onclick={() => (removing = row)}>Remove</button>
            </li>
          {/each}
        </ul>
      </section>
    {/if}
    {#if batches.length && !target}
      <section class="panel">
        <h2 class="mb-1">Imports</h2>
        <ul class="rows">
          {#each batches as batch (batch.id)}
            <li class="relative py-3">
              <a class="font-medium wrap-anywhere after:absolute after:inset-0 hover:underline" href="#/import/{batch.id}">{batch.name}</a>
              <p class="hint">{standing(batch)}, {moment(batch.created_at)} by {batch.created_by}</p>
            </li>
          {/each}
        </ul>
      </section>
    {/if}
  {:else if !problem}<p class="text-muted">Loading…</p>{/if}
</div>

{#if removing}<Confirm title="Remove this resume?" text="{removing.filename} and everything read from it will be deleted. No candidate is changed." action="Remove" onyes={remove} onclose={() => (removing = null)} />{/if}
