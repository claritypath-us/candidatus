<script lang="ts">
  import { untrack } from 'svelte';
  import { api, documentFile, message, type Schemas } from '../api';
  import { hasJob, hasSchool } from '../candidate';
  import { period } from '../format';
  import { busy, progress, words } from '../labels';
  import Confirm from '../parts/Confirm.svelte';
  import { go } from '../route.svelte';
  import { attempt } from '../state.svelte';
  import CandidateForm from './CandidateForm.svelte';
  import EducationForm from './EducationForm.svelte';
  import PositionForm from './PositionForm.svelte';

  /** Checks what was read from a resume, beside the original, before it is saved. */
  interface Props { id: string; batch?: string | undefined }
  const { id, batch }: Props = $props();
  type Person = Schemas['CandidateOut'];
  interface Row<Entry> { entry: Entry; keep: boolean; known: boolean }

  const EMPTY: Schemas['ResumeDraft'] = { candidate: {}, positions: [], education: [], sources: {}, doubts: [], unused: [], shortened: false } as unknown as Schemas['ResumeDraft'];

  let resume = $state.raw<Schemas['DocumentDetail'] | null>(null);
  let problem = $state('');
  let byHand = $state(false);
  /** Who it belongs to: null while undecided, 'new', or a candidate's id. */
  let choice = $state<string | null>(null);
  let person = $state.raw<Person | undefined>(undefined);
  let ready = $state(false);
  let jobs = $state<Row<Schemas['DraftPosition']>[]>([]);
  let schools = $state<Row<Schemas['DraftEducation']>[]>([]);
  let date = $state('');
  let editing = $state<{ kind: 'job' | 'school'; index: number } | null>(null);
  let removing = $state(false);
  let side = $state<'original' | 'text'>('original');

  const draft = $derived(resume?.draft ?? (byHand ? EMPTY : null));
  const viewable = $derived(resume?.mime_type !== undefined && /pdf|image/.test(resume.mime_type));

  const decide = async (who: string) => {
    ready = false;
    choice = who;
    const found = who === 'new' ? undefined : await api.get<Person>(`/candidates/${who}`).catch((error) => { problem = message(error); return null; });
    if (found === null || choice !== who) return;
    person = found;
    jobs = (draft?.positions ?? []).map((entry) => { const known = hasJob(found, entry); return { entry: { ...entry }, keep: !known, known }; });
    schools = (draft?.education ?? []).map((entry) => { const known = hasSchool(found, entry); return { entry: { ...entry }, keep: !known, known }; });
    ready = true;
  };
  const load = async () => {
    try {
      const found = await api.get<Schemas['DocumentDetail']>(`/documents/${id}`);
      if (found.candidate_id) { go(`/candidate/${found.candidate_id}`); return; }
      resume = found;
      problem = '';
      if (found.status === 'review' && !choice) {
        if (found.target_id) await decide(found.target_id);
        else if (!found.matches.length) await decide('new');
      }
    } catch (error) { problem = message(error); }
  };
  $effect(() => {
    untrack(() => void load());
    const timer = setInterval(() => { if (!document.hidden && resume && busy(resume.status)) void load(); }, 2000);
    return () => clearInterval(timer);
  });

  const back = $derived(batch ? `/import/${batch}` : '/new');
  /** After one resume of a batch comes the next one that is ready, or the batch when all are done. */
  const following = async () => {
    const left = await api.get<Schemas['ImportItemPage']>(`/imports/${batch}/items?status=review`);
    const row = left.items.find((item) => item.document_id && item.document_id !== id);
    return row ? `/resume/${row.document_id}?batch=${batch}` : back;
  };
  const again = () => attempt(async () => { await api.post(`/documents/${id}/retry`); choice = null; byHand = false; await load(); });
  const remove = async () => { if (await attempt(() => api.delete(`/documents/${id}`), 'Resume removed.')) go(back); };
  const strip = <Entry extends { source?: unknown; doubts?: unknown }>({ source: _source, doubts: _doubts, ...values }: Entry) => values;
  const approve = (candidate: object) => api.post<Person>(`/documents/${id}/approve`, {
    candidate_id: person?.id ?? null,
    candidate,
    positions: $state.snapshot(jobs).filter((row) => row.keep).map((row) => strip(row.entry)),
    education: $state.snapshot(schools).filter((row) => row.keep).map((row) => strip(row.entry)),
    document_date: date,
  });
  const missing = (entry: Schemas['DraftPosition']) => [!entry.title && 'the title', !entry.employer && 'the employer'].filter(Boolean).join(' and ');
