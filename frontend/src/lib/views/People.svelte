<script lang="ts">
  import { onMount } from 'svelte';
  import { api, type Schemas } from '../api';
  import { options, role, roleHint } from '../labels';
  import Choice from '../parts/Choice.svelte';
  import Confirm from '../parts/Confirm.svelte';
  import Dialog from '../parts/Dialog.svelte';
  import { app, attempt, loadLists } from '../state.svelte';

  /** Who may sign in, and their roles. What someone who left owned waits in the holding area. */
  type User = Schemas['UserOut'];
  let users = $state.raw<User[]>([]);
  let adding = $state(false);
  let form = $state<Schemas['UserCreate']>({ name: '', email: '', role: 'recruiter' });
  let leaver = $state.raw<User | null>(null);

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
  const turnOff = async (user: User) => {
    if (await attempt(async () => { await api.patch(`/users/${user.id}`, { is_active: false }); await load(); }, `${user.name} can no longer sign in.`)) leaver = null;
  };
  const amount = (user: User) => `${user.candidates.toLocaleString()} ${user.candidates === 1 ? 'candidate' : 'candidates'}${user.private_candidates ? `, ${user.private_candidates.toLocaleString()} private` : ''}`;
  const standing = (user: User) => [user.email, !user.is_active ? 'access off' : !user.has_signed_in ? 'has not used Google to sign in yet' : '', amount(user)].filter(Boolean).join(', ');
</script>

<section class="panel">
  <div class="flex items-center justify-between gap-3"><h2>People</h2><button type="button" class="btn-quiet" onclick={() => (adding = true)}>Invite someone</button></div>
  <p class="hint">Only these Google accounts can sign in. What people who left still own is in the <a class="link" href="#/holding">holding area</a>.</p>
  <ul class="rows">
    {#each users as user (user.id)}
      <li class="flex flex-wrap items-center gap-3 py-4">
        <div class="mr-auto min-w-0"><p class={['font-medium', (!user.is_active) && 'text-muted']}>{user.name}{user.id === app.me?.id ? ' (you)' : ''}</p><p class="hint wrap-anywhere">{standing(user)}</p></div>
        {#if user.id !== app.me?.id}
          <select class="w-auto!" aria-label="Role for {user.name}" value={user.role} onchange={(event) => update(user, { role: event.currentTarget.value as User['role'] })}>{#each options(role) as [code, name] (code)}<option value={code}>{name}</option>{/each}</select>
          <button type="button" class="btn-quiet" onclick={() => user.is_active ? (leaver = user) : update(user, { is_active: true })}>{user.is_active ? 'Turn access off' : 'Turn access on'}</button>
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
  {const user = $derived(leaver)}
  <Confirm title="Turn off {user.name}'s access?" action="Turn access off" onyes={() => turnOff(user)} onclose={() => (leaver = null)}
    text="{user.name} is signed out at once. Everything they own ({amount(user)}) moves to the holding area, where only administrators can open it, even what was shared before. Turning access on again gives it back." />
{/if}
