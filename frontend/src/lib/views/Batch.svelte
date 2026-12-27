<script lang="ts">
  import { untrack } from 'svelte';
  import { api, message, type Schemas } from '../api';
  import { moment } from '../format';
  import { active, count, finished } from '../imports';
  import { item as names } from '../labels';
  import Confirm from '../parts/Confirm.svelte';
  import Pages from '../parts/Pages.svelte';
  import { attempt } from '../state.svelte';

  /** One import: how far it is, what needs a person, and every file or row in it. */
  interface Props { id: string }
  const { id }: Props = $props();
  type Status = Schemas['ItemStatus'];
  type Item = Schemas['ImportItemOut'];

  const ORDER: Status[] = ['review', 'failed', 'waiting', 'reading', 'done', 'duplicate', 'refused', 'skipped', 'cancelled'];

  let batch = $state.raw<Schemas['ImportOut'] | null>(null);
  let list = $state.raw<Schemas['ImportItemPage'] | null>(null);
  let shown = $state<Status | 'all' | 'matches'>('all');
  let page = $state(1);
  let problem = $state('');
  let asking = $state<'cancel' | 'skip' | null>(null);
  let working = $state(false);

  const thing = $derived(batch?.is_list ? 'row' : 'file');
  const some = (amount: number) => `${amount.toLocaleString()} ${amount === 1 ? thing : `${thing}s`}`;
  const query = $derived(`page=${page}${shown === 'matches' ? '&possible_duplicates=true' : shown === 'all' ? '' : `&status=${shown}`}`);
  const tabs = $derived.by(() => {
    const now = batch;
    if (!now) return [];
    const found: [Status | 'all' | 'matches', string, number][] = [['all', 'All', now.total]];
    if (now.possible_duplicates && !now.is_list) found.push(['matches', 'Maybe already here', now.possible_duplicates]);
    for (const status of ORDER) if (count(now, status) || shown === status) found.push([status, names[status], count(now, status)]);
    return found;
  });

  const load = async () => {
    const wanted = query;
    try {
      const [now, items] = await Promise.all([api.get<Schemas['ImportOut']>(`/imports/${id}`), api.get<Schemas['ImportItemPage']>(`/imports/${id}/items?${wanted}`)]);
      if (wanted !== query) return;
      batch = now;
      list = items;
      problem = '';
      if (page > 1 && !items.items.length) page = 1;
    } catch (error) { problem = message(error); }
  };
  $effect(() => { void query; untrack(() => void load()); });
  $effect(() => {
    const timer = setInterval(() => { if (!document.hidden && batch && active(batch)) void load(); }, 3000);
    return () => clearInterval(timer);
  });

  const act = async (action: string, done?: string) => {
    working = true;
    const ok = await attempt(async () => { batch = await api.post<Schemas['ImportOut']>(`/imports/${id}/${action}`); }, done);
    if (ok) await load();
    working = false;
    return ok;
  };
  const decide = async (row: Item, path: string, body: object, done: string) => {
    working = true;
    if (await attempt(() => api.post(`/import-items/${row.id}/${path}`, body), done)) await load();
    working = false;
  };
  const yes = async () => {
    const ok = asking === 'cancel' ? await act('cancel', 'Import cancelled.') : await act('skip', 'Left out.');
    if (ok) asking = null;
  };
  const link = (row: Item) => row.candidate_id ? `#/candidate/${row.candidate_id}` : row.document_id ? `#/resume/${row.document_id}?batch=${id}` : undefined;
</script>

