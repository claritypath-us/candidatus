<script lang="ts">
  import { onMount } from 'svelte';
  import { api, type Schemas } from '../api';
  import { moment } from '../format';
  import { options, role, roleHint } from '../labels';
  import Choice from '../parts/Choice.svelte';
  import Dialog from '../parts/Dialog.svelte';
  import { app, attempt, loadLists } from '../state.svelte';

  /** Accounts, roles and password links. Administrators only. */
  type User = Schemas['UserOut'];
  let users = $state<User[]>([]);
  let adding = $state(false);
  let form = $state<Schemas['UserCreate']>({ name: '', email: '', role: 'recruiter' });
  let link = $state<{ name: string; url: string; expires: string } | null>(null);

  const load = async () => { users = await api.get<User[]>('/users'); await loadLists(); };
  onMount(() => attempt(load));

  const makeLink = async (user: User) => {
    const made = await api.post<Schemas['PasswordLinkOut']>(`/users/${user.id}/password-link`);
    link = { name: user.name, url: `${location.origin}${import.meta.env.BASE_URL}#/password/${made.token}`, expires: made.expires_at };
  };
  const add = async (event: SubmitEvent) => {
    event.preventDefault();
    const ok = await attempt(async () => { const user = await api.post<User>('/users', form); await load(); await makeLink(user); });
    if (ok) { adding = false; form = { name: '', email: '', role: 'recruiter' }; }
  };
  const update = async (user: User, data: Schemas['UserUpdate']) => {
    await attempt(() => api.patch(`/users/${user.id}`, data), 'Saved.');
    await attempt(load); // Shows the real state again if the change was refused.
  };
</script>

<section class="panel">
  <div class="flex items-center justify-between gap-3"><h2>People</h2><button type="button" class="btn-quiet" onclick={() => (adding = true)}>Add person</button></div>
  <ul class="rows">
    {#each users as user (user.id)}
      <li class="flex flex-wrap items-center gap-3 py-4">
        <div class="mr-auto min-w-0"><p class={['font-medium', (!user.is_active) && 'text-muted']}>{user.name}{user.id === app.me?.id ? ' (you)' : ''}</p><p class="hint wrap-anywhere">{user.email}{!user.is_active ? ', access off' : !user.has_password ? ', has not chosen a password yet' : ''}</p></div>
        {#if user.id !== app.me?.id}
          <select class="w-auto!" aria-label="Role for {user.name}" value={user.role} onchange={(event) => update(user, { role: event.currentTarget.value as User['role'] })}>{#each options(role) as [code, name] (code)}<option value={code}>{name}</option>{/each}</select>
          {#if user.is_active}<button type="button" class="btn-quiet" onclick={() => attempt(() => makeLink(user))}>New password link</button>{/if}
          <button type="button" class="btn-quiet" onclick={() => update(user, { is_active: !user.is_active })}>{user.is_active ? 'Turn access off' : 'Turn access on'}</button>
        {:else}<span class="chip">{role[user.role]}</span>{/if}
      </li>
    {/each}
  </ul>
</section>

{#if adding}
  <Dialog title="Add person" onclose={() => (adding = false)}>
    <form onsubmit={add} class="space-y-5">
      <label class="field"><span>Name</span><input bind:value={form.name} required maxlength="300" autocomplete="off" /></label>
      <label class="field"><span>Email</span><input type="email" bind:value={form.email} required maxlength="300" autocomplete="off" /></label>
      <Choice label="Role" labels={role} bind:value={form.role} />
      <p class="hint">{roleHint[form.role]}</p>
      <button class="btn">Add and create link</button>
    </form>
  </Dialog>
{/if}
{#if link}
  {const made = $derived(link)}
  <Dialog title="Password link for {made.name}" onclose={() => (link = null)}>
    <div class="space-y-4">
      <p>Send this link to {made.name} privately. It works once, until {moment(made.expires)}. It is not shown again.</p>
      <input readonly value={made.url} aria-label="Password link" onfocus={(event) => event.currentTarget.select()} />
      <button type="button" class="btn" onclick={() => attempt(() => navigator.clipboard.writeText(made.url), 'Link copied.')}>Copy link</button>
    </div>
  </Dialog>
{/if}
