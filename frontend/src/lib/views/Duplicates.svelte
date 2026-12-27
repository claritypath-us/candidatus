<script lang="ts">
  import { untrack } from 'svelte';
  import { api, message, type Schemas } from '../api';
  import Pages from '../parts/Pages.svelte';
  import { app, attempt, can } from '../state.svelte';

  /** Pairs of profiles that may be one person. */
  let found = $state.raw<Schemas['DuplicatePage'] | null>(null);
  let page = $state(1);
  let problem = $state('');
  let working = $state(false);

  const load = async () => {
    try {
      found = await api.get<Schemas['DuplicatePage']>(`/duplicates?page=${page}`);
      problem = '';
      if (page > 1 && !found.items.length) page = 1;
    } catch (error) { problem = message(error); }
  };
  $effect(() => { void page; untrack(() => void load()); });

  const different = async (pair: Schemas['DuplicatePair']) => {
    working = true;
    if (await attempt(() => api.post('/duplicates/different', { first_id: pair.first.id, second_id: pair.second.id }), 'They will not be listed together again.')) await load();
    working = false;
  };
</script>

<a class="link" href="#/candidates">Back to candidates</a>
<h1>Possible duplicates</h1>
<p class="mt-1 mb-6 text-muted">Profiles with the same email, phone, LinkedIn address or name.</p>

{#if problem}<p class="error" role="alert">{problem}</p>{/if}
{#if found}
  <ul class="space-y-4">
    {#each found.items as pair (pair.first.id + pair.second.id)}
      <li class="panel flex flex-wrap items-center gap-x-8 gap-y-3">
        <span class="chip">{pair.reason}</span>
        {#each [pair.first, pair.second] as person (person.id)}
          <div class="min-w-0 flex-1 basis-56"><a class="font-medium wrap-anywhere underline underline-offset-3" href="#/candidate/{person.id}">{person.display_name}</a><p class="hint wrap-anywhere">{[person.current_title, person.current_employer].filter(Boolean).join(' at ') || 'No current job'}</p>{#if app.people.length > 1}<p class="hint">Owner: {person.owner}</p>{/if}</div>
        {/each}
        <div class="flex flex-wrap gap-3">
          {#if can('archive') && pair.can_merge}<a class="btn" href="#/merge/{pair.first.id}/{pair.second.id}" aria-label="Compare {pair.first.display_name} and {pair.second.display_name}">Compare and merge</a>{/if}
          <button type="button" class="btn-quiet" disabled={working} onclick={() => different(pair)}>Different people</button>
        </div>
      </li>
    {:else}<li class="panel text-muted">No duplicates found.</li>{/each}
  </ul>
  <Pages bind:page total={found.total} size={found.page_size} />
{:else if !problem}<p class="text-muted">Loading…</p>{/if}
