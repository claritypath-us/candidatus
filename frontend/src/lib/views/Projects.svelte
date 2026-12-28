<script lang="ts">
  import { api, message, type Schemas } from '../api';
  import { span } from '../format';
  import { go } from '../route.svelte';
  import { can } from '../state.svelte';
  import ProjectForm from './ProjectForm.svelte';

  /** Projects this person may open. `held` lists those of people who left, for administrators. */
  interface Props { held: boolean }
  const { held }: Props = $props();
  type Row = Schemas['ProjectRow'];
  let adding = $state(false);
  let closed = $state(false);
  const load = $derived(api.get<Row[]>(`/projects${held ? '?held=true' : ''}`));
  const people = (count: number) => `${count.toLocaleString()} ${count === 1 ? 'candidate' : 'candidates'}`;
</script>

<div class="mb-6 flex flex-wrap items-center justify-between gap-4">
  <h1>{held ? 'Projects in the holding area' : 'Projects'}</h1>
  {#if can('edit') && !held}<button type="button" class="btn" onclick={() => (adding = true)}>New project</button>{/if}
</div>

{#await load}<p class="text-muted">Loading…</p>
{:then rows}
  {const shown = $derived(rows.filter((row) => held || closed || !row.closed_at))}
  {const done = $derived(rows.filter((row) => row.closed_at).length)}
  {#if done && !held}<label class="tick mb-3"><input type="checkbox" bind:checked={closed} />Show closed projects ({done})</label>{/if}
  <div class="grid gap-5 xl:grid-cols-2">
    {#each shown as row (row.id)}
      <section class="panel" aria-label={row.name}>
        <h2 class="wrap-anywhere"><a class="underline underline-offset-3" href="#/project/{row.id}">{row.name}</a></h2>
        <p class="hint">{[row.client, span(row.starts_on, row.finishes_on), row.is_mine ? (row.is_shared ? 'Mine, shared' : 'Private') : held ? `Left by ${row.owner.name}` : `Shared by ${row.owner.name}`].filter(Boolean).join(' · ')}{#if row.closed_at}{' '}<span class="chip">Closed</span>{/if}</p>
        <ul class="rows mt-2">
          {#each row.slates as one (one.id)}<li><a class="flex min-h-11 items-center justify-between gap-4 hover:underline" href="#/slate/{one.id}"><span class="wrap-anywhere">{one.title}</span><span class="hint whitespace-nowrap">{people(one.candidates)}</span></a></li>
          {:else}<li class="text-muted">No slates yet.</li>{/each}
        </ul>
      </section>
    {:else}
      <section class="panel max-w-2xl space-y-3 xl:col-span-2">
        <h2>{held ? 'Nothing is waiting' : done ? 'No open projects' : 'No projects yet'}</h2>
        {#if !held}<p>A project is one piece of work to hire executives. Each position in it gets a slate: the job description, the people you consider, and your notes on them.</p>{/if}
      </section>
    {/each}
  </div>
{:catch error}<p class="error" role="alert">{message(error)}</p>{/await}

{#if adding}<ProjectForm onclose={() => (adding = false)} onsaved={(project) => go(`/project/${project.id}`)} />{/if}
