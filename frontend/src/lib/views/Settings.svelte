<script lang="ts">
  import { api, type Schemas } from '../api';
  import { attempt, can } from '../state.svelte';
  import Ai from './Ai.svelte';
  import Lists from './Lists.svelte';
  import People from './People.svelte';

  let current = $state('');
  let password = $state('');
  let repeat = $state('');

  const change = async (event: SubmitEvent) => {
    event.preventDefault();
    const ok = await attempt(async () => {
      if (password !== repeat) throw new Error('The two new passwords are different.');
      await api.post<Schemas['Me']>('/auth/password', { current_password: current, new_password: password });
    }, 'Password changed. Your other devices were signed out.');
    if (ok) current = password = repeat = '';
  };
</script>

<h1 class="mb-6">Settings</h1>
<div class="max-w-4xl space-y-6">
  {#if can('manage_users')}<People />{/if}
  {#if can('manage_ai')}<Ai />{/if}
  {#if can('manage_lists')}<Lists />{/if}
  <form class="panel space-y-5" onsubmit={change}>
    <h2>Your password</h2>
    <div class="grid gap-5 sm:grid-cols-3">
      <label class="field"><span>Current</span><input type="password" bind:value={current} autocomplete="current-password" required /></label>
      <label class="field"><span>New, at least 12 characters</span><input type="password" bind:value={password} autocomplete="new-password" required /></label>
      <label class="field"><span>Repeat the new one</span><input type="password" bind:value={repeat} autocomplete="new-password" required /></label>
    </div>
    <button class="btn">Change password</button>
  </form>
</div>
