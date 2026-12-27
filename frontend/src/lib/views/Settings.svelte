<script lang="ts">
  import { api, type Schemas } from '../api';
  import { app, attempt, can, myGroups } from '../state.svelte';
  import Ai from './Ai.svelte';
  import Groups from './Groups.svelte';
  import Lists from './Lists.svelte';
  import Organizations from './Organizations.svelte';
  import People from './People.svelte';

  /** Saves the choice at once. */
  const share = (wanted: string) => {
    const [level, group] = wanted.split(':');
    return attempt(async () => { app.me = await api.patch<Schemas['Me']>('/auth/me', { default_sharing: level, default_group_id: group ?? null }); }, 'Saved.');
  };
  const choices = $derived([...myGroups(), { id: '', name: 'Everyone here' }].flatMap((group) => [
    { value: ['view', group.id].filter(Boolean).join(':'), text: `${group.name}: can look` },
    { value: ['edit', group.id].filter(Boolean).join(':'), text: `${group.name}: can look and edit` },
  ]));
  /** The level, and the group if it is not for everyone, as one value of the select box. */
  const chosen = $derived.by(() => {
    const wanted = [app.me?.default_sharing, app.me?.default_group_id].filter(Boolean).join(':');
    return choices.some((one) => one.value === wanted) ? wanted : 'private'; // They may have left the group.
  });
</script>

<h1 class="mb-6">Settings</h1>
<div class="max-w-4xl space-y-6">
  {#if app.me && can('edit')}
    <section class="panel space-y-3">
      <h2>Your new candidates</h2>
      <label class="field max-w-sm"><span>Who can open them</span><select value={chosen} onchange={(event) => share(event.currentTarget.value)}><option value="private">Only me</option>{#each choices as { value, text } (value)}<option {value}>{text}</option>{/each}</select></label>
      <p class="hint">For candidates you add from now on. You can change this on each profile.</p>
    </section>
  {/if}
  {#if can('manage_users')}<People /><Groups />{/if}
  {#if can('manage_ai')}<Ai />{/if}
  {#if can('manage_lists')}<Organizations /><Lists />{/if}
</div>
