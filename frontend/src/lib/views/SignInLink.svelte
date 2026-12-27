<script lang="ts">
  import { api, message, type Schemas } from '../api';
  import { go } from '../route.svelte';
  import { enter } from '../state.svelte';

  /** Signs in with a one-time link that was made on the server. */
  const { token }: { token: string } = $props();
  let problem = $state('');
  let busy = $state(false);

  // Asking for a click keeps link previews from using the link up.
  const use = async () => {
    busy = true;
    problem = '';
    try { await enter(await api.post<Schemas['Me']>('/auth/link', { token })); go('/'); }
    catch (error) { problem = message(error); }
    busy = false;
  };
</script>

<section class="panel mt-8 space-y-5">
  <h1>Sign in with a link</h1>
  <p>This link signs you in once, without Google.</p>
  {#if problem}<p class="error" role="alert">{problem}</p>{/if}
  <button type="button" class="btn w-full" disabled={busy} onclick={use}>Sign in</button>
  {#if problem}<a class="link" href="#/">Go to the sign-in page</a>{/if}
</section>
