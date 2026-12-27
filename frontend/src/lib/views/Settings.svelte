<script lang="ts">
  import { api, type Schemas } from '../api';
  import { sharing } from '../labels';
  import Choice from '../parts/Choice.svelte';
  import { app, attempt, can } from '../state.svelte';
  import Ai from './Ai.svelte';
  import Lists from './Lists.svelte';
  import Organizations from './Organizations.svelte';
  import People from './People.svelte';

  /** Saves the choice at once. */
  const share = (wanted: Schemas['Sharing'] | null | undefined) =>
    attempt(async () => { app.me = await api.patch<Schemas['Me']>('/auth/me', { default_sharing: wanted }); }, 'Saved.');
</script>

<h1 class="mb-6">Settings</h1>
<div class="max-w-4xl space-y-6">
  {#if app.me && can('edit')}
    <section class="panel space-y-3">
      <h2>Your new candidates</h2>
      <div class="max-w-sm"><Choice label="Who can open them" labels={sharing} bind:value={() => app.me?.default_sharing, (wanted) => void share(wanted)} /></div>
      <p class="hint">For candidates you add from now on. You can change this on each profile.</p>
    </section>
  {/if}
  {#if can('manage_users')}<People />{/if}
  {#if can('manage_ai')}<Ai />{/if}
  {#if can('manage_lists')}<Organizations /><Lists />{/if}
</div>
