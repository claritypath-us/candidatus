<script lang="ts">
  import { api, attachmentFile, type Schemas } from '../api';
  import { size } from '../format';
  import { attempt } from '../state.svelte';
  import Confirm from './Confirm.svelte';

  /** Files that are kept with a note, a logged contact or a slate. */
  interface Props { files: Schemas['AttachmentOut'][]; editable: boolean; onchanged: () => Promise<unknown> }
  const { files, editable, onchanged }: Props = $props();
  let removing = $state.raw<Schemas['AttachmentOut'] | null>(null);
</script>

{#if files.length}
  <ul class="mt-2 space-y-1" aria-label="Files">
    {#each files as file (file.id)}
      <li class="flex flex-wrap items-center gap-x-4"><a class="link wrap-anywhere" href={attachmentFile(file.id)} target="_blank" rel="noreferrer">{file.filename}</a><span class="hint">{size(file.file_size)}</span>{#if editable}<button type="button" class="link" aria-label="Remove {file.filename}" onclick={() => (removing = file)}>Remove</button>{/if}</li>
    {/each}
  </ul>
{/if}
{#if removing}
  {const file = $derived(removing)}
  <Confirm title="Remove this file?" text="{file.filename} will be deleted for good." action="Remove" onclose={() => (removing = null)}
    onyes={async () => { if (await attempt(async () => { await api.delete(`/attachments/${file.id}`); await onchanged(); }, 'File removed.')) removing = null; }} />
{/if}
