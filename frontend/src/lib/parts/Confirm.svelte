<script lang="ts">
  import Dialog from './Dialog.svelte';

  /** Asks before something that cannot easily be undone. `phrase` must be typed when given. */
  interface Props { title: string; text: string; action: string; phrase?: string; onyes: () => Promise<unknown>; onclose: () => void }
  const { title, text, action, phrase, onyes, onclose }: Props = $props();
  let typed = $state('');
  let busy = $state(false);

  const yes = async (event: SubmitEvent) => {
    event.preventDefault();
    busy = true;
    await onyes();
    busy = false;
  };
</script>

<Dialog {title} {onclose}>
  <form onsubmit={yes} class="space-y-5">
    <p>{text}</p>
    {#if phrase}<label class="field"><span>Type “{phrase}” to confirm</span><input bind:value={typed} autocomplete="off" /></label>{/if}
    <div class="flex flex-wrap gap-3">
      <button class="btn" disabled={busy || (!!phrase && typed.trim() !== phrase)}>{action}</button>
      <button type="button" class="btn-quiet" onclick={onclose}>Cancel</button>
    </div>
  </form>
</Dialog>
