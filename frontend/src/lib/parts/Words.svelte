<script lang="ts">
  import { added, known, matching, withCount, type Suggestion } from '../words';

  /**
   * A box for any number of short words, such as tags or skills. Enter or a comma adds one.
   * Words already in use are suggested with how often they are used. `existing` accepts only those.
   */
  interface Props { label: string; values: string[]; suggestions?: Suggestion[]; hint?: string; existing?: boolean }
  let { label, values = $bindable(), suggestions = [], hint, existing = false }: Props = $props();
  const id = $props.id();
  let typed = $state('');
  let open = $state(false);
  let box = $state<HTMLInputElement>();
  let pressing = false;
  /** The highlighted suggestion, or -1 for what was typed. */
  let place = $state(-1);

  const found = $derived(open ? matching(typed, suggestions, values) : []);
  const fresh = $derived(typed.trim() && !existing && !typed.includes(',') && !known(typed, [...suggestions, ...values.map((name) => ({ name }))]));

  const add = (words = typed) => { values = added(words, values, suggestions, existing); typed = ''; place = -1; open = false; };
  const pick = (one: Suggestion) => { values = [...values, one.name]; typed = ''; place = -1; open = false; };
  const onkeydown = (event: KeyboardEvent) => {
    const one = found[place];
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault();
      open = true;
      place = Math.max(-1, Math.min(found.length - 1, place + (event.key === 'ArrowDown' ? 1 : -1)));
    } else if (event.key === 'Enter' || event.key === ',') { event.preventDefault(); if (one && event.key === 'Enter') pick(one); else add(); }
    else if (event.key === 'Escape' && open && found.length) { event.preventDefault(); event.stopPropagation(); open = false; }
    else if (event.key === 'Backspace' && !typed) values = values.slice(0, -1);
  };
  /**
   * A half-typed word counts too. When a press elsewhere ends the typing, it is added at the click:
   * just before the button that was pressed does its work, and without moving that button first.
   */
  const onblur = () => { open = false; if (!pressing) add(); };
  const onclickcapture = () => { pressing = false; if (typed && document.activeElement !== box) add(); };
</script>

<svelte:window onpointerdowncapture={() => (pressing = true)} {onclickcapture} />

<div class="field relative">
  <span><label for={id}>{label}</label></span>
  <input bind:this={box} {id} role="combobox" aria-expanded={found.length > 0} aria-controls="{id}-list" aria-autocomplete="list" aria-activedescendant={place >= 0 ? `${id}-${place}` : undefined}
    bind:value={typed} {onkeydown} oninput={() => { open = true; place = -1; }} onclick={() => (open = true)} {onblur} autocomplete="off" placeholder={existing ? 'Type to find one' : 'Type one and press Enter'} />
  <ul id="{id}-list" role="listbox" aria-label="{label} already in use" hidden={!found.length} class="absolute z-20 mt-1 max-h-80 w-full overflow-y-auto rounded-xl border border-line bg-panel py-1 shadow-lg">
    {#each found as one, index (one.name)}
      <!-- Pressing must not take the focus away, or the half-typed word would be added. The keyboard works from the box. -->
      <li id="{id}-{index}" role="option" aria-selected={index === place} class={['flex min-h-11 cursor-pointer items-center px-4 wrap-anywhere hover:bg-mint', index === place && 'bg-[#dfeae4]']}
        onpointerdown={(event) => event.preventDefault()} onclick={() => pick(one)} onkeydown={undefined}>{withCount(one.name, [one])}</li>
    {/each}
  </ul>
  {#if fresh}<p class="hint mt-1">“{typed.trim()}” is new. Press Enter to add it.</p>
  {:else if existing && typed.trim() && !matching(typed, suggestions, values).length}<p class="hint mt-1">Nothing here has that name.</p>{/if}
  {#if values.length}
    <ul class="mt-2 flex flex-wrap gap-2">
      {#each values as word (word)}
        <li class="chip max-w-full pr-0!"><span class="min-w-0 wrap-anywhere">{withCount(word, suggestions)}</span><button type="button" class="grid size-11 flex-none place-items-center" aria-label="Remove {word}" onclick={() => (values = values.filter((value) => value !== word))}>×</button></li>
      {/each}
    </ul>
  {:else if hint}<p class="hint mt-1">{hint}</p>{/if}
</div>
