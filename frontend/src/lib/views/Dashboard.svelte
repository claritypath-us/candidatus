<script lang="ts">
  import { api, message, type Schemas } from '../api';
  import { moment, span } from '../format';
  import { can } from '../state.svelte';

  const load = api.get<Schemas['Dashboard']>('/dashboard');
  const projects = api.get<Schemas['ProjectRow'][]>('/projects').then((rows) => rows.filter((row) => !row.closed_at).slice(0, 6));
  const OBJECT: Record<string, string> = { candidate: '', position: ' a job for', education: ' education for', note: ' a note on', interaction: ' contact with', document: ' a resume for', file: ' a file for' };

  /** Describes a change, such as "Pat added a note on Ana Ruiz". */
  const verb = (item: Schemas['Activity']) => `${item.user ?? 'System'} ${item.action}${item.action === 'merged' ? ' another profile into' : (OBJECT[item.entity] ?? '')}`;
  const tiles = (data: Schemas['Dashboard']): { name: string; count: number; href?: string }[] => [
    { name: 'Candidates', count: data.total, href: '#/candidates' },
    { name: 'New or unreviewed', count: data.needs_review, href: '#/candidates?status=new&status=unreviewed&hide_archived=true' },
    { name: 'Added in 30 days', count: data.added_last_30_days },
    data.resumes_waiting ? { name: 'Resumes to check', count: data.resumes_waiting, href: '#/new' } : { name: 'Archived', count: data.archived },
  ];
  const job = (row: Schemas['RecentCandidate']) => [row.current_title, row.current_employer].filter(Boolean).join(' at ');
</script>

<div class="mb-6 flex flex-wrap items-center justify-between gap-4">
  <h1>Dashboard</h1>
  {#if can('edit')}<a href="#/new" class="btn">Add candidates</a>{/if}
</div>

{#await load}
  <p class="text-muted">Loading…</p>
{:then data}
  {#if data.total === 0}
    <section class="panel max-w-2xl space-y-3">
      <h2>No candidates yet</h2>
      <p>Upload a resume and the profile is filled in for you to check.</p>
      {#if can('edit')}<a href="#/new" class="btn">Upload a resume</a>{/if}
      {#if data.resumes_waiting}<p><a class="link" href="#/new">Resumes to check: {data.resumes_waiting}</a></p>{/if}
    </section>
  {:else}
    <form class="mb-6 flex gap-3" onsubmit={(event) => { event.preventDefault(); const words = new FormData(event.currentTarget).get('q'); location.hash = `#/candidates?${new URLSearchParams({ q: String(words) })}`; }}>
      <input name="q" type="search" aria-label="Search candidates" placeholder="Search names, titles, employers, skills, notes…" required />
      <button class="btn">Search</button>
    </form>
    <dl class="mb-8 grid grid-cols-2 gap-4 md:grid-cols-4">
      {#each tiles(data) as { name, count, href } (name)}
        <div class="panel relative flex flex-col-reverse justify-end p-5!">
          <dt class="text-muted">{#if href}<a {href} class="underline underline-offset-3 after:absolute after:inset-0">{name}</a>{:else}{name}{/if}</dt>
          <dd class="text-3xl font-medium text-pine">{count.toLocaleString()}</dd>
        </div>
      {/each}
    </dl>
    {#await projects then rows}
      {#if rows.length}
        <section class="panel mb-6">
          <div class="mb-2 flex items-center justify-between gap-3"><h2>Open projects</h2><a class="link" href="#/projects">All projects</a></div>
          <ul class="rows">{#each rows as row (row.id)}<li class="py-3"><a class="font-medium underline underline-offset-3 wrap-anywhere" href="#/project/{row.id}">{row.name}</a><span class="hint block">{[row.client, span(row.starts_on, row.finishes_on), `${row.slates.length} ${row.slates.length === 1 ? 'slate' : 'slates'}`].filter(Boolean).join(' · ')}</span></li>{/each}</ul>
        </section>
      {/if}
    {:catch error}<p class="error mb-6" role="alert">{message(error)}</p>{/await}
    <div class="grid gap-6 md:grid-cols-2">
      <section class="panel">
        <h2 class="mb-2">Recently opened</h2>
        <ul class="rows">
          {#each data.recently_viewed as row (row.id)}
            <li><a href="#/candidate/{row.id}" class="block py-3 hover:underline"><span class="font-medium">{row.display_name}</span><span class="hint block">{job(row) || 'No current job'}</span></a></li>
          {:else}<li class="text-muted">Candidates you open appear here.</li>{/each}
        </ul>
      </section>
      <section class="panel">
        <h2 class="mb-2">Latest changes</h2>
        <ul class="rows">
          {#each data.activity as item (item.id)}
            <li class="py-3">{verb(item)} <a class="font-medium underline underline-offset-3" href="#/candidate/{item.candidate_id}">{item.candidate_name}</a><span class="hint block">{moment(item.at)}</span></li>
          {/each}
        </ul>
      </section>
    </div>
  {/if}
{:catch error}
  <p class="error" role="alert">{message(error)}</p>
{/await}
