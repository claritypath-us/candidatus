<script lang="ts">
  import { onMount } from 'svelte';
  import { api, message, type Schemas } from '../api';
  import { span } from '../format';
  import { access, options } from '../labels';
  import Confirm from '../parts/Confirm.svelte';
  import Give from '../parts/Give.svelte';
  import { go } from '../route.svelte';
  import { app, attempt, can, myGroups } from '../state.svelte';
  import ProjectForm from './ProjectForm.svelte';
  import SlateForm from './SlateForm.svelte';

  /** One project with its slates, and who may open it. */
  interface Props { id: string }
  const { id }: Props = $props();
  type Project = Schemas['ProjectOut'];
  let project = $state.raw<Project | null>(null);
  let problem = $state('');
  let open = $state<'edit' | 'slate' | 'delete' | 'give' | null>(null);

  const load = async () => { project = await api.get<Project>(`/projects/${id}`); };
  onMount(async () => { try { await load(); } catch (error) { problem = message(error); } });

  const groups = (one: Project) => [
    ...myGroups().map((group) => ({ id: group.id, name: group.name, left: false })),
    ...one.shares.filter((row) => !myGroups().some((group) => group.id === row.group_id)).map((row) => ({ id: row.group_id, name: row.name, left: true })),
  ];
  const share = async (sharing: string, group: string | null) => {
    if (!await attempt(async () => { project = await api.put<Project>(`/projects/${id}/sharing`, { sharing, group_id: group }); }, 'Saved. Private candidates on its slates stay hidden from others.')) await attempt(load);
  };
  const give = async (to: { id: string; name: string }) => {
    if (await attempt(() => api.put(`/projects/${id}/owner`, { owner_id: to.id }), `${to.name} owns this project now.`)) {
      open = null;
      try { await load(); } catch { go('/projects'); }
    }
  };
</script>

{#if problem}<p class="error" role="alert">{problem}</p><a class="link" href="#/projects">Back to projects</a>
{:else if !project}<p class="text-muted">Loading…</p>
{:else}
  {const one = $derived(project)}
  <a class="link" href="#/projects">Projects</a>
  <header class="mb-6 flex flex-wrap items-start justify-between gap-4">
    <div class="min-w-0">
      <h1 class="wrap-anywhere">{one.name}</h1>
      <p class="text-muted">{[one.client, span(one.starts_on, one.finishes_on)].filter(Boolean).join(' · ')}{#if one.closed_at}{' '}<span class="chip">Closed</span>{/if}</p>
    </div>
    {#if one.can_edit}<button type="button" class="btn-quiet" onclick={() => (open = 'edit')}>Edit project</button>{/if}
  </header>
  <div class="grid items-start gap-6 xl:grid-cols-[1fr_20rem]">
    <div class="min-w-0 space-y-6">
      {#if one.description}<section class="panel"><h2 class="mb-2">About</h2><p class="wrap-anywhere whitespace-pre-wrap">{one.description}</p></section>{/if}
      <section class="panel">
        <div class="flex min-h-11 items-center justify-between gap-3"><h2>Slates</h2>{#if one.can_edit}<button type="button" class="btn" onclick={() => (open = 'slate')}>Add slate</button>{/if}</div>
        <ul class="rows mt-2">
          {#each one.slates as slate (slate.id)}
            <li><a class="flex items-center justify-between gap-4 py-3 hover:underline" href="#/slate/{slate.id}"><span class="min-w-0"><span class="font-medium wrap-anywhere">{slate.title}</span>{#if slate.role}<span class="hint block wrap-anywhere">{slate.role}</span>{/if}</span><span class="hint whitespace-nowrap">{slate.candidates.toLocaleString()} {slate.candidates === 1 ? 'candidate' : 'candidates'}</span></a></li>
          {:else}<li class="py-3 text-muted">No slates yet. Add one for each position you are filling.</li>{/each}
        </ul>
      </section>
    </div>
    <section class="panel">
      <h2 class="mb-2">Who can open this</h2>
      {#if one.is_mine}
        <div class="space-y-3">
          {#each groups(one) as group (group.id)}
            {const now = $derived(one.shares.find((row) => row.group_id === group.id)?.access ?? 'private')}
            <label class="field"><span>{group.name}{group.left ? ' (you left this group)' : ''}</span><select value={now} onchange={(event) => share(event.currentTarget.value, group.id)}>{#each options(access) as [code, name] (code)}<option value={code} disabled={group.left && code !== 'private' && code !== now}>{name}</option>{/each}</select></label>
          {/each}
          <label class="field"><span>Everyone here</span><select value={one.sharing} onchange={(event) => share(event.currentTarget.value, null)}>{#each options(access) as [code, name] (code)}<option value={code}>{name}</option>{/each}</select></label>
        </div>
        <p class="hint mt-3">This covers slates, notes and files. Candidates keep their own sharing.</p>
      {:else}<p>{one.is_held ? `Left by ${one.owner.name}. Only administrators can open it.` : `Shared by ${one.owner.name}. ${one.can_edit ? 'You can look and edit.' : 'You can look, but not edit.'}`}</p>{/if}
      <div class="mt-4 flex flex-col items-start gap-2">
        {#if one.can_edit}<button type="button" class="btn-quiet" onclick={() => attempt(async () => { project = await api.post<Project>(`/projects/${id}/${one.closed_at ? 'reopen' : 'close'}`); }, one.closed_at ? 'Open again.' : 'Closed. Everything in it is kept.')}>{one.closed_at ? 'Open again' : 'Close project'}</button>{/if}
        {#if can('edit') && (one.is_mine || one.is_held)}
          {#if app.people.some((person) => person.is_active && (one.is_held || person.id !== app.me?.id))}<button type="button" class="link" onclick={() => (open = 'give')}>Give to someone{one.is_held ? '' : ' else'}</button>{/if}
          <button type="button" class="link text-alert!" onclick={() => (open = 'delete')}>Delete project</button>
        {/if}
      </div>
    </section>
  </div>

  {#if open === 'edit'}<ProjectForm project={one} onclose={() => (open = null)} onsaved={(saved) => { project = saved; open = null; }} />
  {:else if open === 'slate'}<SlateForm project={id} onclose={() => (open = null)} onsaved={(slate) => go(`/slate/${slate}`)} />
  {:else if open === 'give'}<Give title="Give this project to someone{one.is_held ? '' : ' else'}" self={one.is_held} note="They decide from then on who can open it. Candidates on its slates keep their owners." onyes={give} onclose={() => (open = null)} />
  {:else if open === 'delete'}<Confirm title="Delete this project?" text="Its slates, with all their notes and files, are deleted for good. Candidates stay. To keep it for later, close it instead." phrase={one.name} action="Delete project" onclose={() => (open = null)}
    onyes={async () => { if (await attempt(() => api.delete(`/projects/${id}`), 'Project deleted.')) go('/projects'); }} />{/if}
{/if}
