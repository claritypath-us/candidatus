<script lang="ts">
  /** Previous and next buttons under a list. */
  interface Props { page: number; total: number; size: number }
  let { page = $bindable(), total, size }: Props = $props();
  const pages = $derived(Math.max(1, Math.ceil(total / size)));
</script>

{#if pages > 1}
  <nav class="mt-5 flex items-center justify-center gap-4" aria-label="Pages">
    <button type="button" class="btn-quiet" disabled={page <= 1} onclick={() => page--}>Previous</button>
    <span>Page {page.toLocaleString()} of {pages.toLocaleString()}</span>
    <button type="button" class="btn-quiet" disabled={page >= pages} onclick={() => page++}>Next</button>
  </nav>
{/if}
