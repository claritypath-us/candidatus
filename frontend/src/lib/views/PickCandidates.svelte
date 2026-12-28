<script lang="ts">
  import { api, message, type Schemas } from '../api';
  import Dialog from '../parts/Dialog.svelte';
  import { attempt, notify } from '../state.svelte';

  /** Finds candidates and puts them on a slate. */
  interface Props { slate: string; on: string[]; onadded: () => Promise<unknown>; onclose: () => void }
  const { slate, on, onadded, onclose }: Props = $props();
  let words = $state('');
  let picked = $state<string[]>([]);
  let found = $state.raw<Schemas['CandidatePage'] | null>(null);
  let problem = $state('');
  let busy = $state(false);

  $effect(() => {
    const wanted = words;
    let stale = false;
    const timer = setTimeout(async () => {
      try {
        const page = await api.get<Schemas['CandidatePage']>(`/candidates?${new URLSearchParams({ hide_archived: 'true', ...(wanted.trim() ? { q: wanted } : {}) })}`);
        if (!stale) { found = page; problem = ''; }
      } catch (error) { if (!stale) problem = message(error); }
    }, wanted ? 250 : 0);
    return () => { stale = true; clearTimeout(timer); };
  });
  const add = async (event: SubmitEvent) => {
    event.preventDefault();
    if (!picked.length) return;
    busy = true;
    if (await attempt(async () => { await api.post(`/slates/${slate}/candidates`, { candidate_ids: picked }); await onadded(); })) { onclose(); notify('Added to the slate.'); }
    busy = false;
  };
</script>

<Dialog title="Add candidates" {onclose}>
  <form onsubmit={add} class="space-y-4">
    <input type="search" bind:value={words} aria-label="Find candidates" placeholder="Search names, titles, employers, skills…" onkeydown={(event) => { if (event.key === 'Enter') event.preventDefault(); }} />
    {#if problem}<p class="error" role="alert">{problem}</p>{/if}
    <ul class="rows max-h-[45dvh] overflow-y-auto">
      {#each found?.items ?? [] as row (row.id)}
        {const there = $derived(on.includes(row.id))}
        <li><label class="tick py-2"><input type="checkbox" value={row.id} disabled={there} checked={there || picked.includes(row.id)} onchange={(event) => (picked = event.currentTarget.checked ? [...picked, row.id] : picked.filter((id) => id !== row.id))} /><span class="min-w-0"><span class="font-medium">{row.display_name}</span>{#if row.relationship_status === 'do_not_contact'}{' '}<span class="error">Do not contact</span>{/if}<span class="hint block wrap-anywhere">{there ? 'Already on this slate' : [row.current_title, row.current_employer].filter(Boolean).join(' at ') || 'No current job'}</span></span></label></li>
      {:else}<li class="py-3 text-muted">{found ? 'Nobody matches.' : 'Loading…'}</li>{/each}
    </ul>
    {#if found && found.total > found.items.length}<p class="hint">Showing {found.items.length} of {found.total.toLocaleString()}. Search to narrow this down.</p>{/if}
    <button class="btn" disabled={busy || !picked.length}>{busy ? 'Adding…' : picked.length ? `Add ${picked.length} to slate` : 'Add to slate'}</button>
  </form>
</Dialog>
