<script lang="ts">
  import { onMount } from 'svelte';
  import { api, message, type Schemas } from '../api';
  import { day } from '../format';
  import { progress } from '../labels';
  import Give from '../parts/Give.svelte';
  import { attempt } from '../state.svelte';

  /** Everything that people whose access is off left behind. Administrators only. */
  type Held = Schemas['Held'];
  let held = $state.raw<Held[] | null>(null);
  let problem = $state('');
  let giving = $state.raw<Held | null>(null);

  const load = async () => { try { held = await api.get<Held[]>('/holding'); problem = ''; } catch (error) { problem = message(error); } };
  onMount(load);

  const amount = (count: number, name: string) => `${count.toLocaleString()} ${name}${count === 1 ? '' : 's'}`;
  const contents = (one: Held) => [one.candidates && amount(one.candidates, 'candidate'), one.projects && amount(one.projects, 'project'), one.documents.length && amount(one.documents.length, 'unchecked resume'), one.imports && amount(one.imports, 'import')].filter(Boolean).join(', ');
  const give = async (from: Held, to: { id: string; name: string }) => {
    if (await attempt(async () => { await api.post(`/users/${from.owner.id}/hand-over`, { owner_id: to.id }); await load(); }, `${to.name} has everything ${from.owner.name} left.`)) giving = null;
  };
</script>

<h1 class="mb-2">Holding area</h1>
<p class="mb-6 max-w-3xl">When someone's access is turned off, everything they own waits here. Only administrators can open it, however it was shared. Turning their access on again gives it all back.</p>

{#if problem}<p class="error" role="alert">{problem}</p>
{:else if !held}<p class="text-muted">Loading…</p>
{:else}
  <div class="max-w-4xl space-y-6">
    {#each held as one (one.owner.id)}
      <section class="panel" aria-label="Left by {one.owner.name}">
        <div class="flex flex-wrap items-center gap-3">
          <div class="mr-auto min-w-0"><h2>{one.owner.name}</h2><p class="hint">{contents(one)}</p></div>
          {#if one.candidates}<a class="btn-quiet" href="#/candidates?owner={one.owner.id}&scope=held">Look through candidates</a>{/if}
          {#if one.projects}<a class="btn-quiet" href="#/projects?held=true">Look through projects</a>{/if}
          <button type="button" class="btn" onclick={() => (giving = one)}>Give everything to…</button>
        </div>
        {#if one.documents.length}
          <h3 class="mt-4 font-medium">Resumes nobody has checked yet</h3>
          <ul class="rows">{#each one.documents as resume (resume.id)}<li class="py-3"><a class="font-medium underline underline-offset-3 wrap-anywhere" href="#/resume/{resume.id}">{resume.filename}</a><span class="hint block">{progress[resume.status]}, added {day(resume.uploaded_at)}</span></li>{/each}</ul>
        {/if}
      </section>
    {:else}<p class="panel">Nothing is waiting. Nobody who left still owns anything.</p>{/each}
  </div>
{/if}

{#if giving}
  {const from = $derived(giving)}
  <Give title="Give everything {from.owner.name} left to someone" self onyes={(to) => give(from, to)} onclose={() => (giving = null)}
    note="{contents(from)}. To give only some candidates, look through them and select those." />
{/if}
