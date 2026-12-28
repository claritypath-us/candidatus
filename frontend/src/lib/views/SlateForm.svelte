<script lang="ts">
  import { untrack } from 'svelte';
  import { api, attachFiles, type Schemas } from '../api';
  import Attach from '../parts/Attach.svelte';
  import Dialog from '../parts/Dialog.svelte';
  import { attempt } from '../state.svelte';

  /** Adds a slate to a project, or changes the details of one. */
  interface Props { project?: string; slate?: Schemas['SlateOut']; onsaved: (id: string) => void; onclose: () => void }
  const { project, slate, onsaved, onclose }: Props = $props();
  let form = $state(untrack(() => ({ title: slate?.title ?? '', role: slate?.role ?? '', job_description: slate?.job_description ?? '' })));
  let files = $state.raw<File[]>([]);
  let busy = $state(false);

  const save = async (event: SubmitEvent) => {
    event.preventDefault();
    busy = true;
    let id = '';
    if (await attempt(async () => { id = (await (slate ? api.put<Schemas['SlateOut']>(`/slates/${slate.id}`, form) : api.post<Schemas['SlateOut']>(`/projects/${project}/slates`, form))).id; }, 'Slate saved.')) {
      const wanted = files;
      onsaved(id); // Closes this first, so that a problem with a file is shown on the page.
      if (wanted.length && await attempt(() => attachFiles('slate_id', id, wanted))) onsaved(id);
    }
    busy = false;
  };
</script>

<Dialog title={slate ? 'Edit slate' : 'New slate'} {onclose}>
  <form onsubmit={save} class="space-y-5">
    <label class="field"><span>Job title</span><input bind:value={form.title} required maxlength="300" placeholder="Chief Financial Officer" /></label>
    <label class="field"><span>Role (optional)</span><input bind:value={form.role} maxlength="300" placeholder="Leads finance and reports to the CEO" /></label>
    <label class="field"><span>Job description (optional)</span><textarea class="min-h-48!" bind:value={form.job_description} maxlength="20000"></textarea></label>
    {#if !slate}<Attach bind:files />{/if}
    <button class="btn" disabled={busy}>{busy ? 'Saving…' : 'Save slate'}</button>
  </form>
</Dialog>
