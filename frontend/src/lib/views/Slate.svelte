<script lang="ts">
  import { onMount } from 'svelte';
  import { api, attachFiles, message, type Schemas } from '../api';
  import { options, stage as stages } from '../labels';
  import Confirm from '../parts/Confirm.svelte';
  import Files from '../parts/Files.svelte';
  import OnSlates from '../parts/OnSlates.svelte';
  import SlateNotes from '../parts/SlateNotes.svelte';
  import { go } from '../route.svelte';
  import { attempt } from '../state.svelte';
  import PickCandidates from './PickCandidates.svelte';
  import SlateForm from './SlateForm.svelte';

  /** One position to fill: its description, the people considered, and notes that stay here. */
  interface Props { id: string }
  const { id }: Props = $props();
  type Entry = Schemas['SlateCandidateOut'];
  let slate = $state.raw<Schemas['SlateOut'] | null>(null);
  let problem = $state('');
  let open = $state<'edit' | 'add' | 'delete' | null>(null);
  let removing = $state.raw<Entry | null>(null);
  let only = $state<Schemas['Stage'] | ''>('');
  let sending = $state(false);

  const load = async () => { slate = await api.get<Schemas['SlateOut']>(`/slates/${id}`); };
  onMount(async () => { try { await load(); } catch (error) { problem = message(error); } });

  /** Runs a change whose answer is the whole slate. A failed one shows the real state again. */
  const change = async (action: () => Promise<Schemas['SlateOut']>, done: string) => {
    const ok = await attempt(async () => { slate = await action(); }, done);
    if (!ok) try { await load(); } catch { /* The message already says what went wrong. */ }
    return ok;
  };
  const attach = async (input: HTMLInputElement) => {
    const files = [...(input.files ?? [])];
    input.value = '';
    if (!files.length) return;
    sending = true;
    await attempt(() => attachFiles('slate_id', id, files), 'Files added.');
    await attempt(load);
    sending = false;
  };
  const job = (row: Entry) => [row.current_title, row.current_employer].filter(Boolean).join(' at ') || 'No current job';
</script>

