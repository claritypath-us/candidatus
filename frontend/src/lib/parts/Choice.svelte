<script lang="ts" generics="Code extends string">
  import { options } from '../labels';

  /** A select box for a fixed set of codes. `empty` adds a "no answer" choice. */
  interface Props { label: string; labels: Record<Code, string>; value: Code | null | undefined; empty?: string }
  let { label, labels, value = $bindable(), empty }: Props = $props();
</script>

<label class="field">
  <span>{label}</span>
  <select bind:value={() => value ?? '', (code) => (value = (code || null) as Code | null)}>
    {#if empty !== undefined}<option value="">{empty}</option>{/if}
    {#each options(labels) as [code, text] (code)}<option value={code}>{text}</option>{/each}
  </select>
</label>
