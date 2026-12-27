<script lang="ts">
  import { untrack } from 'svelte';
  import { api, message, type Schemas } from '../api';
  import Pages from '../parts/Pages.svelte';
  import { attempt } from '../state.svelte';

  /** Joins different names of one company or school, so that a search for one finds both. */
  type Organization = Schemas['OrganizationOut'];
  let kind = $state<Schemas['OrganizationKind']>('company');
  let text = $state('');
  let page = $state(1);
  let found = $state.raw<Schemas['OrganizationPage'] | null>(null);
  let joining = $state.raw<Organization | null>(null);
  let problem = $state('');
  let working = $state(false);

  const query = $derived(new URLSearchParams({ kind, page: String(page), ...(text.trim() ? { q: text.trim() } : {}) }).toString());
  const load = async () => {
    const wanted = query;
    try {
      const result = await api.get<Schemas['OrganizationPage']>(`/organizations?${wanted}`);
      if (wanted === query) { found = result; problem = ''; }
    } catch (error) { if (wanted === query) problem = message(error); }
  };
  $effect(() => { void query; const timer = setTimeout(() => void load(), untrack(() => found) ? 250 : 0); return () => clearTimeout(timer); });

  const act = async (path: string, body: object, done: string) => {
    working = true;
    if (await attempt(() => api.post(`/organizations/${path}`, body), done)) { joining = null; await load(); }
    working = false;
  };
  const join = (first: Organization, second: Organization) => act('join', { first_id: first.id, second_id: second.id }, 'Searches treat them as one now.');
  const people = (one: Organization) => `${one.candidates.toLocaleString()} ${one.candidates === 1 ? 'candidate' : 'candidates'}`;
</script>

<section class="panel space-y-5">
  <div><h2>Company and school names</h2><p class="hint">Join names that mean the same, such as IBM and International Business Machines. A search for one then finds both. Profiles keep their own wording.</p></div>
  <div class="flex flex-wrap gap-3">
    <div class="flex gap-2" role="group" aria-label="Kind of name">
      {#each [['company', 'Companies'], ['school', 'Schools']] as const as [key, name] (key)}<button type="button" class={['btn-quiet', kind === key && 'bg-mint!']} aria-pressed={kind === key} onclick={() => { kind = key; page = 1; joining = null; }}>{name}</button>{/each}
    </div>
    <input type="search" class="w-auto! min-w-48 flex-1" bind:value={() => text, (words) => { text = words; page = 1; }} aria-label="Find a name" placeholder="Find a name" maxlength="300" />
  </div>
  {#if joining}
    {const first = $derived(joining)}
    <p class="doubt flex flex-wrap items-center gap-x-4" role="status">Now find the other name of {first.names[0]} and choose “Same as this”. <button type="button" class="link" onclick={() => (joining = null)}>Cancel</button></p>
  {/if}
  {#if problem}<p class="error" role="alert">{problem}</p>{/if}
  {#if found}
    {#if found.alike.length && !text.trim() && !joining}
      <div><h3>Maybe the same</h3>
        <ul class="rows">
          {#each found.alike as pair (pair.first.id + pair.second.id)}
            <li class="flex flex-wrap items-center gap-3 py-2"><span class="mr-auto min-w-0 wrap-anywhere">{pair.first.names[0]} <span class="hint">and</span> {pair.second.names[0]}</span>
              <button type="button" class="btn-quiet" disabled={working} aria-label="Join {pair.first.names[0]} and {pair.second.names[0]}" onclick={() => join(pair.first, pair.second)}>Same</button>
              <button type="button" class="link" disabled={working} aria-label="{pair.first.names[0]} and {pair.second.names[0]} are different" onclick={() => act('different', { first_id: pair.first.id, second_id: pair.second.id }, 'They will not be suggested again.')}>Different</button></li>
          {/each}
        </ul>
      </div>
    {/if}
    <ul class="rows">
      {#each found.items as one (one.id)}
        <li class="flex flex-wrap items-center gap-x-4 py-2">
          <div class="mr-auto min-w-0"><p class="wrap-anywhere">{one.names[0]}</p><p class="hint wrap-anywhere">{people(one)}{one.names.length > 1 ? `, also written ${one.names.slice(1).join(', ')}` : ''}</p></div>
          {#if joining && joining.id !== one.id}{const first = $derived(joining)}<button type="button" class="btn-quiet" disabled={working} aria-label="{one.names[0]} is the same as {first.names[0]}" onclick={() => join(first, one)}>Same as this</button>
          {:else if !joining}
            <button type="button" class="link" aria-label="Join {one.names[0]} with another name" onclick={() => { joining = one; text = ''; page = 1; }}>Join</button>
            {#if one.distinct > 1}<button type="button" class="link" disabled={working} aria-label="Separate the names of {one.names[0]}" onclick={() => act(`${one.id}/separate`, {}, 'Every name stands for itself again.')}>Separate</button>{/if}
          {/if}
        </li>
      {:else}<li class="text-muted">{text.trim() ? 'No name matches.' : 'Names appear here once candidates have jobs or education.'}</li>{/each}
    </ul>
    <Pages bind:page total={found.total} size={found.page_size} />
  {:else if !problem}<p class="text-muted">Loading…</p>{/if}
</section>
