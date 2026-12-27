<script lang="ts">
  import { onMount } from 'svelte';
  import { api, type Schemas } from '../api';
  import { body, fill, write, type Filters } from '../filters';
  import Confirm from '../parts/Confirm.svelte';
  import Dialog from '../parts/Dialog.svelte';
  import { attempt } from '../state.svelte';

  /** Your saved searches, and a button to keep the current one. */
  interface Props { filters: Filters; onopen: (filters: Filters) => void }
  const { filters, onopen }: Props = $props();
  type Saved = Schemas['SavedSearchOut'];

  let searches = $state.raw<Saved[]>([]);
  let naming = $state(false);
  let name = $state('');
  let removing = $state.raw<Saved | null>(null);

  const current = $derived(write(filters).toString());
  const known = $derived(searches.some((row) => write(fill(row.filters)).toString() === current));
  const load = async () => { searches = await api.get<Saved[]>('/searches'); };
  onMount(() => attempt(load));

  const open = async (row: Saved) => {
    onopen(fill(row.filters));
    await attempt(async () => { await api.post(`/searches/${row.id}/opened`); await load(); });
  };
  const save = async (event: SubmitEvent) => {
    event.preventDefault();
    if (await attempt(async () => { await api.post('/searches', { name, filters: body(filters) }); await load(); }, 'Search saved.')) { naming = false; name = ''; }
  };
</script>

{#if searches.length || current}
  <div class="mb-5 flex flex-wrap items-center gap-2" role="group" aria-label="Saved searches">
    {#each searches as row (row.id)}
      <span class="chip pr-0! pl-0!"><button type="button" class="min-h-11 pl-4 hover:underline" onclick={() => open(row)}>{row.name}{#if row.new}{' '}<strong class="ml-1">{row.new.toLocaleString()} new</strong>{/if}</button><button type="button" class="grid size-11 place-items-center" aria-label="Delete the search {row.name}" onclick={() => (removing = row)}>×</button></span>
    {/each}
    {#if current && !known}<button type="button" class="link" onclick={() => (naming = true)}>Save this search</button>{/if}
  </div>
{/if}

{#if naming}
  <Dialog title="Save this search" onclose={() => (naming = false)}>
    <form onsubmit={save} class="space-y-5">
      <label class="field"><span>Name</span><input bind:value={name} required maxlength="300" autocomplete="off" /></label>
      <p class="hint">Only you see it. It shows how many candidates are new since you last opened it{filters.about ? ', except for searches by meaning' : ''}.</p>
      <button class="btn">Save</button>
    </form>
  </Dialog>
{/if}
{#if removing}
  {const row = $derived(removing)}
  <Confirm title="Delete “{row.name}”?" text="Only the saved search is deleted. No candidate is changed." action="Delete" onclose={() => (removing = null)} onyes={async () => { if (await attempt(async () => { await api.delete(`/searches/${row.id}`); await load(); }, 'Search deleted.')) removing = null; }} />
{/if}
