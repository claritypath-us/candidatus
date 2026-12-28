<script lang="ts">
  import { api, attachFiles, type Schemas } from '../api';
  import { moment } from '../format';
  import { app, attempt, can } from '../state.svelte';
  import Attach from './Attach.svelte';
  import Confirm from './Confirm.svelte';
  import Files from './Files.svelte';

  /** Notes and comments that stay with a slate, or with one candidate on it (`entry`). */
  interface Props { slate: string; entry?: string; about: string; notes: Schemas['SlateNoteOut'][]; editable: boolean; onchanged: () => Promise<unknown> }
  const { slate, entry, about, notes, editable, onchanged }: Props = $props();
  type Note = Schemas['SlateNoteOut'];

  let writing = $state(false);
  let editing = $state.raw<Note | null>(null);
  let removing = $state.raw<Note | null>(null);
  let content = $state('');
  let restricted = $state(false);
  let files = $state.raw<File[]>([]);
  let busy = $state(false);

  const start = (note: Note | null) => { editing = note; content = note?.content ?? ''; restricted = note?.visibility === 'restricted'; files = []; writing = true; };
  const save = async (event: SubmitEvent) => {
    event.preventDefault();
    busy = true;
    const body = { content, visibility: restricted ? 'restricted' : 'team' };
    let id = editing?.id;
    const saved = await attempt(async () => {
      if (id) await api.put(`/slate-notes/${id}`, body);
      else id = (await api.post<Schemas['Created']>(`/slates/${slate}/notes`, { ...body, entry_id: entry ?? null })).id;
    }, 'Note saved.');
    if (saved && id) {
      const note = id;
      writing = false;
      if (files.length) await attempt(() => attachFiles('slate_note_id', note, files));
      await attempt(onchanged);
    }
    busy = false;
  };
  const mine = (note: Note) => editable && (note.author.id === app.me?.id || app.me?.role === 'admin');
</script>

{#if notes.length}
  <ul class="rows">
    {#each notes as note (note.id)}
      <li class="py-3">
        <p class="hint">{note.author.name}, {moment(note.created_at)}{note.updated_at ? ' (edited)' : ''}{#if note.visibility === 'restricted'}{' '}<span class="chip">Restricted</span>{/if}</p>
        <p class="wrap-anywhere whitespace-pre-wrap">{note.content}</p>
        <Files files={note.files} editable={mine(note)} {onchanged} />
        {#if mine(note)}<div class="flex gap-5"><button type="button" class="link" onclick={() => start(note)}>Edit</button><button type="button" class="link" onclick={() => (removing = note)}>Delete</button></div>{/if}
      </li>
    {/each}
  </ul>
{/if}
{#if writing}
  <form onsubmit={save} class="mt-3 space-y-3">
    <label class="field"><span>{editing ? 'Edit note' : `Note about ${about}`}</span><textarea bind:value={content} required maxlength="20000"></textarea></label>
    {#if can('restricted_notes')}<label class="tick"><input type="checkbox" bind:checked={restricted} />Restricted: hide from researchers and read-only people</label>{/if}
    <Attach bind:files />
    <div class="flex gap-3"><button class="btn" disabled={busy}>{busy ? 'Saving…' : 'Save note'}</button><button type="button" class="btn-quiet" onclick={() => (writing = false)}>Cancel</button></div>
  </form>
{:else if editable}<button type="button" class="btn-quiet mt-2" aria-label="Add a note about {about}" onclick={() => start(null)}>Add a note or file</button>{/if}

{#if removing}
  {const note = $derived(removing)}
  <Confirm title="Delete this note?" text="Its files are deleted too. It cannot be brought back." action="Delete" onclose={() => (removing = null)}
    onyes={async () => { if (await attempt(async () => { await api.delete(`/slate-notes/${note.id}`); await onchanged(); }, 'Deleted.')) removing = null; }} />
{/if}
