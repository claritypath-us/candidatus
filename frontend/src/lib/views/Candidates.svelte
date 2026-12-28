<script lang="ts">
  import { onMount, untrack } from 'svelte';
  import { api, download, message, type Schemas } from '../api';
  import { blank, body, count, fill, read, write, type Filters } from '../filters';
  import { day } from '../format';
  import { options, relationship, words } from '../labels';
  import Dialog from '../parts/Dialog.svelte';
  import OnSlates from '../parts/OnSlates.svelte';
  import Terms from '../parts/Terms.svelte';
  import Words from '../parts/Words.svelte';
  import { refine, route } from '../route.svelte';
  import { app, attempt, can, myGroups, tagsInUse } from '../state.svelte';
  import Chosen from './Chosen.svelte';
  import SavedSearches from './SavedSearches.svelte';

  type Field = Schemas['ExportRequest']['fields'][number];
  const FIELDS: Field[] = ['name', 'title', 'employer', 'city', 'state', 'country', 'email', 'phone', 'linkedin', 'status', 'industries', 'functions', 'levels', 'leadership', 'skills', 'education', 'tags', 'owner', 'source', 'last_contact', 'added', 'archived'];
  const KINDS = [['industry', 'Industry (any of these)'], ['function', 'Function (any of these)'], ['executive_level', 'Level (any of these)'], ['leadership', 'Leadership experience (all of these)'], ['skill', 'Skills (all of these)']] as const;

  /** How many tags a row shows; a profile shows them all. */
  const TAGS = 6;

  let filters = $state<Filters>(read(route().query));
  let page = $state(Math.max(1, Number(route().query.get('page')) || 1));
  let result = $state<Schemas['CandidatePage'] | null>(null);
  let problem = $state('');
  let busy = $state(false);
  let open = $state(false);
  let exporting = $state(false);
  let format = $state<'xlsx' | 'csv'>('xlsx');
  let fields = $state<Field[]>(['name', 'title', 'employer', 'city', 'state', 'country', 'email', 'phone', 'status', 'last_contact']);
  let sending = $state(false);
  let meaning = $state.raw<Schemas['MeaningStatus'] | null>(null);
  /** True while the big box takes a question instead of search words. */
  let asking = $state(false);
  let question = $state('');
  let thinking = $state(false);
  let unused = $state('');

  onMount(async () => { try { meaning = await api.get<Schemas['MeaningStatus']>('/search/meaning'); } catch { meaning = null; } }); // The page works without it.

  /** While choosing, only candidates that this person can give away or share are listed. */
  let choosing = $state(false);
  let picked = $state<string[]>([]);
  let all = $state(false);
  let before: Filters['scope'] = '';
  const held = $derived(filters.scope === 'held');
  const choose = () => { before = filters.scope; if (!held) filters.scope = 'mine'; choosing = true; };
  const stop = () => { choosing = all = false; picked = []; filters.scope = before; };
  /** Whose candidates to list: a scope, or `group:` and the id of a group. */
  const whose = $derived(filters.group ? `group:${filters.group}` : filters.scope);
  const show = (wanted: string) => {
    const group = wanted.startsWith('group:') ? wanted.slice(6) : '';
    filters = { ...filters, group, scope: group ? '' : (wanted as Filters['scope']) };
  };
  let reloads = $state(0);
  const finished = () => { stop(); reloads += 1; };

  const query = $derived(write(filters).toString());
  const address = $derived([query, page > 1 ? `page=${page}` : ''].filter(Boolean).join('&'));
  const used = $derived(count(filters));
  /** The filters in use, in words, each with a way to remove it. */
  const chips = $derived.by(() => {
    const now = filters;
    const start = blank();
    const found: { text: string; clear: () => void }[] = [];
    const add = (name: keyof Filters, text: string) => { if (now[name] !== start[name]) found.push({ text, clear: () => { filters = { ...now, [name]: start[name] }; } }); };
    add('about', `Like: ${now.about}`);
    add('title', `Title: ${now.title}`);
    add('past_titles', 'Current title only');
    add('employer', `Employer: ${now.employer}`);
    add('location', `Location: ${now.location}`);
    add('education', `Education: ${now.education}`);
    add('min_years', `At least ${now.min_years} years`);
    add('owner', `Owner: ${app.people.find((person) => person.id === now.owner)?.name ?? 'unknown'}`);
    for (const id of now.term) found.push({ text: app.terms.find((term) => term.id === id)?.name ?? 'Unknown entry', clear: () => { filters = { ...now, term: now.term.filter((one) => one !== id) }; } });
    for (const code of now.status) found.push({ text: relationship[code], clear: () => { filters = { ...now, status: now.status.filter((one) => one !== code) }; } });
    for (const id of now.tag) found.push({ text: `#${app.tags.find((tag) => tag.id === id)?.name ?? 'unknown'}`, clear: () => { filters = { ...now, tag: now.tag.filter((one) => one !== id) }; } });
    add('ma', 'M&A experience');
    add('board', 'Board exposure');
    add('contacted_since', `Contact since ${now.contacted_since}`);
    add('not_contacted_since', `No contact since ${now.not_contacted_since}`);
    add('added_from', `Added from ${now.added_from}`);
    add('added_to', `Added to ${now.added_to}`);
    add('hide_archived', 'Without archived');
    return found;
  });
  /** Whether any filter under "More filters" is in use, so that it starts open. */
  const rare = $derived.by(() => {
    const now = filters;
    const start = blank();
    const kinds: string[] = KINDS.slice(3).map(([kind]) => kind);
    return (['education', 'min_years', 'owner', 'contacted_since', 'not_contacted_since', 'added_from', 'added_to', 'ma', 'board', 'hide_archived'] as const).some((name) => now[name] !== start[name])
      || now.term.some((id) => kinds.includes(app.terms.find((term) => term.id === id)?.kind ?? ''));
  });
  const pages = $derived(result ? Math.max(1, Math.ceil(result.total / result.page_size)) : 1);

  /** Any new search starts again at the first page. */
  let last = untrack(() => query);
  $effect.pre(() => { if (query !== last) { last = query; page = 1; picked = []; all = false; } });

  /** Follows a link to another search, or the browser's Back button. */
  $effect(() => {
    const wanted = route().query;
    untrack(() => {
      if (wanted.toString() === new URLSearchParams(address).toString()) return;
      filters = read(wanted);
      choosing = false;
      last = write(filters).toString();
      page = Math.max(1, Number(wanted.get('page')) || 1);
    });
  });

  /** Searches shortly after typing stops. An older answer never replaces a newer one. */
  $effect(() => {
    const wanted = address;
    void reloads;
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

  /** Turns a question into filters, which are listed so that they can be checked and changed. */
  const ask = async (event: SubmitEvent) => {
    event.preventDefault();
    thinking = true;
    unused = '';
    await attempt(async () => {
      const answer = await api.post<Schemas['Understood']>('/search/understand', { question });
      filters = fill(answer.filters);
      unused = answer.left_out ?? '';
    });
    thinking = false;
  };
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

<div class="mb-3 flex flex-wrap gap-2" role="group" aria-label="How to search">
  <button type="button" class={['btn-quiet', !asking && 'bg-mint!']} aria-pressed={!asking} onclick={() => (asking = false)}>Search words</button>
  <button type="button" class={['btn-quiet', asking && 'bg-mint!']} aria-pressed={asking} onclick={() => (asking = true)}>Ask a question</button>
</div>
{#snippet toggle()}<button type="button" class="btn-quiet" aria-expanded={open} aria-controls="filters" onclick={() => (open = !open)}>Filters{used ? ` (${used})` : ''}</button>{/snippet}
{#if asking}
  <form class="mb-2 flex flex-wrap gap-3" onsubmit={ask}>
    <input class="w-auto! min-w-60 flex-1" bind:value={question} required maxlength="500" aria-label="Your question" placeholder="A CFO in Georgia who took a company public" />
    <button class="btn" disabled={thinking}>{thinking ? 'Reading…' : 'Ask'}</button>
    {@render toggle()}
  </form>
  <p class="hint mb-5">The AI turns your question into filters that you can change. {#if meaning?.reader.cloud}Your question is sent to {meaning.reader.provider}, so leave out names and private details.{:else if meaning}It is read on your own server.{/if}</p>
{:else}
  <div class="mb-2 flex flex-wrap gap-3">
    <input type="search" class="w-auto! min-w-60 flex-1" bind:value={filters.q} aria-label="Search candidates" placeholder="Search names, titles, employers, skills, notes…" />
    {@render toggle()}
  </div>
  <details class="mb-4"><summary class="hint min-h-8">Every word must match. More ways to search</summary>
    <dl class="hint mt-1 grid gap-x-4 gap-y-1 sm:grid-cols-[13rem_1fr]">
      <dt class="font-medium">“private equity”</dt><dd>These words next to each other</dd>
      <dt class="font-medium">cfo OR treasurer</dt><dd>Either word</dd>
      <dt class="font-medium">cfo NOT retail</dt><dd>Leaves a word out; cfo -retail does the same</dd>
      <dt class="font-medium">(cfo OR coo) AND biotech</dt><dd>Brackets keep words together</dd>
      <dt class="font-medium">manufactur*</dt><dd>Any word that starts like this</dd>
    </dl>
  </details>
{/if}
{#if unused}<p class="doubt mb-4" role="status">Not used from your question: “{unused}”. Search by meaning is off, because it needs a cloud AI provider.</p>{/if}
<SavedSearches {filters} onopen={(saved) => { filters = saved; unused = ''; }} />

{#if chips.length && !open}
  <ul class="mb-5 flex flex-wrap items-center gap-2" aria-label="Filters in use">
    {#each chips as chip (chip.text)}<li class="chip max-w-full pr-0!"><span class="min-w-0 wrap-anywhere">{chip.text}</span><button type="button" class="grid size-11 flex-none place-items-center" aria-label="Remove {chip.text}" onclick={chip.clear}>×</button></li>{/each}
  </ul>
{/if}
{#if open}
  <section id="filters" class="panel mb-6" aria-label="Filters">
    {#snippet terms(kind: Schemas['TermKind'], name: string)}
        <Terms label={name} {kind} bind:values={() => filters.term.filter((id) => app.terms.find((term) => term.id === id)?.kind === kind), (ids) => (filters.term = [...filters.term.filter((id) => app.terms.find((term) => term.id === id)?.kind !== kind), ...ids])} />
    {/snippet}
    {#if meaning?.on || filters.about}
      <!-- Used once typing is finished, because every search by meaning goes to the provider. -->
      <label class="field mb-1"><span>What they have done, in your own words</span><input value={filters.about} onchange={(event) => (filters.about = event.currentTarget.value)} maxlength="300" placeholder="Turned around a struggling manufacturer" /></label>
      <p class="hint mb-5">Finds the closest profiles by meaning. {#if meaning?.on}These words are sent to {meaning.provider}.{#if meaning.waiting}{' '}{meaning.waiting === 1 ? '1 candidate is' : `${meaning.waiting.toLocaleString()} candidates are`} still being prepared.{/if}{:else}It is off now, because it needs a cloud AI provider.{/if}</p>
    {/if}
    <div class="grid gap-5 md:grid-cols-2 xl:grid-cols-3">
      <div>
        <label class="field"><span>Title</span><input bind:value={filters.title} /></label>
        <label class="tick"><input type="checkbox" bind:checked={filters.past_titles} />Include earlier jobs</label>
      </div>
      <label class="field"><span>Employer, now or before</span><input bind:value={filters.employer} /></label>
      <label class="field"><span>City, state or country</span><input bind:value={filters.location} /></label>
      {#each KINDS.slice(0, 3) as [kind, name] (kind)}{@render terms(kind, name)}{/each}
    </div>
    <fieldset class="mt-5"><legend class="font-medium">Status (any of these)</legend>
      <div class="flex flex-wrap gap-x-6">{#each options(relationship) as [code, name] (code)}<label class="tick"><input type="checkbox" value={code} bind:group={filters.status} />{name}</label>{/each}</div>
    </fieldset>
    {#if app.tags.length}
      <div class="mt-4 max-w-xl"><Words label="Tags (all of these)" existing suggestions={tagsInUse()} bind:values={() => app.tags.filter((tag) => filters.tag.includes(tag.id)).map((tag) => tag.name), (names) => (filters.tag = app.tags.filter((tag) => names.includes(tag.name)).map((tag) => tag.id))} /></div>
    {/if}
    <details class="mt-4" open={untrack(() => rare)}><summary class="link">More filters</summary>
    <div class="grid gap-5 pt-3 md:grid-cols-2 xl:grid-cols-3">
      {#each KINDS.slice(3) as [kind, name] (kind)}{@render terms(kind, name)}{/each}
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
    <fieldset class="mt-4"><legend class="font-medium">Also</legend>
      <div class="flex flex-wrap gap-x-6">
        <label class="tick"><input type="checkbox" bind:checked={filters.ma} />M&A experience in a job</label>
        <label class="tick"><input type="checkbox" bind:checked={filters.board} />Board exposure in a job</label>
        <label class="tick"><input type="checkbox" bind:checked={filters.hide_archived} />Hide archived</label>
      </div>
    </fieldset>
    </details>
    <button type="button" class="btn-quiet mt-4" disabled={!used} onclick={() => (filters = { ...blank(), q: filters.q, scope: filters.scope, group: filters.group, sort: filters.sort })}>Clear filters</button>
  </section>
{/if}

{#if problem}<p class="error mb-4" role="alert">{problem}</p>{/if}
{#if result}
  <div class="mb-3 flex flex-wrap items-center gap-3">
    <p class="mr-auto" aria-live="polite">{busy ? 'Searching…' : result.total === 1 ? '1 candidate' : `${result.total.toLocaleString()} candidates`}</p>
    {#if app.people.length > 1 && !choosing}
      <select class="w-auto! max-w-full" aria-label="Whose candidates" value={whose} onchange={(event) => show(event.currentTarget.value)}>
        <option value="">Mine and shared</option><option value="mine">Mine</option><option value="shared">Shared by others</option>
        {#each myGroups() as group (group.id)}<option value="group:{group.id}">In {group.name}</option>{/each}
        {#if filters.group && !myGroups().some((group) => group.id === filters.group)}<option value="group:{filters.group}">In a group you are not in</option>{/if}
        {#if can('manage_users')}<option value="held">Holding area</option>{/if}
      </select>
    {/if}
    <label class="flex items-center gap-2"><span class="hint whitespace-nowrap">Sort by</span>
      <select bind:value={filters.sort}>
        <option value="">{filters.q || filters.about ? 'Best match' : 'Newest'}</option>
        {#if filters.q || filters.about}<option value="added">Newest</option>{/if}
        <option value="name">Last name</option><option value="title">Title</option><option value="employer">Employer</option><option value="last_contact">Last contact</option>
      </select>
    </label>
    {#if can('edit') && !choosing}<button type="button" class="btn-quiet" disabled={!result.total} onclick={choose}>Select</button>{/if}
    {#if can('export')}<button type="button" class="btn-quiet" disabled={!result.total} onclick={() => (exporting = true)}>Export</button>{/if}
  </div>
  {#if choosing}
    <section class="panel sticky top-2 z-10 mb-3 flex flex-wrap items-center gap-3 py-3!" aria-label="Selected candidates">
      <p class="mr-auto" aria-live="polite"><span class="font-medium">{(all ? result.total : picked.length).toLocaleString()} selected.</span> <span class="hint">{held ? 'From the holding area.' : 'Only candidates you own are listed.'}</span></p>
      <label class="tick"><input type="checkbox" bind:checked={all} disabled={busy || !result.total} />All {result.total.toLocaleString()} in this search</label>
      <Chosen selection={all ? { filters: body(filters) as unknown as Schemas['CandidateFilters'] } : { candidate_ids: picked }} count={busy ? 0 : all ? result.total : picked.length} {held} ondone={finished} />
      <button type="button" class="btn-quiet" onclick={stop}>Cancel</button>
    </section>
  {/if}
  <ul class={['rows panel py-2!', (busy) && 'opacity-60']}>
    {#each result.items as row (row.id)}
      <li class="relative flex gap-3 py-4">
        {#if choosing}<label class="relative z-1 -my-1 grid size-11 flex-none cursor-pointer place-items-center"><input type="checkbox" aria-label="Select {row.display_name}" value={row.id} disabled={all} checked={all || picked.includes(row.id)} onchange={(event) => (picked = event.currentTarget.checked ? [...picked, row.id] : picked.filter((id) => id !== row.id))} /></label>{/if}
        <div class="grid min-w-0 flex-1 gap-x-6 gap-y-1 md:grid-cols-[1fr_13rem_9rem]">
        <div class="min-w-0">
          <a href="#/candidate/{row.id}" class="font-medium after:absolute after:inset-0 hover:underline">{row.display_name}</a> <OnSlates name={row.display_name} slates={row.slates} />
          <p class="wrap-anywhere">{job(row) || 'No current job'}</p>
          {#if row.location}<p class="hint">{row.location}</p>{/if}
          {#each row.evidence as quote, index (index)}
            <p class="mt-1 text-[0.95rem] text-muted wrap-anywhere">{#if quote.where}<span class="font-medium">{quote.where}:</span>{' '}{/if}{#each quote.pieces as piece, place (place)}{#if piece.match}<mark>{piece.text}</mark>{:else}{piece.text}{/if}{/each}</p>
          {/each}
        </div>
        <div class="flex flex-wrap content-start gap-1.5"><span class="chip">{relationship[row.relationship_status]}</span>{#if row.archived_at}<span class="chip bg-[#eee]! text-muted!">Archived</span>{/if}{#each row.tags.slice(0, TAGS) as tag (tag)}<span class="hint self-center wrap-anywhere">#{tag}</span>{/each}{#if row.tags.length > TAGS}<span class="hint self-center">and {row.tags.length - TAGS} more</span>{/if}</div>
        <div class="hint">{#if app.people.length > 1}<p>{row.is_mine ? (row.is_shared ? 'Mine, shared' : 'Private') : held ? `Left by ${row.owner}` : `Shared by ${row.owner}`}</p>{/if}<p>{row.last_contact_on ? `Last contact ${day(row.last_contact_on)}` : 'No contact yet'}</p></div>
        </div>
      </li>
    {:else}
      <li class="py-6 text-muted">{used || filters.q || filters.scope || filters.group ? 'Nobody matches. Try fewer words or filters.' : 'No candidates yet.'}</li>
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
