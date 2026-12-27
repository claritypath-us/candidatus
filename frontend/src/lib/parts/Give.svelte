<script lang="ts">
  import { app } from '../state.svelte';
  import Dialog from './Dialog.svelte';

  /** Asks who should own something from now on. `self` also offers the signed-in person. */
  interface Props { title: string; note: string; self?: boolean; onyes: (person: { id: string; name: string }) => Promise<unknown>; onclose: () => void }
  const { title, note, self = false, onyes, onclose }: Props = $props();
  let receiver = $state('');
  let busy = $state(false);
  const people = $derived(app.people.filter((one) => one.is_active && (self || one.id !== app.me?.id)));

  const give = async (event: SubmitEvent) => {
    event.preventDefault();
    const person = people.find((one) => one.id === receiver);
    if (!person) return;
    busy = true;
    await onyes(person);
    busy = false;
  };
</script>

<Dialog {title} {onclose}>
  <form onsubmit={give} class="space-y-5">
    <label class="field"><span>New owner</span><select bind:value={receiver} required><option value="">Choose…</option>{#each people as one (one.id)}<option value={one.id}>{one.name}{one.id === app.me?.id ? ' (you)' : ''}</option>{/each}</select></label>
    <p class="hint">{note}</p>
    <button class="btn" disabled={busy || !receiver}>{busy ? 'Giving…' : 'Give'}</button>
  </form>
</Dialog>
