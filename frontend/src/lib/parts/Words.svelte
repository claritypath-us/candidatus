<script lang="ts">
  /** A box for several short words, such as tags or skills. Enter or a comma adds one. */
  interface Props { label: string; values: string[]; suggestions?: string[]; hint?: string }
  let { label, values = $bindable(), suggestions = [], hint }: Props = $props();
  const id = $props.id();
  let typed = $state('');

  const add = () => {
    for (const word of typed.split(',').map((part) => part.trim())) {
      if (word && !values.some((value) => value.toLowerCase() === word.toLowerCase())) values = [...values, word];
    }
    typed = '';
  };
  const onkeydown = (event: KeyboardEvent) => {
    if (event.key === 'Enter' || event.key === ',') { event.preventDefault(); add(); }
    else if (event.key === 'Backspace' && !typed) values = values.slice(0, -1);
  };
</script>

<div class="field">
  <span><label for={id}>{label}</label></span>
  <input {id} list="{id}-list" bind:value={typed} {onkeydown} onblur={add} autocomplete="off" placeholder="Type one and press Enter" />
  <datalist id="{id}-list">{#each suggestions as word (word)}<option value={word}></option>{/each}</datalist>
  {#if values.length}
    <ul class="mt-2 flex flex-wrap gap-2">
      {#each values as word (word)}
        <li class="chip pr-0!">{word}<button type="button" class="grid size-11 place-items-center" aria-label="Remove {word}" onclick={() => (values = values.filter((value) => value !== word))}>×</button></li>
      {/each}
    </ul>
  {:else if hint}<p class="hint mt-1">{hint}</p>{/if}
</div>
