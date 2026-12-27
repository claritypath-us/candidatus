<script lang="ts">
  import { api, type Schemas } from '../api';
  import { term as termNames } from '../labels';
  import Choice from '../parts/Choice.svelte';
  import Confirm from '../parts/Confirm.svelte';
  import { app, attempt, loadLists } from '../state.svelte';

  /** Edits the categories, skills and tags that everyone chooses from. */
  let kind = $state<Schemas['TermKind']>('industry');
  let name = $state('');
  let parent = $state('');
  let editing = $state<{ id: string; name: string } | null>(null);
  let removing = $state<Schemas['TagCount'] | null>(null);

  const entries = $derived(app.terms.filter((term) => term.kind === kind));
  const tops = $derived(entries.filter((term) => !term.parent_id));
  const ordered = $derived(tops.flatMap((top) => [top, ...entries.filter((term) => term.parent_id === top.id)]));
  $effect(() => { void kind; parent = ''; editing = null; });

  const run = (action: () => Promise<unknown>, done: string) => attempt(async () => { await action(); await loadLists(); }, done);
  const add = async (event: SubmitEvent) => {
    event.preventDefault();
    if (await run(() => api.post('/terms', { kind, name, parent_id: parent || null }), 'Added.')) name = '';
  };
  const rename = async (event: SubmitEvent) => {
    event.preventDefault();
    const entry = editing;
    if (entry && (await run(() => api.patch(`/terms/${entry.id}`, { name: entry.name }), 'Renamed.'))) editing = null;
  };
</script>

<section class="panel space-y-5">
  <h2>Lists</h2>
  <div class="max-w-xs"><Choice label="List" labels={termNames} bind:value={kind} /></div>
  <form class="flex flex-wrap items-end gap-3" onsubmit={add}>
    <label class="field min-w-48 flex-1"><span>New entry</span><input bind:value={name} required maxlength="300" /></label>
    {#if kind !== 'skill' && tops.length}<label class="field min-w-48"><span>Under</span><select bind:value={parent}><option value="">Top level</option>{#each tops as top (top.id)}<option value={top.id}>{top.name}</option>{/each}</select></label>{/if}
    <button class="btn">Add</button>
  </form>
  <ul class="rows max-h-96 overflow-y-auto">
    {#each ordered as term (term.id)}
      <li class={['flex flex-wrap items-center gap-x-5 py-1', (term.parent_id) && 'pl-6']}>
        {#if editing?.id === term.id}
          <form class="flex flex-1 flex-wrap gap-3 py-1" onsubmit={rename}><input class="min-w-40 flex-1" bind:value={editing.name} aria-label="New name for {term.name}" required maxlength="300" /><button class="btn">Save</button><button type="button" class="btn-quiet" onclick={() => (editing = null)}>Cancel</button></form>
        {:else}
          <span class={['mr-auto', (!term.is_active) && 'text-muted']}>{term.name}{term.is_active ? '' : ' (hidden)'}</span>
          <button type="button" class="link" aria-label="Rename {term.name}" onclick={() => (editing = { id: term.id, name: term.name })}>Rename</button>
          <button type="button" class="link" aria-label="{term.is_active ? 'Hide' : 'Show'} {term.name}" onclick={() => run(() => api.patch(`/terms/${term.id}`, { is_active: !term.is_active }), term.is_active ? 'Hidden from new choices.' : 'Shown again.')}>{term.is_active ? 'Hide' : 'Show'}</button>
        {/if}
      </li>
    {:else}<li class="text-muted">Nothing in this list yet.</li>{/each}
  </ul>
  <p class="hint">Hiding an entry keeps it on candidates who already have it.</p>
  {#if app.tags.length}
    <h3>Tags</h3>
    <ul class="flex max-h-96 flex-wrap gap-2 overflow-y-auto">{#each app.tags as tag (tag.id)}<li class="chip pr-0!">{tag.name} ({tag.candidates.toLocaleString()})<button type="button" class="grid size-11 place-items-center" aria-label="Delete tag {tag.name}" onclick={() => (removing = tag)}>×</button></li>{/each}</ul>
  {/if}
</section>

{#if removing}
  {const tag = $derived(removing)}
  <Confirm title="Delete the tag “{tag.name}”?" text="It will be removed from every candidate that has it." action="Delete tag" onclose={() => (removing = null)} onyes={async () => { if (await run(() => api.delete(`/tags/${tag.id}`), 'Tag deleted.')) removing = null; }} />
{/if}
