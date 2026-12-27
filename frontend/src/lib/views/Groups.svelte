<script lang="ts">
  import { api, type Schemas } from '../api';
  import Confirm from '../parts/Confirm.svelte';
  import Dialog from '../parts/Dialog.svelte';
  import { app, attempt, loadLists } from '../state.svelte';

  /** Groups of people who share candidates with each other, such as a common pool. */
  type Group = Schemas['GroupOut'];
  let editing = $state<{ id?: string; name: string; member_ids: string[] } | null>(null);
  let removing = $state.raw<Group | null>(null);
  let busy = $state(false);

  /** Everyone who can sign in, and members whose access is off, so that saving never drops them unseen. */
  const people = $derived(app.people.filter((one) => one.is_active || editing?.member_ids.includes(one.id)));
  const names = (group: Group) => group.members.map((one) => one.name + (one.is_active ? '' : ' (access off)')).join(', ') || 'Nobody yet';

  const save = async (event: SubmitEvent) => {
    event.preventDefault();
    if (!editing) return;
    const { id, ...data } = editing;
    busy = true;
    if (await attempt(async () => { await (id ? api.put(`/groups/${id}`, data) : api.post('/groups', data)); await loadLists(); }, 'Group saved.')) editing = null;
    busy = false;
  };
  const remove = async (group: Group) => {
    if (await attempt(async () => { await api.delete(`/groups/${group.id}`); await loadLists(); }, `${group.name} is gone.`)) removing = null;
  };
</script>

<section class="panel">
  <div class="flex items-center justify-between gap-3"><h2>Groups</h2><button type="button" class="btn-quiet" onclick={() => (editing = { name: '', member_ids: [] })}>New group</button></div>
  <p class="hint">A group is a shared pool. Members can put their candidates in it, and open what others put there.</p>
  <ul class="rows">
    {#each app.groups as group (group.id)}
      <li class="flex flex-wrap items-center gap-3 py-4">
        <div class="mr-auto min-w-0"><p class="font-medium wrap-anywhere">{group.name}</p><p class="hint wrap-anywhere">{names(group)}</p></div>
        <button type="button" class="btn-quiet" aria-label="Change {group.name}" onclick={() => (editing = { id: group.id, name: group.name, member_ids: group.members.map((one) => one.id) })}>Change</button>
        <button type="button" class="btn-quiet" aria-label="Delete {group.name}" onclick={() => (removing = group)}>Delete</button>
      </li>
    {:else}<li class="py-4 text-muted">No groups yet.</li>{/each}
  </ul>
</section>

{#if editing}
  <Dialog title={editing.id ? 'Change this group' : 'New group'} onclose={() => (editing = null)}>
    <form onsubmit={save} class="space-y-5">
      <label class="field"><span>Name of the group</span><input bind:value={editing.name} required maxlength="100" autocomplete="off" placeholder="Common pool" /></label>
      <fieldset><legend class="font-medium">Members</legend>
        {#each people as one (one.id)}<label class="tick"><input type="checkbox" value={one.id} bind:group={editing.member_ids} />{one.name}{one.is_active ? '' : ' (access off)'}</label>{/each}
      </fieldset>
      <p class="hint">Someone you remove can no longer open what others put in this group. Being an administrator does not make you a member.</p>
      <button class="btn" disabled={busy}>Save</button>
    </form>
  </Dialog>
{/if}
{#if removing}
  {const group = $derived(removing)}
  <Confirm title="Delete {group.name}?" action="Delete the group" onyes={() => remove(group)} onclose={() => (removing = null)}
    text="No candidate is deleted. They stay with their owners, but members can no longer open each other's candidates through this group." />
{/if}
