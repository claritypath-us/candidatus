<script lang="ts">
  import { importList, message, previewList, type Schemas } from '../api';
  import { listField, options } from '../labels';
  import { go } from '../route.svelte';

  /** Adds people from a CSV or Excel file, after checking where each column goes. */
  let file = $state.raw<File | null>(null);
  let found = $state.raw<Schemas['ListPreview'] | null>(null);
  let fields = $state<Schemas['ListField'][]>([]);
  let problem = $state('');
  let busy = $state(false);

  const named = $derived(fields.some((field) => ['full_name', 'first_name', 'last_name'].includes(field)));

  const open = async (chosen: File | undefined) => {
    if (!chosen) return;
    busy = true;
    found = null;
    problem = '';
    try {
      found = await previewList(chosen);
      file = chosen;
      fields = found.columns.map((column) => column.field);
    } catch (error) { problem = message(error); }
    busy = false;
  };
  const save = async (event: SubmitEvent) => {
    event.preventDefault();
    if (!file) return;
    busy = true;
    try { go(`/import/${(await importList(file, $state.snapshot(fields))).id}`); }
    catch (error) { problem = message(error); }
    busy = false;
  };
</script>

<div class="max-w-4xl space-y-6">
  <div>
    <a class="link" href="#/new">Back to Add candidates</a>
    <h1>Import a spreadsheet</h1>
    <p class="mt-1 text-muted">One person per row, with headings in the first row. Anyone who may already be in your database waits for you to decide.</p>
  </div>

  <section class="panel flex flex-wrap items-center gap-4">
    <label class={[found ? 'btn-quiet' : 'btn', 'focus-within:outline-3 focus-within:outline-offset-2 focus-within:outline-sage', busy && 'opacity-45']}>
      {found ? 'Choose another file' : 'Choose a CSV or Excel file'}
      <input type="file" class="sr-only!" disabled={busy} accept=".csv,.tsv,.xlsx" onchange={(event) => { const input = event.currentTarget; void open(input.files?.[0]).then(() => (input.value = '')); }} />
    </label>
    {#if found && file}<p class="min-w-0 wrap-anywhere"><span class="font-medium">{file.name}</span><span class="hint block">{found.rows.toLocaleString()} {found.rows === 1 ? 'person' : 'people'}{found.sheets > 1 ? `, from the sheet “${found.sheet}” only` : ''}</span></p>{/if}
  </section>

  {#if problem}<p class="error" role="alert">{problem}</p>{/if}

  {#if found}
    <form onsubmit={save} class="space-y-6">
      <section class="panel">
        <h2>Where does each column go?</h2>
        <p class="hint mb-2">Columns that do not match anything are kept in a note, which the whole team can read. Leave out any that should stay private.</p>
        <ul class="rows">
          {#each found.columns as column, index (index)}
            <li class="grid items-center gap-x-6 gap-y-1 py-3 sm:grid-cols-[1fr_15rem]">
              <div class="min-w-0"><p class="font-medium wrap-anywhere">{column.name}</p><p class="hint wrap-anywhere">{column.samples.join(' · ') || 'Empty'}</p></div>
              <select bind:value={fields[index]} aria-label="Where {column.name} goes">{#each options(listField) as [code, label] (code)}<option value={code}>{label}</option>{/each}</select>
            </li>
          {/each}
        </ul>
      </section>
      {#if !named}<p class="doubt" role="alert">Choose which column holds the name.</p>{/if}
      <button class="btn" disabled={busy || !named}>{busy ? 'Working…' : `Add ${found.rows.toLocaleString()} ${found.rows === 1 ? 'person' : 'people'}`}</button>
    </form>
  {/if}
</div>
