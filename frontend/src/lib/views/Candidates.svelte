<script lang="ts">
  import { untrack } from 'svelte';
  import { api, download, message, type Schemas } from '../api';
  import { blank, body, count, read, write, type Filters } from '../filters';
  import { day } from '../format';
  import { options, relationship, words } from '../labels';
  import Dialog from '../parts/Dialog.svelte';
  import Terms from '../parts/Terms.svelte';
  import { refine, route } from '../route.svelte';
  import { app, attempt, can } from '../state.svelte';

  type Field = Schemas['ExportRequest']['fields'][number];
  const FIELDS: Field[] = ['name', 'title', 'employer', 'city', 'state', 'country', 'email', 'phone', 'linkedin', 'status', 'industries', 'functions', 'levels', 'leadership', 'skills', 'education', 'tags', 'owner', 'source', 'last_contact', 'added', 'archived'];
  const KINDS = [['industry', 'Industry (any of these)'], ['function', 'Function (any of these)'], ['executive_level', 'Level (any of these)'], ['leadership', 'Leadership experience (all of these)'], ['skill', 'Skills (all of these)']] as const;

  let filters = $state<Filters>(read(route().query));
  let page = $state(Math.max(1, Number(route().query.get('page')) || 1));
  let result = $state<Schemas['CandidatePage'] | null>(null);
  let problem = $state('');
  let busy = $state(false);
  let open = $state(untrack(() => count(filters) > 0));
  let exporting = $state(false);
  let format = $state<'xlsx' | 'csv'>('xlsx');
  let fields = $state<Field[]>(['name', 'title', 'employer', 'city', 'state', 'country', 'email', 'phone', 'status', 'last_contact']);
  let sending = $state(false);

  const query = $derived(write(filters).toString());
  const address = $derived([query, page > 1 ? `page=${page}` : ''].filter(Boolean).join('&'));
  const used = $derived(count(filters));
  const pages = $derived(result ? Math.max(1, Math.ceil(result.total / result.page_size)) : 1);

  /** Any new search starts again at the first page. */
  let last = untrack(() => query);
  $effect.pre(() => { if (query !== last) { last = query; page = 1; } });

  /** Follows a link to another search, or the browser's Back button. */
  $effect(() => {
    const wanted = route().query;
    untrack(() => {
      if (wanted.toString() === new URLSearchParams(address).toString()) return;
      filters = read(wanted);
      last = write(filters).toString();
      page = Math.max(1, Number(wanted.get('page')) || 1);
    });
  });

  /** Searches shortly after typing stops. An older answer never replaces a newer one. */
  $effect(() => {
    const wanted = address;
    let stale = false;
    busy = true;
    const timer = setTimeout(async () => {
      refine(`/candidates${wanted ? `?${wanted}` : ''}`);
      try {
        const found = await api.get<Schemas['CandidatePage']>(`/candidates?${wanted}`);
        if (!stale) { result = found; problem = ''; }
      } catch (error) { if (!stale) problem = message(error); }
      if (!stale) busy = false;
    }, untrack(() => result) ? 250 : 0); // Tracking the result would search again forever.
    return () => { stale = true; clearTimeout(timer); };
  });

  const save = async (event: SubmitEvent) => {
    event.preventDefault();
    sending = true;
    if (await attempt(() => download('/reports/search-results', { ...body(filters), format, fields }), 'Export saved to your downloads.')) exporting = false;
    sending = false;
  };
  const job = (row: Schemas['CandidateRow']) => [row.current_title, row.current_employer].filter(Boolean).join(' at ');
</script>