{#if problem}<p class="error" role="alert">{problem}</p><a class="link" href="#/projects">Back to projects</a>
{:else if !slate}<p class="text-muted">Loading…</p>
{:else}
  {const one = $derived(slate)}
  {const used = $derived(options(stages).map(([code, name]) => ({ code, name, count: one.candidates.filter((row) => row.stage === code).length })).filter((row) => row.count))}
  {const shown = $derived(one.candidates.filter((row) => !only || row.stage === only))}
  <a class="link wrap-anywhere" href="#/project/{one.project_id}">{one.project}</a>
  <header class="mb-6 flex flex-wrap items-start justify-between gap-4">
    <div class="min-w-0"><h1 class="wrap-anywhere">{one.title}</h1>{#if one.role}<p class="wrap-anywhere text-muted">{one.role}</p>{/if}{#if one.is_closed}<span class="chip">Project closed</span>{/if}</div>
    {#if one.can_edit}<div class="flex flex-wrap gap-3"><button type="button" class="btn-quiet" onclick={() => (open = 'edit')}>Edit slate</button><button type="button" class="btn" onclick={() => (open = 'add')}>Add candidates</button></div>{/if}
  </header>

  <div class="grid items-start gap-6 xl:grid-cols-[1fr_24rem]">
    <section class="panel min-w-0" aria-label="Candidates on this slate">
      <div class="flex min-h-11 flex-wrap items-center justify-between gap-3">
        <h2>Candidates ({one.candidates.length})</h2>
        {#if used.length > 1}<select class="w-auto!" aria-label="Show stage" bind:value={only}><option value="">Every stage</option>{#each used as row (row.code)}<option value={row.code}>{row.name} ({row.count})</option>{/each}</select>{/if}
      </div>
      <ul class="rows">
        {#each shown as row (row.id)}
          <li class="py-4" aria-label={row.display_name}>
            <div class="flex flex-wrap items-start gap-x-4 gap-y-2">
              <div class="mr-auto min-w-0">
                <a class="font-medium underline underline-offset-3 wrap-anywhere" href="#/candidate/{row.candidate_id}">{row.display_name}</a> <OnSlates name={row.display_name} slates={row.elsewhere} other />
                <p class="wrap-anywhere">{job(row)}</p>
                {#if row.relationship_status === 'do_not_contact'}<p class="error font-medium">Do not contact this person.</p>{/if}
              </div>
              {#if one.can_edit}
                <select class="w-auto!" aria-label="Stage of {row.display_name}" value={row.stage} onchange={(event) => { const wanted = event.currentTarget.value; void change(() => api.patch(`/slate-candidates/${row.id}`, { stage: wanted }), 'Stage saved.'); }}>{#each options(stages) as [code, name] (code)}<option value={code}>{name}</option>{/each}</select>
                <button type="button" class="btn-quiet" aria-label="Take {row.display_name} off this slate" onclick={() => (removing = row)}>Remove</button>
              {:else}<span class="chip">{stages[row.stage]}</span>{/if}
            </div>
            {#if row.hidden_from}<p class="doubt">Private: {row.hidden_from} {row.hidden_from === 1 ? 'person' : 'people'} who can open this project cannot see this candidate. <button type="button" class="link" aria-label="Let them look at {row.display_name}" onclick={() => change(() => api.post(`/slate-candidates/${row.id}/share`), 'Shared with everyone this project is shared with.')}>Let them look at the whole profile</button></p>{/if}
            <details class="mt-1" open={row.notes.length > 0}><summary class="hint min-h-8">Notes and files for this slate{row.notes.length ? ` (${row.notes.length})` : ''}</summary><SlateNotes slate={id} entry={row.id} about={row.display_name} notes={row.notes} editable={one.can_edit} onchanged={load} /></details>
          </li>
        {:else}<li class="py-4 text-muted">{only ? 'Nobody is at this stage.' : 'Nobody is on this slate yet.'}</li>{/each}
      </ul>
    </section>

    <div class="min-w-0 space-y-6">
      <section class="panel">
        <h2 class="mb-2">Job description</h2>
        {#if one.job_description}<p class="wrap-anywhere whitespace-pre-wrap">{one.job_description}</p>{:else if !one.files.length}<p class="text-muted">Nothing yet. Write it with Edit slate, or add a file.</p>{/if}
        <Files files={one.files} editable={one.can_edit} onchanged={load} />
        {#if one.can_edit}<label class={['btn-quiet mt-3 focus-within:outline-3 focus-within:outline-offset-2 focus-within:outline-sage', sending && 'opacity-45']}>{sending ? 'Adding…' : 'Add files'}<input type="file" multiple class="sr-only!" disabled={sending} onchange={(event) => attach(event.currentTarget)} /></label>{/if}
      </section>
      <section class="panel"><h2 class="mb-2">Notes and comments</h2><SlateNotes slate={id} about="this slate" notes={one.notes} editable={one.can_edit} onchanged={load} /></section>
      {#if one.can_edit}<button type="button" class="link text-alert!" onclick={() => (open = 'delete')}>Delete slate</button>{/if}
    </div>
  </div>

  {#if open === 'edit'}<SlateForm slate={one} onclose={() => (open = null)} onsaved={() => { open = null; void attempt(load); }} />
  {:else if open === 'add'}<PickCandidates slate={id} on={one.candidates.map((row) => row.candidate_id)} onadded={load} onclose={() => (open = null)} />
  {:else if open === 'delete'}<Confirm title="Delete this slate?" text="Everything on it, with all notes and files, is deleted for good. The candidates themselves stay." action="Delete slate" onclose={() => (open = null)}
    onyes={async () => { if (await attempt(() => api.delete(`/slates/${id}`), 'Slate deleted.')) go(`/project/${one.project_id}`); }} />{/if}
  {#if removing}
    {const row = $derived(removing)}
    <Confirm title="Take {row.display_name} off this slate?" text="Every note and file about them on this slate is deleted. Their profile and other slates stay as they are." action="Remove" onclose={() => (removing = null)}
      onyes={async () => { if (await change(() => api.delete(`/slate-candidates/${row.id}`), 'Removed from the slate.')) removing = null; }} />
  {/if}
{/if}
