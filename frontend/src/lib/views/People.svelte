<script lang="ts">
  import { onMount } from 'svelte';
  import { api, type Schemas } from '../api';
  import { options, role, roleHint } from '../labels';
  import Choice from '../parts/Choice.svelte';
  import Dialog from '../parts/Dialog.svelte';
  import { app, attempt, loadLists } from '../state.svelte';

  /** Who may sign in, their roles, and what happens to the candidates of someone who left. */
  type User = Schemas['UserOut'];
  let users = $state.raw<User[]>([]);
  let adding = $state(false);
  let form = $state<Schemas['UserCreate']>({ name: '', email: '', role: 'recruiter' });
  let leaver = $state.raw<User | null>(null);
  let receiver = $state('');
  let busy = $state(false);

  const load = async () => { users = await api.get<User[]>('/users'); await loadLists(); };
  onMount(() => attempt(load));

  const add = async (event: SubmitEvent) => {
    event.preventDefault();
    const { name } = form;
    if (await attempt(async () => { await api.post<User>('/users', form); await load(); }, `${name} can sign in now. CANDIDATUS sends no email, so let them know.`)) { adding = false; form = { name: '', email: '', role: 'recruiter' }; }
  };
  const update = async (user: User, data: Schemas['UserUpdate']) => {
    await attempt(() => api.patch(`/users/${user.id}`, data), 'Saved.');
    await attempt(load); // Shows the real state again if the change was refused.
  };
  const handOver = async (event: SubmitEvent) => {
    event.preventDefault();
    const from = leaver;
    if (!from) return;
    busy = true;
    if (await attempt(async () => { await api.post(`/users/${from.id}/hand-over`, { owner_id: receiver }); await load(); }, 'Handed over.')) { leaver = null; receiver = ''; }
    busy = false;
  };
  const amount = (user: User) => `${user.candidates.toLocaleString()} ${user.candidates === 1 ? 'candidate' : 'candidates'}${user.private_candidates ? `, ${user.private_candidates.toLocaleString()} private` : ''}`;
  const standing = (user: User) => [user.email, !user.is_active ? 'access off' : !user.has_signed_in ? 'has not used Google to sign in yet' : '', amount(user)].filter(Boolean).join(', ');
</script>

<section class="panel">
  <div class="flex items-center justify-between gap-3"><h2>People</h2><button type="button" class="btn-quiet" onclick={() => (adding = true)}>Invite someone</button></div>
  <p class="hint">Only these Google accounts can sign in.</p>
  <ul class="rows">
    {#each users as user (user.id)}
      <li class="flex flex-wrap items-center gap-3 py-4">
        <div class="mr-auto min-w-0"><p class={['font-medium', (!user.is_active) && 'text-muted']}>{user.name}{user.id === app.me?.id ? ' (you)' : ''}</p><p class="hint wrap-anywhere">{standing(user)}</p></div>
        {#if user.id !== app.me?.id}
          <select class="w-auto!" aria-label="Role for {user.name}" value={user.role} onchange={(event) => update(user, { role: event.currentTarget.value as User['role'] })}>{#each options(role) as [code, name] (code)}<option value={code}>{name}</option>{/each}</select>
          {#if !user.is_active && user.candidates}<button type="button" class="btn-quiet" onclick={() => (leaver = user)}>Hand over candidates</button>{/if}
          <button type="button" class="btn-quiet" onclick={() => update(user, { is_active: !user.is_active })}>{user.is_active ? 'Turn access off' : 'Turn access on'}</button>
        {:else}<span class="chip">{role[user.role]}</span>{/if}
      </li>
    {/each}
  </ul>
</section>

{#if adding}
  <Dialog title="Invite someone" onclose={() => (adding = false)}>
    <form onsubmit={add} class="space-y-5">
      <label class="field"><span>Name</span><input bind:value={form.name} required maxlength="300" autocomplete="off" /></label>
      <label class="field"><span>Gmail or Google Workspace address</span><input type="email" bind:value={form.email} required maxlength="300" autocomplete="off" /></label>
      <Choice label="Role" labels={role} bind:value={form.role} />
      <p class="hint">{roleHint[form.role]}</p>
      <button class="btn">Invite</button>
    </form>
  </Dialog>
{/if}
{#if leaver}
  {const from = $derived(leaver)}
  <Dialog title="Hand over the candidates of {from.name}" onclose={() => (leaver = null)}>
    <form onsubmit={handOver} class="space-y-5">
      <p>{amount(from)} will belong to the person you choose, who can then open the private ones. Every candidate's history records it.</p>
      <label class="field"><span>New owner</span><select bind:value={receiver} required><option value="">Choose…</option>{#each users.filter((one) => one.is_active && one.role !== 'read_only') as one (one.id)}<option value={one.id}>{one.name}</option>{/each}</select></label>
      <button class="btn" disabled={busy || !receiver}>Hand over</button>
    </form>
  </Dialog>
{/if}
