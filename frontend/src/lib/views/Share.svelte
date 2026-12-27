<script lang="ts">
  import { api, type Schemas } from '../api';
  import { access, options } from '../labels';
  import Confirm from '../parts/Confirm.svelte';
  import Give from '../parts/Give.svelte';
  import { go } from '../route.svelte';
  import { app, attempt, myGroups } from '../state.svelte';

  /** Who owns a profile and who else may open it. Only the owner can change either. */
  interface Props { person: Schemas['CandidateOut']; onchanged: (person: Schemas['CandidateOut']) => void }
  const { person, onchanged }: Props = $props();
  type Sharing = Schemas['Sharing'];

  let asking = $state<Sharing | null>(null);
  let giving = $state(false);

  const others = $derived(app.people.some((one) => one.is_active && one.id !== app.me?.id));
  const isPrivate = $derived(person.sharing === 'private' && !person.shares.length);
  /** The owner's groups, and any group they have left that can still open this. */
  const groups = $derived([
    ...myGroups().map((group) => ({ id: group.id, name: group.name, left: false })),
    ...person.shares.filter((row) => !myGroups().some((group) => group.id === row.group_id)).map((row) => ({ id: row.group_id, name: row.name, left: true })),
  ]);
  const level = (id: string): Sharing => person.shares.find((row) => row.group_id === id)?.access ?? 'private';
  const reload = async () => onchanged(await api.get<Schemas['CandidateOut']>(`/candidates/${person.id}`));

  const save = async (wanted: Sharing, group?: { id: string; name: string }) => {
    const who = group?.name ?? 'Everyone here';
    const done = wanted === 'private' ? `${who} can no longer open this profile this way.` : wanted === 'view' ? `${who} can look at this profile now.` : `${who} can look at and edit this profile now.`;
    if (await attempt(async () => { await api.put(`/candidates/${person.id}/sharing`, { sharing: wanted, group_id: group?.id ?? null }); await reload(); }, done)) asking = null;
    else await attempt(reload); // Shows the real state again.
  };
  /** Opening a profile to everyone is asked about first; anything else happens at once. */
  const choose = (event: Event & { currentTarget: HTMLSelectElement }) => {
    const wanted = event.currentTarget.value as Sharing;
    if (person.sharing === 'private') { event.currentTarget.value = person.sharing; asking = wanted; }
    else void save(wanted);
  };
  const give = async (to: { id: string; name: string }) => {
    if (await attempt(() => api.put(`/candidates/${person.id}/owner`, { owner_id: to.id }), `${to.name} owns ${person.display_name} now.`)) {
      giving = false;
      // Whoever gave it away may not be able to open it any more.
      try { await reload(); } catch { go('/candidates'); }
    }
  };
</script>

<section class="panel">
  <h2 class="mb-2">Who can open this</h2>
  {#if person.is_mine}
    <p class="hint mb-3">You own this candidate{isPrivate ? ', and only you can open it' : ''}.</p>
    <div class="space-y-3">
      {#each groups as group (group.id)}
        <label class="field"><span>{group.name}{group.left ? ' (you left this group)' : ''}</span><select value={level(group.id)} onchange={(event) => save(event.currentTarget.value as Sharing, group)}>{#each options(access) as [code, name] (code)}<option value={code} disabled={group.left && code !== 'private' && code !== level(group.id)}>{name}</option>{/each}</select></label>
      {/each}
      <label class="field"><span>Everyone here</span><select value={person.sharing} onchange={choose}>{#each options(access) as [code, name] (code)}<option value={code}>{name}</option>{/each}</select></label>
    </div>
    {#if others}<button type="button" class="link mt-2" onclick={() => (giving = true)}>Give to someone else</button>{/if}
  {:else if person.is_held}
    <p>In the holding area</p>
    <p class="hint">{person.owner.name}, who owns this candidate, has left. Only administrators can open it until it gets a new owner.</p>
    <button type="button" class="link mt-2" onclick={() => (giving = true)}>Give to someone</button>
  {:else}
    <p>Shared by {person.owner.name}</p>
    <p class="hint">{person.can_edit ? 'You can look and edit.' : 'You can look, but not edit.'}</p>
  {/if}
</section>

{#if asking}
  {const wanted = $derived(asking)}
  <Confirm title="Share with everyone here?" action="Share" onyes={() => save(wanted)} onclose={() => (asking = null)}
    text="Everyone who can sign in will see the whole profile{wanted === 'edit' ? ' and can change it' : ''}: contact details, notes, history and resumes. Restricted notes stay hidden from researchers and read-only people." />
{/if}
{#if giving}
  <Give title="Give {person.display_name} to someone{person.is_held ? '' : ' else'}" self={person.is_held} onyes={give} onclose={() => (giving = false)}
    note={isPrivate && person.is_mine ? 'Only you can open this profile now, so you will not be able to open it any more.' : 'They decide from then on who can open it. Groups it is shared with keep their access until then.'} />
{/if}
