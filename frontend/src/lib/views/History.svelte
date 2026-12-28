<script lang="ts">
  import { onMount } from 'svelte';
  import { api, attachFiles, message, type Schemas } from '../api';
  import { day, moment, today } from '../format';
  import { direction, interaction, note as noteTypes, words } from '../labels';
  import Attach from '../parts/Attach.svelte';
  import Choice from '../parts/Choice.svelte';
  import Confirm from '../parts/Confirm.svelte';
  import Files from '../parts/Files.svelte';
  import { app, attempt, can } from '../state.svelte';
  import { buildTimeline, show, type Event } from '../timeline';

  /** Notes, logged contact and changes for one candidate. */
  interface Props { candidate: string; editable: boolean; oncontact: () => void }
  const { candidate, editable, oncontact }: Props = $props();

  const KINDS = [['', 'Everything'], ['note', 'Notes'], ['reference', 'References'], ['case_study', 'Case studies'], ['contact', 'Calls and contact'], ['files', 'With files'], ['change', 'Changes']] as const;
  /** What can be added, as one button each. References and case studies are notes of that kind. */
  const ADD = [['general', 'Note'], ['call', 'Phone call'], ['reference', 'Reference'], ['case_study', 'Case study'], ['meeting', 'Other contact']] as const;
  const newNote = (): Schemas['NoteIn'] => ({ note_type: 'general', visibility: 'team', content: '' });
  const newContact = (): Schemas['InteractionIn'] => ({ interaction_type: 'call', occurred_on: today(), direction: null, summary: '', outcome: '' });

  let history = $state.raw<Schemas['History'] | null>(null);
  let problem = $state('');
  let only = $state<(typeof KINDS)[number][0]>('');
  let adding = $state<(typeof ADD)[number][0]>('general');
  const writing = $derived<'note' | 'contact'>(adding === 'call' || adding === 'meeting' ? 'contact' : 'note');
  let files = $state.raw<File[]>([]);
  let form = $state(newNote());
  let contact = $state(newContact());
  let editing = $state<string | null>(null);
  let removing = $state<{ path: string; what: string } | null>(null);
  let busy = $state(false);

  const events = $derived(history ? buildTimeline(history).filter(matches) : []);
  function matches(event: Event): boolean {
    if (only === 'files') return (event.kind === 'note' && !!event.note.files.length) || (event.kind === 'contact' && !!event.contact.files.length);
    if (only === 'reference' || only === 'case_study') return event.kind === 'note' && event.note.note_type === only;
    return !only || event.kind === only;
  }
  /** Starts another entry. What was typed stays, unless it was a change to a saved note. */
  const choose = (kind: typeof adding) => {
    adding = kind;
    if (editing) { editing = null; form = newNote(); }
    if (kind === 'call' || kind === 'meeting') contact.interaction_type = kind;
    else form.note_type = kind;
  };
  const mine = (author: Schemas['Person']) => editable && (author.id === app.me?.id || app.me?.role === 'admin');

  const load = async () => {
    try { history = await api.get<Schemas['History']>(`/candidates/${candidate}/history`); }
    catch (error) { problem = message(error); }
  };
  onMount(load);

  const save = async (event: SubmitEvent) => {
    event.preventDefault();
    busy = true;
    const kind = writing;
    let id = editing;
    const saved = await attempt(async () => {
      if (kind === 'contact') id = (await api.post<Schemas['Created']>(`/candidates/${candidate}/interactions`, contact)).id;
      else if (id) await api.put(`/notes/${id}`, form);
      else id = (await api.post<Schemas['Created']>(`/candidates/${candidate}/notes`, form)).id;
    }, kind === 'note' ? 'Note saved.' : 'Contact logged.');
    if (saved && id) {
      const [entry, wanted] = [id, files];
      form = newNote();
      contact = newContact();
      editing = null;
      adding = 'general';
      files = [];
      if (wanted.length) await attempt(() => attachFiles(kind === 'note' ? 'note_id' : 'interaction_id', entry, wanted));
      if (kind === 'contact') oncontact();
    }
    await load();
    busy = false;
  };
  const edit = (note: Schemas['NoteOut']) => {
    adding = 'general';
    files = [];
    editing = note.id;
    form = { note_type: note.note_type, visibility: note.visibility, content: note.content };
    document.getElementById('write')?.scrollIntoView({ block: 'center' });
  };
</script>