<div class="mb-6 flex flex-wrap items-center justify-between gap-4">
  <h1>Candidates</h1>
  {#if can('edit')}<div class="flex flex-wrap gap-3"><a href="#/duplicates" class="btn-quiet">Find duplicates</a><a href="#/new" class="btn">Add candidates</a></div>{/if}
</div>

<div class="mb-2 flex flex-wrap gap-3">
  <input type="search" class="min-w-60 flex-1" bind:value={filters.q} aria-label="Search candidates" placeholder="Search names, titles, employers, skills, notes…" />
  <button type="button" class="btn-quiet" aria-expanded={open} aria-controls="filters" onclick={() => (open = !open)}>Filters{used ? ` (${used})` : ''}</button>
</div>
<p class="hint mb-5">Every word must match. Use “quotes” for a phrase, OR for either word, and a minus to leave a word out: <span class="whitespace-nowrap">cfo OR treasurer -retail</span></p>

{#if open}
  <section id="filters" class="panel mb-6" aria-label="Filters">
    <div class="grid gap-5 md:grid-cols-2 xl:grid-cols-3">
      <div>
        <label class="field"><span>Title</span><input bind:value={filters.title} /></label>
        <label class="tick"><input type="checkbox" bind:checked={filters.past_titles} />Include earlier jobs</label>
      </div>
      <label class="field"><span>Employer, now or before</span><input bind:value={filters.employer} /></label>
      <label class="field"><span>City, state or country</span><input bind:value={filters.location} /></label>
      {#each KINDS as [kind, name] (kind)}
        <Terms label={name} {kind} bind:values={() => filters.term.filter((id) => app.terms.find((term) => term.id === id)?.kind === kind), (ids) => (filters.term = [...filters.term.filter((id) => app.terms.find((term) => term.id === id)?.kind !== kind), ...ids])} />
      {/each}
      <label class="field"><span>School or qualification</span><input bind:value={filters.education} /></label>
      <label class="field"><span>Career of at least (years)</span><input type="number" min="0" max="80" bind:value={() => filters.min_years, (years) => (filters.min_years = String(years ?? ''))} /></label>
      <label class="field"><span>Owner</span><select bind:value={filters.owner}><option value="">Anyone</option>{#each app.people as person (person.id)}<option value={person.id}>{person.name}</option>{/each}</select></label>
      <label class="field"><span>Last contact since</span><input type="date" bind:value={filters.contacted_since} /></label>
      <label class="field"><span>No contact since</span><input type="date" bind:value={filters.not_contacted_since} /></label>
      <div class="grid grid-cols-2 gap-3">
        <label class="field"><span>Added from</span><input type="date" bind:value={filters.added_from} /></label>
        <label class="field"><span>Added to</span><input type="date" bind:value={filters.added_to} /></label>
      </div>
    </div>
    <fieldset class="mt-5"><legend class="font-medium">Status (any of these)</legend>
      <div class="flex flex-wrap gap-x-6">{#each options(relationship) as [code, name] (code)}<label class="tick"><input type="checkbox" value={code} bind:group={filters.status} />{name}</label>{/each}</div>
    </fieldset>
    {#if app.tags.length}
      <fieldset class="mt-4"><legend class="font-medium">Tags (all of these)</legend>
        <div class="flex flex-wrap gap-x-6">{#each app.tags as tag (tag.id)}<label class="tick"><input type="checkbox" value={tag.id} bind:group={filters.tag} />{tag.name}</label>{/each}</div>
      </fieldset>
    {/if}
    <fieldset class="mt-4"><legend class="font-medium">Also</legend>
      <div class="flex flex-wrap gap-x-6">
        <label class="tick"><input type="checkbox" bind:checked={filters.ma} />M&A experience in a job</label>
        <label class="tick"><input type="checkbox" bind:checked={filters.board} />Board exposure in a job</label>
        <label class="tick"><input type="checkbox" bind:checked={filters.hide_archived} />Hide archived</label>
      </div>
    </fieldset>
    <button type="button" class="btn-quiet mt-4" disabled={!used} onclick={() => (filters = { ...blank(), q: filters.q, sort: filters.sort })}>Clear filters</button>
  </section>
{/if}

{#if problem}<p class="error mb-4" role="alert">{problem}</p>{/if}
{#if result}
  <div class="mb-3 flex flex-wrap items-center gap-3">
    <p class="mr-auto" aria-live="polite">{busy ? 'Searching…' : result.total === 1 ? '1 candidate' : `${result.total.toLocaleString()} candidates`}</p>
    <label class="flex items-center gap-2"><span class="hint whitespace-nowrap">Sort by</span>
      <select bind:value={filters.sort}>
        <option value="">{filters.q ? 'Best match' : 'Newest'}</option>
        {#if filters.q}<option value="added">Newest</option>{/if}
        <option value="name">Last name</option><option value="title">Title</option><option value="employer">Employer</option><option value="last_contact">Last contact</option>
      </select>
    </label>
    {#if can('export')}<button type="button" class="btn-quiet" disabled={!result.total} onclick={() => (exporting = true)}>Export</button>{/if}
  </div>
  <ul class={['rows panel py-2!', (busy) && 'opacity-60']}>
    {#each result.items as row (row.id)}
      <li class="relative grid gap-x-6 gap-y-1 py-4 md:grid-cols-[1fr_13rem_9rem]">
        <div class="min-w-0">
          <a href="#/candidate/{row.id}" class="font-medium after:absolute after:inset-0 hover:underline">{row.display_name}</a>
          <p class="wrap-anywhere">{job(row) || 'No current job'}</p>
          {#if row.location}<p class="hint">{row.location}</p>{/if}
        </div>
        <div class="flex flex-wrap content-start gap-1.5"><span class="chip">{relationship[row.relationship_status]}</span>{#if row.archived_at}<span class="chip bg-[#eee]! text-muted!">Archived</span>{/if}{#each row.tags as tag (tag)}<span class="hint self-center">#{tag}</span>{/each}</div>
        <p class="hint">{row.last_contact_on ? `Last contact ${day(row.last_contact_on)}` : 'No contact yet'}</p>
      </li>
    {:else}
      <li class="py-6 text-muted">{used || filters.q ? 'Nobody matches. Try fewer words or filters.' : 'No candidates yet.'}</li>
    {/each}
  </ul>
  {#if pages > 1}
    <nav class="mt-5 flex items-center justify-center gap-4" aria-label="Pages">
      <button type="button" class="btn-quiet" disabled={page <= 1} onclick={() => page--}>Previous</button>
      <span>Page {page} of {pages.toLocaleString()}</span>
      <button type="button" class="btn-quiet" disabled={page >= pages} onclick={() => page++}>Next</button>
    </nav>
  {/if}
{:else if !problem}<p class="text-muted">Loading…</p>{/if}

{#if exporting && result}
  <Dialog title="Export {result.total.toLocaleString()} {result.total === 1 ? 'candidate' : 'candidates'}" onclose={() => (exporting = false)}>
    <form onsubmit={save} class="space-y-5">
      <label class="field"><span>File type</span><select bind:value={format}><option value="xlsx">Excel</option><option value="csv">CSV</option></select></label>
      <fieldset><legend class="font-medium">Columns</legend>
        <div class="grid grid-cols-2 gap-x-4 sm:grid-cols-3">{#each FIELDS as name (name)}<label class="tick"><input type="checkbox" value={name} bind:group={fields} />{words(name)}</label>{/each}</div>
      </fieldset>
      <p class="hint">The file holds personal details. Keep it somewhere private.</p>
      <button class="btn" disabled={sending || !fields.length}>{sending ? 'Preparing…' : 'Export'}</button>
    </form>
  </Dialog>
{/if}
