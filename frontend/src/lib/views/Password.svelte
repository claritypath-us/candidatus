<script lang="ts">
  import { api, message, type Schemas } from '../api';
  import { go } from '../route.svelte';
  import { enter, notify } from '../state.svelte';

  /** Chooses a password with a one-time link. */
  const { token }: { token: string } = $props();
  let password = $state('');
  let repeat = $state('');
  let problem = $state('');
  let busy = $state(false);

  const submit = async (event: SubmitEvent) => {
    event.preventDefault();
    if (password !== repeat) { problem = 'The two passwords are different.'; return; }
    busy = true;
    problem = '';
    try {
      await enter(await api.post<Schemas['Me']>('/auth/password-link', { token, new_password: password }));
      go('/');
      notify('Your password is set.');
    } catch (error) { problem = message(error); }
    busy = false;
  };
</script>

<form class="panel mt-8 space-y-5" onsubmit={submit}>
  <h1>Choose a password</h1>
  <label class="field"><span>New password</span><input type="password" bind:value={password} autocomplete="new-password" required /></label>
  <p class="hint">At least 12 characters. A few unrelated words work well.</p>
  <label class="field"><span>Repeat it</span><input type="password" bind:value={repeat} autocomplete="new-password" required /></label>
  {#if problem}<p class="error" role="alert">{problem}</p>{/if}
  <button class="btn w-full" disabled={busy}>Save and sign in</button>
</form>
