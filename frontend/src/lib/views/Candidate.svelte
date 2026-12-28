<script lang="ts">
  import { onMount } from 'svelte';
  import { api, documentFile, message, type Schemas } from '../api';
  import { day, partial, period } from '../format';
  import { career, contact, employees, options, relationship, relocation, revenue, stage, term as termNames } from '../labels';
  import Confirm from '../parts/Confirm.svelte';
  import Dialog from '../parts/Dialog.svelte';
  import OnSlates from '../parts/OnSlates.svelte';
  import Words from '../parts/Words.svelte';
  import { go, refine } from '../route.svelte';
  import { app, attempt, can, loadLists, tagsInUse } from '../state.svelte';
  import AddToSlate from './AddToSlate.svelte';
  import CandidateForm from './CandidateForm.svelte';
  import EducationForm from './EducationForm.svelte';
  import History from './History.svelte';
  import PositionForm from './PositionForm.svelte';
  import Share from './Share.svelte';

  /** One candidate's page. `screen` is profile, history or edit. */
  interface Props { id: string; screen: string }
  const { id, screen }: Props = $props();
  type Person = Schemas['CandidateOut'];
  type Job = Schemas['PositionOut'];
  type School = Schemas['EducationOut'];

  let person = $state.raw<Person | null>(null);
  let resumes = $state.raw<Schemas['DocumentOut'][]>([]);
  let problem = $state('');
  let form = $state<{ kind: 'job'; row?: Job } | { kind: 'school'; row?: School } | null>(null);
  let asking = $state<'archive' | 'erase' | { path: string; name: string } | { resume: string; name: string } | { merge: string; name: string } | null>(null);

  /** The tags while they are being changed. */
  let tagging = $state<string[] | null>(null);
  let busy = $state(false);
  let slating = $state(false);

  const saveTags = async (event: SubmitEvent) => {
    event.preventDefault();
    busy = true;
    if (await attempt(async () => { person = await api.patch<Person>(`/candidates/${id}`, { tags: tagging }); await loadLists(); }, 'Tags saved.')) tagging = null;
    busy = false;
  };
  const load = async () => {
    try { [person, resumes] = await Promise.all([api.get<Person>(`/candidates/${id}`), api.get<Schemas['DocumentOut'][]>(`/candidates/${id}/documents`)]); if (person.id !== id) refine(`/candidate/${person.id}`); }
    catch (error) { problem = message(error); }
  };
  onMount(load);

  const name = (termId?: string | null) => app.terms.find((term) => term.id === termId)?.name;
  const place = (one: Person) => [one.location_city, one.location_state, one.location_country].filter(Boolean).join(', ');
  const groups = (one: Person) => (['industry', 'function', 'executive_level', 'leadership', 'skill'] as const)
    .map((kind) => [termNames[kind], one.terms.filter((term) => term.kind === kind)] as const).filter(([, terms]) => terms.length);
  const facts = (job: Job) => [
    ['Function', name(job.function_id)], ['Industry', name(job.industry_id)], ['Ownership', name(job.ownership_id)],
    ['Company revenue', job.revenue_band && revenue[job.revenue_band]], ['Company employees', job.employee_band && employees[job.employee_band]],
    ['Team', job.team_size?.toLocaleString()], ['P&L', job.pnl_responsibility], ['Scope', job.geographic_scope],
    ['Included', [job.ma_experience && 'M&A', job.board_experience && 'board exposure'].filter(Boolean).join(', ')],
  ].filter((fact): fact is [string, string] => Boolean(fact[1]));
  const link = (row: Schemas['ContactOut']) =>
    row.kind === 'email' ? `mailto:${row.value}` : row.kind === 'phone' ? `tel:${row.value.replace(/[^\d+]/g, '')}` : /^https?:\/\//i.test(row.value) ? row.value : undefined;
  const act = (path: string, done: string) => attempt(async () => { person = await api.post<Person>(`/candidates/${id}/${path}`); }, done);
  const yes = async () => {
    const wanted = asking;
    const ok = wanted === 'archive' ? await act('archive', 'Archived. The record is still complete and searchable.')
      : wanted === 'erase' ? await attempt(() => api.delete(`/candidates/${id}`), 'Permanently deleted.')
      : wanted && 'resume' in wanted ? await attempt(async () => { await api.delete(`/documents/${wanted.resume}`); await load(); }, 'Resume removed.')
      : wanted && 'merge' in wanted ? await attempt(async () => { await api.post(`/merges/${wanted.merge}/undo`); await load(); }, `${wanted.name} is a separate profile again.`)
      : wanted ? await attempt(async () => { person = await api.delete<Person>(wanted.path); }, 'Removed.') : false;
    if (!ok) return;
    asking = null;
    if (wanted === 'erase') go('/candidates');
  };
