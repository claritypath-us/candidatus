<script lang="ts">
  import { untrack, type Snippet } from 'svelte';
  import { app } from '../state.svelte';

  /** A pop-up that closes with Escape or its Close button. */
  interface Props { title: string; onclose: () => void; children: Snippet }
  const { title, onclose, children }: Props = $props();

  /** Opens as a modal, so the keyboard stays inside. */
  const open = (node: HTMLDialogElement) => {
    node.showModal();
    untrack(() => { app.dialogs += 1; app.notice = null; });
    return () => { app.dialogs -= 1; if (app.notice?.bad) app.notice = null; };
  };
</script>

<dialog {@attach open} aria-label={title} oncancel={(event) => { event.preventDefault(); onclose(); }}>
  <div class="mb-5 flex items-center justify-between gap-4">
    <h1 class="text-2xl!">{title}</h1>
    <button type="button" class="btn-quiet px-3!" onclick={onclose}>Close</button>
  </div>
  {@render children()}
  {#if app.notice?.bad}<p class="sticky bottom-0 mt-4 rounded-xl bg-alert px-4 py-3 text-white" role="alert">{app.notice.text}</p>{/if}
</dialog>
