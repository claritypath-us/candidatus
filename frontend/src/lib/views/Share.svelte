<script lang="ts">
  import { api, type Schemas } from '../api';
  import { options, sharing } from '../labels';
  import Confirm from '../parts/Confirm.svelte';
  import Dialog from '../parts/Dialog.svelte';
  import { go } from '../route.svelte';
  import { app, attempt } from '../state.svelte';

  /** Who owns a profile and who else may open it. Only the owner can change either. */
  interface Props { person: Schemas['CandidateOut']; onchanged: (person: Schemas['CandidateOut']) => void }
  const { person, onchanged }: Props = $props();
  type Sharing = Schemas['Sharing'];

  let asking = $state<Sharing | null>(null);
  let giving = $state(false);
  let receiver = $state('');
  let busy = $state(false);

  const others = $derived(app.people.filter((one) => one.is_active && one.id !== app.me?.id));
  const reload = async () => onchanged(await api.get<Schemas['CandidateOut']>(`/candidates/${person.id}`));

  const save = async (wanted: Sharing) => {
    const done = wanted === 'private' ? 'Only you can open this profile now.' : wanted === 'view' ? 'Everyone here can look at this profile now.' : 'Everyone here can look at and edit this profile now.';
    const ok = await attempt(async () => { await api.put(`/candidates/${person.id}/sharing`, { sharing: wanted }); await reload(); }, done);
    if (ok) asking = null;
  };
  /** Opening a private profile to everyone is asked about first; anything else happens at once. */
  const choose = (event: Event & { currentTarget: HTMLSelectElement }) => {
    const wanted = event.currentTarget.value as Sharing;
    if (person.sharing === 'private') { event.currentTarget.value = person.sharing; asking = wanted; }
    else void save(wanted);
  };
  const give = async (event: SubmitEvent) => {
    event.preventDefault();
    busy = true;
    const name = others.find((one) => one.id === receiver)?.name ?? 'them';
    if (await attempt(() => api.put(`/candidates/${person.id}/owner`, { owner_id: receiver }), `${name} owns ${person.display_name} now.`)) {
      giving = false;
      if (person.sharing === 'private') go('/candidates');
      else await attempt(reload);
    }
    busy = false;
  };
</script>

<section class="panel">
  <h2 class="mb-2">Who can open this</h2>
  {#if person.is_mine}
    <select aria-label="Who can open this" value={person.sharing} onchange={choose}>{#each options(sharing) as [code, name] (code)}<option value={code}>{name}</option>{/each}</select>
    <p class="hint mt-2">You own this candidate.</p>
    {#if others.length}<button type="button" class="link" onclick={() => (giving = true)}>Give to someone else</button>{/if}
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
  <Dialog title="Give {person.display_name} to someone else" onclose={() => (giving = false)}>
    <form onsubmit={give} class="space-y-5">
      <label class="field"><span>New owner</span><select bind:value={receiver} required><option value="">Choose…</option>{#each others as one (one.id)}<option value={one.id}>{one.name}</option>{/each}</select></label>
      <p class="hint">{person.sharing === 'private' ? 'This profile is private, so you will not be able to open it any more.' : 'They decide from then on who can open it.'}</p>
      <button class="btn" disabled={busy || !receiver}>Give</button>
    </form>
  </Dialog>
{/if}
