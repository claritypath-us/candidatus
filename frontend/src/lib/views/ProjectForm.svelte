<script lang="ts">
  import { untrack } from 'svelte';
  import { api, type Schemas } from '../api';
  import Dialog from '../parts/Dialog.svelte';
  import { attempt } from '../state.svelte';

  /** Creates a project, or changes the details of one. */
  interface Props { project?: Schemas['ProjectOut']; onsaved: (project: Schemas['ProjectOut']) => void; onclose: () => void }
  const { project, onsaved, onclose }: Props = $props();
  let form = $state(untrack(() => ({ name: project?.name ?? '', client: project?.client ?? '', description: project?.description ?? '', starts_on: project?.starts_on ?? '', finishes_on: project?.finishes_on ?? '' })));
  let busy = $state(false);

  const save = async (event: SubmitEvent) => {
    event.preventDefault();
    busy = true;
    const body = { ...form, starts_on: form.starts_on || null, finishes_on: form.finishes_on || null };
    let saved: Schemas['ProjectOut'] | undefined;
    if (await attempt(async () => { saved = await (project ? api.put<Schemas['ProjectOut']>(`/projects/${project.id}`, body) : api.post<Schemas['ProjectOut']>('/projects', body)); }, 'Project saved.') && saved) onsaved(saved);
    busy = false;
  };
</script>

<Dialog title={project ? 'Edit project' : 'New project'} {onclose}>
  <form onsubmit={save} class="space-y-5">
    <label class="field"><span>Project name</span><input bind:value={form.name} required maxlength="300" placeholder="Leadership team for Acme" /></label>
    <label class="field"><span>Client (optional)</span><input bind:value={form.client} maxlength="300" /></label>
    <div class="grid gap-4 sm:grid-cols-2">
      <label class="field"><span>Start date (optional)</span><input type="date" bind:value={form.starts_on} /></label>
      <label class="field"><span>Finish date (optional)</span><input type="date" bind:value={form.finishes_on} min={form.starts_on || undefined} /></label>
    </div>
    <label class="field"><span>About (optional)</span><textarea bind:value={form.description} maxlength="20000"></textarea></label>
    <button class="btn" disabled={busy}>{busy ? 'Saving…' : 'Save project'}</button>
  </form>
</Dialog>
