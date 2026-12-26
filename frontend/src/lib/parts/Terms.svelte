<script lang="ts">
  import type { Schemas } from '../api';
  import { app } from '../state.svelte';

  /** Chooses several entries from one list, such as industries. */
  interface Props { label: string; kind: Schemas['TermKind']; values: string[] }
  let { label, kind, values = $bindable() }: Props = $props();

  const entries = $derived(app.terms.filter((term) => term.kind === kind));
  const chosen = $derived(entries.filter((term) => values.includes(term.id)));
  const free = $derived(entries.filter((term) => term.is_active && !values.includes(term.id)));
  const parents = $derived(entries.filter((term) => !term.parent_id && (free.includes(term) || free.some((child) => child.parent_id === term.id))));

  const pick = (event: Event & { currentTarget: HTMLSelectElement }) => {
    values = [...values, event.currentTarget.value];
    event.currentTarget.value = '';
  };
</script>

<div>
  <label class="field">
    <span>{label}</span>
    <select onchange={pick}>
      <option value="">{free.length ? 'Choose to add…' : 'Nothing to add'}</option>
      {#each parents as parent (parent.id)}
        {#if free.includes(parent)}<option value={parent.id}>{parent.name}</option>{/if}
        {#each free.filter((term) => term.parent_id === parent.id) as child (child.id)}<option value={child.id}>– {child.name}</option>{/each}
      {/each}
    </select>
  </label>
  {#if chosen.length}
    <ul class="mt-2 flex flex-wrap gap-2">
      {#each chosen as term (term.id)}
        <li class="chip pr-0!">{term.name}<button type="button" class="grid size-11 place-items-center" aria-label="Remove {term.name}" onclick={() => (values = values.filter((id) => id !== term.id))}>×</button></li>
      {/each}
    </ul>
  {/if}
</div>
