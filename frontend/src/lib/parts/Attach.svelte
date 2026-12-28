<script lang="ts">
  import { size } from '../format';

  /** Chooses files to keep with something that is being written. They are sent when it is saved. */
  interface Props { files: File[] }
  let { files = $bindable() }: Props = $props();
</script>

<div>
  <label class="btn-quiet focus-within:outline-3 focus-within:outline-offset-2 focus-within:outline-sage">Attach files<input type="file" multiple class="sr-only!" onchange={(event) => { files = [...files, ...(event.currentTarget.files ?? [])]; event.currentTarget.value = ''; }} /></label>
  {#if files.length}
    <ul class="mt-2 flex flex-wrap gap-2">
      {#each files as file, index (file)}<li class="chip max-w-full pr-0!"><span class="min-w-0 wrap-anywhere">{file.name}, {size(file.size)}</span><button type="button" class="grid size-11 flex-none place-items-center" aria-label="Do not attach {file.name}" onclick={() => (files = files.filter((_, place) => place !== index))}>×</button></li>{/each}
    </ul>
  {/if}
</div>
