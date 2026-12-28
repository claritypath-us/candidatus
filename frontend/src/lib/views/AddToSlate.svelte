<script lang="ts">
  import { api, message, type Schemas } from '../api';
  import Dialog from '../parts/Dialog.svelte';
  import { attempt, notify } from '../state.svelte';

  /** Puts chosen candidates on a slate of an open project. */
  interface Props { candidates: string[]; ondone: () => void; onclose: () => void }
  const { candidates, ondone, onclose }: Props = $props();
  const load = api.get<Schemas['ProjectRow'][]>('/projects').then((rows) => rows.filter((row) => row.can_edit && !row.closed_at && row.slates.length));
  let slate = $state('');
  let busy = $state(false);

  const add = async (event: SubmitEvent) => {
    event.preventDefault();
    busy = true;
    let added = 0;
    if (await attempt(async () => { added = (await api.post<Schemas['Changed']>(`/slates/${slate}/candidates`, { candidate_ids: candidates })).candidates; })) {
      onclose();
      ondone();
      notify(added ? `Added ${added.toLocaleString()} to the slate.` : 'Already on that slate.');
    }
    busy = false;
  };
</script>

<Dialog title="Add to a slate" {onclose}>
  {#await load}<p class="text-muted">Loading…</p>
  {:then projects}
    {#if projects.length}
      <form onsubmit={add} class="space-y-5">
        <label class="field"><span>Slate</span><select bind:value={slate} required><option value="">Choose…</option>{#each projects as project (project.id)}<optgroup label={project.name}>{#each project.slates as one (one.id)}<option value={one.id}>{one.title}</option>{/each}</optgroup>{/each}</select></label>
        <button class="btn" disabled={busy || !slate}>{busy ? 'Adding…' : 'Add'}</button>
      </form>
    {:else}<p>There is no slate yet. Create a project, then add a slate for each position.</p><a class="btn mt-4" href="#/projects">Go to projects</a>{/if}
  {:catch error}<p class="error" role="alert">{message(error)}</p>{/await}
</Dialog>
