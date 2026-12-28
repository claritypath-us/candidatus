<script lang="ts">
  import { onMount } from 'svelte';
  import { api, message, type Schemas } from '../api';

  /** Signs in with Google. `problem` is the code of what went wrong last time. */
  const { problem }: { problem?: string | undefined } = $props();
  const PROBLEMS: Record<string, string> = {
    not_invited: 'This Google account has not been invited. Ask an administrator to add its address, or choose another account.',
    off: 'Your access is turned off. Ask an administrator.',
    address: 'Please use a Gmail or Google Workspace address.',
    cancelled: 'You did not finish signing in with Google.',
    not_set_up: 'Google sign-in is not set up yet.',
    failed: 'Google did not confirm this sign-in. Please try again.',
  };

  let ready = $state<boolean | null>(null);
  let trouble = $state('');
  let leaving = $state(false);
  onMount(async () => {
    try { ready = (await api.get<Schemas['SignInOptions']>('/auth/options')).google; }
    catch (error) { trouble = message(error); }
  });
</script>

<!-- The browser may bring this page back as it was when someone returns from Google. -->
<svelte:window onpageshow={() => (leaving = false)} />

<section class="panel mt-8 space-y-5">
  <h1>Sign in</h1>
  <p>CANDIDATUS is a private database where executive recruiters keep, search and share candidate profiles and resumes.</p>
  <p>Use the Google account that was invited to CANDIDATUS.</p>
  {#if problem}<p class="error" role="alert">{PROBLEMS[problem] ?? PROBLEMS['failed']}</p>{/if}
  {#if trouble}<p class="error" role="alert">{trouble}</p>{/if}
  {#if ready}
    <a class={['btn w-full', leaving && 'pointer-events-none opacity-60']} href="{import.meta.env.BASE_URL}api/v1/auth/google" onclick={() => (leaving = true)}>{leaving ? 'Opening Google…' : 'Sign in with Google'}</a>
  {:else if ready === false && problem !== 'not_set_up'}<p class="doubt">Google sign-in is not set up yet. Until then, use a sign-in link made on the server.</p>{/if}
  <p class="hint">Google tells us only your email address and account ID, to check your invitation and sign you in.</p>
  <p class="flex flex-wrap gap-x-6"><a class="link" href="{import.meta.env.BASE_URL}privacy.html">Privacy Policy</a><a class="link" href="{import.meta.env.BASE_URL}terms.html">Terms of Service</a></p>
</section>
