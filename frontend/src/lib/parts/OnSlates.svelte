<script lang="ts">
  import type { Schemas } from '../api';
  import { stage } from '../labels';

  /** The number after a candidate's name: how many slates they are on. Choosing it lists them. */
  interface Props { name: string; slates: Schemas['SlateRef'][]; other?: boolean }
  const { name, slates, other = false }: Props = $props();
  let open = $state(false);
  const label = $derived(`${name} is on ${slates.length}${other ? ' other' : ''} ${slates.length === 1 ? 'slate' : 'slates'}`);
</script>

{#if slates.length}
  <button type="button" class="relative z-1 -my-2 min-h-11 min-w-9 rounded-lg px-1 text-pine underline underline-offset-3 hover:bg-mint" title={label} aria-label={label} aria-expanded={open} onclick={() => (open = !open)}>({slates.length})</button>
  {#if open}
    <ul class="relative z-1 my-1 rounded-xl bg-[#eef4f1] px-3 py-1" aria-label={label}>
      {#each slates as one (one.slate_id)}<li><a class="link mr-2" href="#/slate/{one.slate_id}">{one.title}</a><span class="hint">{one.project}{one.is_closed ? ' (closed)' : ''}, {stage[one.stage].toLowerCase()}</span></li>{/each}
    </ul>
  {/if}
{/if}
