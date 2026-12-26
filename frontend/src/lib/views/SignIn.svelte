<script lang="ts">
  import { api, message, type Schemas } from '../api';
  import { enter } from '../state.svelte';

  let email = $state('');
  let password = $state('');
  let problem = $state('');
  let busy = $state(false);

  const submit = async (event: SubmitEvent) => {
    event.preventDefault();
    busy = true;
    problem = '';
    try { await enter(await api.post<Schemas['Me']>('/auth/sign-in', { email, password })); }
    catch (error) { problem = message(error); password = ''; }
    busy = false;
  };
</script>

<form class="panel mt-8 space-y-5" onsubmit={submit}>
  <h1>Sign in</h1>
  <label class="field"><span>Email</span><input type="email" bind:value={email} autocomplete="username" required /></label>
  <label class="field"><span>Password</span><input type="password" bind:value={password} autocomplete="current-password" required /></label>
  {#if problem}<p class="error" role="alert">{problem}</p>{/if}
  <button class="btn w-full" disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}</button>
  <p class="hint">Forgot your password? Ask an administrator for a new link.</p>
</form>