</script>

{#snippet block(title: string, add: (() => void) | null, body: import('svelte').Snippet)}
  <section class="panel">
    <div class="flex min-h-11 items-center justify-between gap-3"><h2>{title}</h2>{#if add && person?.can_edit}<button type="button" class="btn-quiet" aria-label="Add to {title.toLowerCase()}" onclick={add}>Add</button>{/if}</div>
    {@render body()}
  </section>
{/snippet}

{#snippet tools(label: string, edit: () => void, path: string)}
  {#if person?.can_edit}<div class="flex gap-5"><button type="button" class="link" aria-label="Edit {label}" onclick={edit}>Edit</button><button type="button" class="link" aria-label="Remove {label}" onclick={() => (asking = { path, name: label })}>Remove</button></div>{/if}
{/snippet}

{#if problem}
  <p class="error" role="alert">{problem}</p><a class="link" href="#/candidates">Back to candidates</a>
{:else if !person}<p class="text-muted">Loading…</p>
{:else if screen === 'edit' && person?.can_edit}<CandidateForm {person} onsaved={(saved) => (person = saved)} />
{:else}
  <header class="mb-5">
    <div class="flex flex-wrap items-start justify-between gap-4">
      <div class="min-w-0">
        <div class="flex flex-wrap items-center gap-x-2"><h1 class="wrap-anywhere">{person.display_name}</h1><OnSlates name={person.display_name} slates={person.slates} /></div>
        <p class="mt-1 text-lg wrap-anywhere">{[person.current_title, person.current_employer].filter(Boolean).join(' at ') || 'No current job'}</p>
        {#if place(person)}<p class="text-muted">{place(person)}</p>{/if}
      </div>
      <div class="flex flex-wrap gap-3">
        {#if can('edit')}<button type="button" class="btn-quiet" onclick={() => (slating = true)}>Add to a slate</button>{/if}
        {#if person?.can_edit}<a class="btn" href="#/candidate/{id}/edit">Edit profile</a>{/if}
      </div>
    </div>
    <div class="mt-3 flex flex-wrap items-center gap-2">
      {#if person?.can_edit}
        <select class="w-auto!" aria-label="Relationship" value={person.relationship_status} onchange={(event) => { const status = event.currentTarget.value; void attempt(async () => { person = await api.patch<Person>(`/candidates/${id}`, { relationship_status: status }); }, 'Status saved.'); }}>{#each options(relationship) as [code, label] (code)}<option value={code}>{label}</option>{/each}</select>
      {:else}<span class="chip">{relationship[person.relationship_status]}</span>{/if}
      {#if person.archived_at}<span class="chip bg-[#e8e8e8]! text-muted!">Archived {day(person.archived_at)}</span>{/if}
      {#each person.tags as tag (tag.id)}<a class="chip min-h-11 hover:underline" href="#/candidates?tag={tag.id}">#{tag.name}</a>{/each}
      {#if person.can_edit}<button type="button" class="btn-quiet" onclick={() => (tagging = person?.tags.map((tag) => tag.name) ?? [])}>{person.tags.length ? 'Change tags' : 'Add tags'}</button>{/if}
    </div>
    {#if person.relationship_status === 'do_not_contact'}<p class="error mt-3 font-medium">Do not contact this person.</p>{/if}
  </header>

  <nav class="mb-6 flex gap-2" aria-label="Candidate">
    {#each [['profile', 'Profile', ''], ['history', 'Notes, calls and files', '/history']] as [key, label, path] (key)}
      <a href="#/candidate/{id}{path}" aria-current={(screen === 'history') === (key === 'history') ? 'page' : undefined} class="flex min-h-11 items-center border-b-3 border-transparent px-3 font-medium text-pine aria-[current=page]:border-pine">{label}</a>
    {/each}
  </nav>

  {#if screen === 'history'}<History candidate={id} editable={person.can_edit} oncontact={load} />
  {:else}
    {const one = $derived(person)}
    <div class="grid items-start gap-6 xl:grid-cols-[1fr_20rem]">
      <div class="min-w-0 space-y-6">
        {#if one.profile_summary}<section class="panel"><h2 class="mb-2">Summary</h2><p class="wrap-anywhere whitespace-pre-wrap">{one.profile_summary}</p></section>{/if}

        {#snippet jobs()}
          <ol class="rows">
            {#each one.positions as job (job.id)}
              <li class="py-4">
                <h3>{job.title}</h3>
                <p>{job.employer}{job.location ? `, ${job.location}` : ''}</p>
                <p class="hint">{period(job.start_date, job.end_date, job.is_current)}</p>
                {#if job.achievements}<p class="mt-2 wrap-anywhere whitespace-pre-wrap">{job.achievements}</p>{/if}
                {#if job.responsibilities}<details class="mt-2"><summary class="hint min-h-8">Responsibilities</summary><p class="wrap-anywhere whitespace-pre-wrap">{job.responsibilities}</p></details>{/if}
                {#if facts(job).length}<dl class="mt-2 flex flex-wrap gap-x-5 gap-y-1 text-[0.95rem]">{#each facts(job) as [label, value] (label)}<div><dt class="hint inline">{label}:</dt> <dd class="inline">{value}</dd></div>{/each}</dl>{/if}
                {@render tools(`${job.title} at ${job.employer}`, () => (form = { kind: 'job', row: job }), `/candidates/${id}/positions/${job.id}`)}
              </li>
            {:else}<li class="text-muted">No jobs yet.</li>{/each}
          </ol>
        {/snippet}
        {@render block('Career history', () => (form = { kind: 'job' }), jobs)}

        {#snippet schools()}
          <ul class="rows">
            {#each one.education as row (row.id)}
              <li class="py-4">
                <h3>{[row.degree, row.field_of_study].filter(Boolean).join(', ') || row.institution}</h3>
                {#if row.degree || row.field_of_study}<p>{row.institution ?? ''}</p>{/if}
                <p class="hint">{[row.is_certification ? 'Certification or license' : '', row.graduation_year].filter(Boolean).join(', ')}</p>
                {@render tools(row.degree ?? row.institution ?? 'entry', () => (form = { kind: 'school', row }), `/candidates/${id}/education/${row.id}`)}
              </li>
            {:else}<li class="text-muted">Nothing yet.</li>{/each}
          </ul>
        {/snippet}
        {@render block('Education and certifications', () => (form = { kind: 'school' }), schools)}

        <section class="panel">
          <h2 class="mb-3">Expertise</h2>
          <dl class="space-y-4">
            {#each groups(one) as [label, terms] (label)}<div><dt class="hint mb-1">{label}</dt><dd class="flex flex-wrap gap-2">{#each terms as term (term.id)}<span class="chip">{term.name}</span>{/each}</dd></div>{:else}<p class="text-muted">No industries, functions or skills yet. Add them with Edit profile.</p>{/each}
          </dl>
        </section>
      </div>

      <div class="min-w-0 space-y-6">
        <Share person={one} onchanged={(saved) => (person = saved)} />
        {#if one.slates.length}
          <section class="panel">
            <h2 class="mb-2">Slates</h2>
            <ul class="rows">{#each one.slates as row (row.slate_id)}<li class="py-2"><a class="link wrap-anywhere" href="#/slate/{row.slate_id}">{row.title}</a><p class="hint">{row.project}{row.is_closed ? ' (closed)' : ''}, {stage[row.stage].toLowerCase()}</p></li>{/each}</ul>
          </section>
        {/if}
        <section class="panel">
          <h2 class="mb-2">Contact</h2>
          <dl class="space-y-2">
            {#each one.contacts as row (row.kind + row.value)}
              <div><dt class="hint">{contact[row.kind]}</dt><dd class="wrap-anywhere">{#if link(row)}<a class="link" href={link(row)} target={row.value.startsWith('http') ? '_blank' : undefined} rel="noreferrer">{row.value.replace(/^https?:\/\/(www\.)?/, '')}</a>{:else}{row.value}{/if}</dd></div>
            {:else}<p class="text-muted">No contact details yet.</p>{/each}
            <div><dt class="hint">Last contact</dt><dd>{one.last_contact_on ? day(one.last_contact_on) : 'None logged'}</dd></div>
          </dl>
        </section>
        <section class="panel">
          <div class="flex min-h-11 items-center justify-between gap-3"><h2>Resumes</h2>{#if person?.can_edit}<a class="btn-quiet" href="#/new?for={id}" aria-label="Add a resume">Add</a>{/if}</div>
          <ul class="rows">
            {#each resumes as row, index (row.id)}
              <li class="py-2">
                <a class="link wrap-anywhere" href={documentFile(row.id)} target="_blank" rel="noreferrer">{row.filename}</a>
                <p class="hint">{row.document_date ? `From ${partial(row.document_date)}, uploaded` : 'Uploaded'} {day(row.uploaded_at)}{index === 0 && resumes.length > 1 ? ', newest' : ''}</p>
                {#if one.can_edit && can('archive')}<button type="button" class="link" aria-label="Remove {row.filename}" onclick={() => (asking = { resume: row.id, name: row.filename })}>Remove</button>{/if}
              </li>
            {:else}<li class="text-muted">No resume yet.</li>{/each}
          </ul>
        </section>
        <section class="panel">
          <h2 class="mb-2">Record</h2>
          <dl class="space-y-2">
            {#each [['Career status', one.career_status && career[one.career_status]], ['Would relocate', one.relocation && relocation[one.relocation]], ['Preferred location', one.preferred_location], ['Source', one.source], ['Added', `${day(one.created_at)}${one.creator ? ` by ${one.creator.name}` : ''}`], ['Last changed', day(one.updated_at)], ['Last checked', one.last_verified_at ? day(one.last_verified_at) : 'Never']] as [label, value] (label)}
              {#if value}<div><dt class="hint">{label}</dt><dd class="wrap-anywhere">{value}</dd></div>{/if}
            {/each}
          </dl>
          {#if one.merges.length}
            <h3 class="mt-4">Merged into this profile</h3>
            <ul class="rows">
              {#each one.merges as row (row.id)}
                <li class="py-2"><p>{row.name}</p><p class="hint">{day(row.merged_at)} by {row.merged_by}</p>{#if row.can_undo && one.is_mine && can('archive')}<button type="button" class="link" aria-label="Undo merging {row.name}" onclick={() => (asking = { merge: row.id, name: row.name })}>Undo</button>{/if}</li>
              {/each}
            </ul>
          {/if}
          <div class="mt-4 flex flex-col items-start gap-2">
            {#if person?.can_edit}<button type="button" class="btn-quiet" onclick={() => act('verify', 'Marked as checked today.')}>Mark as checked today</button>{/if}
            {#if one.is_mine || can('delete') || (one.can_edit && can('archive'))}<details><summary class="link">Archive, merge or delete</summary><div class="flex flex-col items-start gap-2 pt-1">
            {#if one.is_mine && can('archive')}<a class="btn-quiet" href="#/merge/{id}">Merge with another profile</a>{/if}
            {#if one.can_edit && can('archive')}<button type="button" class="btn-quiet" onclick={() => (one.archived_at ? void act('restore', 'Restored.') : (asking = 'archive'))}>{one.archived_at ? 'Restore from archive' : 'Archive'}</button>{/if}
            {#if one.is_mine || can('delete')}<button type="button" class="link text-alert!" onclick={() => (asking = 'erase')}>Delete permanently</button>{/if}
            </div></details>{/if}
          </div>
        </section>
      </div>
    </div>
  {/if}
{/if}

{#if form?.kind === 'job'}<PositionForm candidate={id} job={form.row} onsaved={(saved) => (person = saved)} onclose={() => (form = null)} />
{:else if form?.kind === 'school'}<EducationForm candidate={id} entry={form.row} onsaved={(saved) => (person = saved)} onclose={() => (form = null)} />{/if}
{#if asking === 'archive'}<Confirm title="Archive this candidate?" text="The record stays complete and still appears in searches. You can restore it at any time." action="Archive" onyes={yes} onclose={() => (asking = null)} />
{:else if asking === 'erase'}<Confirm title="Delete permanently?" text="This removes the profile, jobs, notes and history for good. Use it only when someone asks for their data to be deleted; otherwise archive." phrase={person?.display_name ?? ''} action="Delete permanently" onyes={yes} onclose={() => (asking = null)} />
{:else if asking && 'resume' in asking}<Confirm title="Remove this resume?" text="{asking.name} will be deleted for good. The details already on the profile stay." action="Remove" onyes={yes} onclose={() => (asking = null)} />
{:else if asking && 'merge' in asking}<Confirm title="Undo this merge?" text="{asking.name} becomes a separate profile again, with the notes, contact and resumes it brought. Anything you added since then stays here." action="Undo merge" onyes={yes} onclose={() => (asking = null)} />
{:else if asking}<Confirm title="Remove this entry?" text="{asking.name} will be removed from the profile. The history keeps a copy." action="Remove" onyes={yes} onclose={() => (asking = null)} />{/if}
{#if slating}<AddToSlate candidates={[id]} ondone={load} onclose={() => (slating = false)} />{/if}
{#if tagging}
  <Dialog title="Tags" onclose={() => (tagging = null)}>
    <form onsubmit={saveTags} class="space-y-5">
      <Words label="Tags" bind:values={tagging} suggestions={tagsInUse()} hint="As many as you like. The number shows how many candidates have a tag." />
      <button class="btn" disabled={busy}>Save tags</button>
    </form>
  </Dialog>
{/if}