{#if problem}<p class="error mb-4" role="alert">{problem}</p>{/if}
{#if batch && list}
  {const now = $derived(batch)}
  {const left = $derived(count(now, 'waiting', 'reading'))}
  <a class="link" href="#/new">Back to Add candidates</a>
  <header class="mb-5 flex flex-wrap items-start justify-between gap-4">
    <div class="min-w-0">
      <h1 class="wrap-anywhere">{now.name}</h1>
      <p class="text-muted">Started {moment(now.created_at)} by {now.created_by}</p>
    </div>
    <div class="flex flex-wrap gap-3">
      {#if left && now.state === 'running'}<button type="button" class="btn-quiet" disabled={working} onclick={() => act('pause')}>Pause</button>
      {:else if now.state === 'paused'}<button type="button" class="btn" disabled={working} onclick={() => act('resume')}>Continue</button>{/if}
      {#if left && now.state !== 'cancelled'}<button type="button" class="btn-quiet" onclick={() => (asking = 'cancel')}>Cancel import</button>{/if}
      {#if count(now, 'failed') && now.state !== 'cancelled'}<button type="button" class="btn-quiet" disabled={working} onclick={() => act('retry')}>Try failed ones again</button>{/if}
    </div>
  </header>

  <section class="panel mb-6 space-y-3" aria-label="Progress">
    <p class="font-medium" role="status">
      {#if left}{now.state === 'paused' ? 'Paused at' : 'Done with'} {finished(now).toLocaleString()} of {some(now.total)}{:else if now.state === 'cancelled'}Cancelled{:else}Finished: {some(now.total)}{/if}
    </p>
    <progress max={now.total || 1} value={finished(now)} aria-label="Progress"></progress>
    {#if count(now, 'review') && !now.is_list}
      <p>{count(now, 'review') === 1 ? '1 profile is' : `${count(now, 'review').toLocaleString()} profiles are`} ready to check. Nothing is saved until you have checked it.</p>
      <button type="button" class="btn" onclick={async () => { await attempt(async () => { const first = await api.get<Schemas['ImportItemPage']>(`/imports/${id}/items?status=review`); const key = first.items[0]?.document_id; if (key) location.hash = `#/resume/${key}?batch=${id}`; }); }}>Check them one by one</button>
    {:else if count(now, 'review')}
      <p>{count(now, 'review') === 1 ? '1 person' : `${count(now, 'review').toLocaleString()} people`} may already be in your database. Choose what to do with each one below, or leave them all out.</p>
      <button type="button" class="btn-quiet" onclick={() => (asking = 'skip')}>Leave them all out</button>
    {/if}
    {#if left && now.state === 'running'}<p class="hint">This goes on in the background, so you can leave this page.</p>{/if}
  </section>

  <div class="mb-4 flex flex-wrap gap-2" role="group" aria-label="Show">
    {#each tabs as [key, name, amount] (key)}<button type="button" class={['btn-quiet', shown === key && 'border-sage! bg-mint!']} aria-pressed={shown === key} onclick={() => { shown = key; page = 1; }}>{name} <span class="text-muted">{amount.toLocaleString()}</span></button>{/each}
  </div>

  <ul class="rows panel py-2!">
    {#each list.items as row (row.id)}
      <li class="flex flex-wrap items-center gap-x-4 gap-y-1 py-3">
        <div class="min-w-0 flex-1 basis-72">
          <p class="font-medium wrap-anywhere">{row.person ?? row.name}</p>
          {#if row.person}<p class="hint wrap-anywhere">{[row.detail, row.name].filter(Boolean).join(', ')}</p>{/if}
          {#if row.error}<p class="error wrap-anywhere">{row.error}</p>{/if}
          {#each row.matches as match (match.id)}
            <div class="flex flex-wrap items-center gap-x-3"><span class="chip">{match.reason}</span><a class="link" href="#/candidate/{match.id}">{match.display_name}</a><span class="hint">{[match.current_title, match.current_employer].filter(Boolean).join(' at ')}</span>
              {#if now.is_list && match.can_edit}<button type="button" class="btn-quiet" disabled={working} aria-label="Same person: fill gaps on {match.display_name}" onclick={() => decide(row, 'save', { candidate_id: match.id }, `Gaps filled on ${match.display_name}.`)}>Same person</button>{/if}
            </div>
          {/each}
          {#each row.similar as other (other.id)}<div class="flex flex-wrap items-center gap-x-3"><span class="chip">{other.reason}</span><span class="hint wrap-anywhere">{other.filename}, also waiting</span></div>{/each}
        </div>
        <span class="chip">{names[row.status]}</span>
        {#if row.status === 'review' && now.is_list}
          <button type="button" class="btn-quiet" disabled={working} aria-label="Add {row.person} as someone new" onclick={() => decide(row, 'save', {}, 'Added.')}>Someone new</button>
          <button type="button" class="link" disabled={working} aria-label="Leave out {row.person}" onclick={() => decide(row, 'skip', {}, 'Left out.')}>Leave out</button>
        {:else if link(row)}<a class={row.status === 'review' ? 'btn' : 'btn-quiet'} href={link(row)} aria-label="{row.status === 'review' ? 'Check' : 'Open'} {row.name}">{row.status === 'review' ? 'Check' : 'Open'}</a>{/if}
      </li>
    {:else}<li class="py-6 text-muted">Nothing here.</li>{/each}
  </ul>
  <Pages bind:page total={list.total} size={list.page_size} />
{:else if !problem}<p class="text-muted">Loading…</p>{/if}

{#if asking === 'cancel' && batch}<Confirm title="Cancel this import?" text={batch.is_list ? 'Rows that are not added yet will be left out. People who were already added stay.' : 'Files that have not been read yet will be deleted from CANDIDATUS. Your own copies, and everything already read, stay.'} action="Cancel import" onyes={yes} onclose={() => (asking = null)} />
{:else if asking === 'skip'}<Confirm title="Leave them all out?" text="These rows will not be added, and nobody in your database is changed." action="Leave out" onyes={yes} onclose={() => (asking = null)} />{/if}