{#if editable}
  <form id="write" onsubmit={save} class="panel mb-6 space-y-4">
    <div class="flex flex-wrap gap-2" role="group" aria-label="What to add">
      {#each ADD as [kind, name] (kind)}<button type="button" class={['btn-quiet', adding === kind && 'bg-mint!']} aria-pressed={adding === kind} onclick={() => choose(kind)}>{name}</button>{/each}
    </div>
    {#if writing === 'note'}
      <label class="field"><span>{editing ? 'Edit note' : 'Note'}</span><textarea bind:value={form.content} required maxlength="20000"></textarea></label>
      <div class="flex flex-wrap items-end gap-4">
        <div class="w-full sm:w-56"><Choice label="About" labels={noteTypes} bind:value={form.note_type} /></div>
        {#if can('restricted_notes')}
          <label class="tick"><input type="checkbox" disabled={form.note_type === 'confidential'} bind:checked={() => form.visibility === 'restricted' || form.note_type === 'confidential', (on) => (form.visibility = on ? 'restricted' : 'team')} />Restricted: hide from researchers and read-only people</label>
        {/if}
      </div>
    {:else}
      <div class="grid gap-4 sm:grid-cols-3">
        <Choice label="What happened" labels={interaction} bind:value={contact.interaction_type} />
        <label class="field"><span>Date</span><input type="date" bind:value={contact.occurred_on} max={today()} required /></label>
        <Choice label="Who started it" labels={direction} bind:value={contact.direction} empty="Not noted" />
      </div>
      <label class="field"><span>Summary</span><textarea bind:value={contact.summary} maxlength="20000"></textarea></label>
      <label class="field"><span>Outcome</span><input bind:value={contact.outcome} maxlength="300" /></label>
    {/if}
    <Attach bind:files />
    <div class="flex gap-3">
      <button class="btn" disabled={busy}>{writing === 'note' ? 'Save note' : 'Log contact'}</button>
      {#if editing && writing === 'note'}<button type="button" class="btn-quiet" onclick={() => { editing = null; form = newNote(); }}>Cancel</button>{/if}
    </div>
  </form>
{/if}

{#if problem}<p class="error" role="alert">{problem}</p>
{:else if !history}<p class="text-muted">Loading…</p>
{:else}
  <section class="panel">
    <div class="mb-2 flex flex-wrap items-center justify-between gap-3">
      <h2>History</h2>
      <select class="w-auto!" aria-label="Show" bind:value={only}>{#each KINDS as [kind, name] (kind)}<option value={kind}>{name}</option>{/each}</select>
    </div>
    <ol class="rows">
      {#each events as event (event.kind + event.id)}
        <li class="py-4">
          {#if event.kind === 'note'}
            {const note = $derived(event.note)}
            <div class="flex flex-wrap items-center gap-2"><span class="font-medium">{noteTypes[note.note_type]} note</span>{#if note.visibility === 'restricted'}<span class="chip">Restricted</span>{/if}<span class="hint">{note.author.name}, {moment(note.created_at)}{note.updated_at ? ` (edited ${moment(note.updated_at)})` : ''}</span></div>
            <p class="mt-1 wrap-anywhere whitespace-pre-wrap">{note.content}</p>
            <Files files={note.files} editable={mine(note.author)} onchanged={load} />
            {#if mine(note.author)}<div class="flex gap-5"><button type="button" class="link" onclick={() => edit(note)}>Edit</button><button type="button" class="link" onclick={() => (removing = { path: `/notes/${note.id}`, what: 'note' })}>Delete</button></div>{/if}
          {:else if event.kind === 'contact'}
            {const row = $derived(event.contact)}
            <div class="flex flex-wrap items-center gap-2"><span class="font-medium">{interaction[row.interaction_type]}</span>{#if row.direction}<span class="chip">{direction[row.direction]}</span>{/if}<span class="hint">{day(row.occurred_on)}, logged by {row.author.name}</span></div>
            {#if row.summary}<p class="mt-1 wrap-anywhere whitespace-pre-wrap">{row.summary}</p>{/if}
            {#if row.outcome}<p class="mt-1">Outcome: {row.outcome}</p>{/if}
            <Files files={row.files} editable={mine(row.author)} onchanged={load} />
            {#if mine(row.author)}<button type="button" class="link" onclick={() => (removing = { path: `/interactions/${row.id}`, what: 'contact entry' })}>Delete</button>{/if}
          {:else}
            {const change = $derived(event.change)}
            <p><span class="font-medium">{change.entity === 'candidate' ? 'Profile' : words(change.entity)} {change.action}</span> <span class="hint">{change.user ?? 'System'}, {moment(change.at)}</span></p>
            {#if Object.keys(change.changes).length}
              <details class="mt-1"><summary class="hint min-h-8">{Object.keys(change.changes).map(words).join(', ')}</summary>
                <dl class="mt-2 space-y-2">{#each Object.entries(change.changes) as [field, [before, after]] (field)}<div><dt class="hint">{words(field)}</dt><dd class="wrap-anywhere whitespace-pre-wrap">{#if change.action !== 'created' && change.action !== 'added'}<del class="text-muted">{show(before)}</del> → {/if}{show(after)}</dd></div>{/each}</dl>
              </details>
            {/if}
          {/if}
        </li>
      {:else}<li class="py-4 text-muted">Nothing here yet.</li>{/each}
    </ol>
  </section>
{/if}

{#if removing}
  <Confirm title="Delete this {removing.what}?" text="Its files are deleted too. It cannot be brought back." action="Delete" onclose={() => (removing = null)}
    onyes={async () => { const target = removing; if (target && (await attempt(() => api.delete(target.path), 'Deleted.'))) { if (target.path === `/notes/${editing}`) { editing = null; form = newNote(); } removing = null; await load(); oncontact(); } }} />
{/if}