</script>

{#snippet doubts(names: string[] | undefined)}
  {#if names?.length}<p class="doubt">Not in the resume word for word, please check: {names.map((name) => words(name).toLowerCase()).join(', ')}</p>{/if}
{/snippet}

{#snippet entries()}
  <section class="panel">
    <label class="field sm:max-w-72"><span>Date of this resume, if known</span><input bind:value={date} pattern="(19|20)[0-9]{'{2}'}(-(0[1-9]|1[0-2]))?" placeholder="2015 or 2015-03" title="A year such as 2015, or a year and month such as 2015-03" /></label>
  </section>
  <section class="panel">
    <div class="flex min-h-11 items-center justify-between gap-3"><h2>Career history</h2><button type="button" class="btn-quiet" aria-label="Add a job" onclick={() => { jobs.push({ entry: { doubts: [] } as unknown as Schemas['DraftPosition'], keep: true, known: false }); editing = { kind: 'job', index: jobs.length - 1 }; }}>Add</button></div>
    <ol class="rows">
      {#each jobs as row, index (row)}
        {const job = $derived(row.entry)}
        <li class={['py-4', !row.keep && 'opacity-60']}>
          <h3>{job.title || 'No title found'}</h3>
          <p>{job.employer || 'No employer found'}{job.location ? `, ${job.location}` : ''}</p>
          <p class="hint">{period(job.start_date, job.end_date, job.is_current)}</p>
          {#if job.achievements}<p class="mt-2 wrap-anywhere whitespace-pre-wrap">{job.achievements}</p>{/if}
          {#if job.responsibilities}<p class="mt-2 text-muted wrap-anywhere whitespace-pre-wrap">{job.responsibilities}</p>{/if}
          {#if row.keep && missing(job)}<p class="doubt">Edit this job to add {missing(job)}.</p>{/if}
          {@render doubts(job.doubts)}
          {#if row.known}<p class="hint">Already on the profile</p>{/if}
          <div class="flex flex-wrap gap-x-6"><label class="tick"><input type="checkbox" bind:checked={row.keep} />Save this job</label><button type="button" class="link" aria-label="Edit {job.title ?? 'job'}{job.employer ? ` at ${job.employer}` : ''}" onclick={() => (editing = { kind: 'job', index })}>Edit</button></div>
        </li>
      {:else}<li class="text-muted">No jobs found.</li>{/each}
    </ol>
  </section>
  <section class="panel">
    <div class="flex min-h-11 items-center justify-between gap-3"><h2>Education and certifications</h2><button type="button" class="btn-quiet" aria-label="Add education" onclick={() => { schools.push({ entry: { is_certification: false, doubts: [] } as unknown as Schemas['DraftEducation'], keep: true, known: false }); editing = { kind: 'school', index: schools.length - 1 }; }}>Add</button></div>
    <ul class="rows">
      {#each schools as row, index (row)}
        {const school = $derived(row.entry)}
        <li class={['py-4', !row.keep && 'opacity-60']}>
          <h3>{[school.degree, school.field_of_study].filter(Boolean).join(', ') || school.institution || 'Nothing found'}</h3>
          <p class="hint">{[(school.degree || school.field_of_study) && school.institution, school.is_certification && 'Certification or license', school.graduation_year].filter(Boolean).join(', ')}</p>
          {@render doubts(school.doubts)}
          {#if row.known}<p class="hint">Already on the profile</p>{/if}
          <div class="flex flex-wrap gap-x-6"><label class="tick"><input type="checkbox" bind:checked={row.keep} />Save this</label><button type="button" class="link" aria-label="Edit {school.degree ?? school.institution ?? 'education'}" onclick={() => (editing = { kind: 'school', index })}>Edit</button></div>
        </li>
      {:else}<li class="text-muted">None found.</li>{/each}
    </ul>
  </section>
{/snippet}

{#if problem}<p class="error" role="alert">{problem}</p><a class="link" href="#{back}">Back to {batch ? 'the import' : 'resumes'}</a>{/if}
{#if resume}
  {const one = $derived(resume)}
  <header class="mb-6">
    {#if batch}<a class="link" href="#{back}">Back to the import</a>{/if}
    <h1>{draft ? 'Check what was found' : 'Resume'}</h1>
    <p class="text-muted wrap-anywhere">{one.filename}{one.page_count ? `, ${one.page_count} ${one.page_count === 1 ? 'page' : 'pages'}` : ''}{one.text_method === 'ocr' || one.text_method === 'mixed' ? ', scanned, so check spelling and numbers' : ''}</p>
  </header>

  {#if busy(one.status)}
    <section class="panel max-w-2xl space-y-3" role="status">
      <h2 class="flex items-center gap-3"><span class="size-5 animate-spin rounded-full border-3 border-sage border-t-transparent motion-reduce:animate-none"></span>{progress[one.status]}</h2>
      <p>This usually takes one to two minutes per resume. You can leave this page; it will wait for you under Add candidates.</p>
      <a class="btn-quiet" href="#/new">Add another resume</a>
    </section>
  {:else if one.status === 'failed' && !byHand}
    <section class="panel max-w-2xl space-y-4">
      <h2>This resume could not be read</h2>
      <p class="error" role="alert">{one.error}</p>
      <div class="flex flex-wrap gap-3">
        <button type="button" class="btn" onclick={again}>Try again</button>
        <button type="button" class="btn-quiet" onclick={() => { byHand = true; void decide(one.target_id ?? 'new'); }}>Fill it in by hand</button>
        <button type="button" class="link" onclick={() => (removing = true)}>Remove</button>
      </div>
    </section>
  {/if}

  {#if draft && !busy(one.status)}
    <div class="grid items-start gap-6 xl:grid-cols-[minmax(0,1fr)_minmax(0,34rem)]">
      <div class="min-w-0 space-y-6">
        {#if one.matches.length || one.target_id}
          <fieldset class="panel">
            <legend class="float-left mb-2 text-[1.2rem] font-medium">Who is this?</legend>
            <p class="hint clear-both mb-2">{one.matches.length ? 'This person may already be in your database.' : 'You added this resume from their profile.'}</p>
            {#if one.target_id && !one.matches.some((match) => match.id === one.target_id)}
              <label class="tick"><input type="radio" name="who" checked={choice === one.target_id} onchange={() => one.target_id && decide(one.target_id)} /><span>{person?.id === one.target_id ? person.display_name : 'The profile you came from'}</span></label>
            {/if}
            {#each one.matches as match (match.id)}
              <label class="tick py-1"><input type="radio" name="who" disabled={!match.can_edit} checked={choice === match.id} onchange={() => decide(match.id)} /><span class="min-w-0"><span class="font-medium">{match.display_name}</span> <span class="chip">{match.reason}</span><span class="hint block">{[match.current_title, match.current_employer].filter(Boolean).join(' at ') || 'No current job'}{match.can_edit ? '' : `. ${match.owner} shares this profile for viewing only.`}</span></span></label>
            {/each}
            <label class="tick"><input type="radio" name="who" checked={choice === 'new'} onchange={() => decide('new')} /><span>Someone new</span></label>
          </fieldset>
        {/if}
        {#if one.similar.length}
          <section class="panel">
            <h2>Another resume like this is waiting</h2>
            <p class="hint">Save the newest first. The others will then be offered to the same person.</p>
            <ul class="rows mt-1">{#each one.similar as row (row.id)}<li class="flex flex-wrap items-center gap-x-3"><a class="link wrap-anywhere" href="#/resume/{row.id}{batch ? `?batch=${batch}` : ''}">{row.filename}</a><span class="chip">{row.reason}</span></li>{/each}</ul>
          </section>
        {/if}
        {#if draft.shortened}<p class="doubt" role="alert">This resume is very long, so only the first part was read. Add the rest by hand.</p>{/if}
        {#if ready}
          {#if draft.unused?.length}
            <details class="panel" open={draft.unused.length <= 6}>
              <summary class="font-medium">Not used from the resume: {draft.unused.length} {draft.unused.length === 1 ? 'line' : 'lines'}</summary>
              <p class="hint mt-2">Add anything important below.</p>
              <ul class="mt-2 list-disc space-y-1 pl-5">{#each draft.unused as line, index (index)}<li class="wrap-anywhere">{line.text}</li>{/each}</ul>
            </details>
          {/if}
          {#key choice}
            <CandidateForm {person} review={{ draft, save: approve, entries, cancel: back, ...(batch ? { next: following } : {}) }} />
          {/key}
          <div class="flex flex-wrap items-center gap-x-6 border-t border-line pt-3">
            <button type="button" class="link" onclick={again}>Read it again</button>
            <button type="button" class="link" onclick={() => (removing = true)}>Remove this resume</button>
          </div>
        {:else if !choice}<p class="text-muted">Choose who this is to continue.</p>{/if}
      </div>

      <aside class="min-w-0 xl:sticky xl:top-4" aria-label="The resume">
        <div class="mb-3 flex flex-wrap items-center gap-2">
          {#if viewable}
            <button type="button" class={['btn-quiet', side === 'original' && 'bg-mint']} aria-pressed={side === 'original'} onclick={() => (side = 'original')}>Original</button>
            <button type="button" class={['btn-quiet', side === 'text' && 'bg-mint']} aria-pressed={side === 'text'} onclick={() => (side = 'text')}>Text</button>
          {/if}
          <a class="link ml-auto" href={documentFile(id)} target="_blank" rel="noreferrer">{viewable ? 'Open in a new tab' : 'Download the original'}</a>
        </div>
        {#if viewable && side === 'original'}
          <div class="max-h-[80dvh] space-y-3 overflow-y-auto rounded-2xl border border-line bg-[#e6eae8] p-2 xl:max-h-[calc(100dvh-7rem)]">
            {#if one.mime_type === 'application/pdf'}
              {#each { length: one.page_count ?? 0 }, index (index)}<img src="{documentFile(id, index + 1)}" alt="Page {index + 1} of the original" loading="lazy" class="min-h-40 w-full bg-white" />{:else}<p class="p-4">This file could not be opened.</p>{/each}
            {:else}<img src={documentFile(id)} alt="The original" class="w-full" />{/if}
          </div>
        {:else}<pre class="max-h-[80dvh] overflow-y-auto rounded-2xl border border-line bg-panel p-5 font-sans text-[0.95rem] wrap-anywhere whitespace-pre-wrap">{one.text?.replaceAll('\f', '\n\n') ?? 'No text was found.'}</pre>{/if}
      </aside>
    </div>
  {/if}
{:else if !problem}<p class="text-muted">Loading…</p>{/if}

{#if editing?.kind === 'job'}
  {const index = $derived(editing.index)}
  <PositionForm job={jobs[index]?.entry} onlocal={(values) => { const row = jobs[index]; if (row) { row.entry = { ...values, source: row.entry.source ?? null, doubts: [] } as Schemas['DraftPosition']; row.keep = true; } }} onclose={() => { if (!jobs[index]?.entry.title) jobs = jobs.filter((row) => row.entry.title || row.entry.employer); editing = null; }} />
{:else if editing?.kind === 'school'}
  {const index = $derived(editing.index)}
  <EducationForm entry={schools[index]?.entry} onlocal={(values) => { const row = schools[index]; if (row) { row.entry = { ...values, source: row.entry.source ?? null, doubts: [] } as Schemas['DraftEducation']; row.keep = true; } }} onclose={() => { schools = schools.filter((row) => row.entry.degree || row.entry.institution); editing = null; }} />
{/if}
{#if removing}<Confirm title="Remove this resume?" text="The file and everything read from it will be deleted. No candidate is changed." action="Remove" onyes={remove} onclose={() => (removing = false)} />{/if}
