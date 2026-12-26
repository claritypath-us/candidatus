<script lang="ts">
  import { untrack } from 'svelte';
  import { api, type Schemas } from '../api';
  import Dialog from '../parts/Dialog.svelte';
  import { attempt } from '../state.svelte';

  /** Adds or edits, on a saved profile or (`onlocal`) in a resume review, a degree, certification or license. */
  interface Props { candidate?: string; entry?: Schemas['EducationOut'] | Schemas['DraftEducation'] | undefined; onsaved?: (person: Schemas['CandidateOut']) => void; onlocal?: (values: Schemas['EducationIn']) => void; onclose: () => void }
  const { candidate, entry, onsaved, onlocal, onclose }: Props = $props();
  /** The saved entry's id; an entry from a resume has none yet. */
  const saved = $derived(entry && 'id' in entry ? entry.id : null);

  const start = (): Schemas['EducationIn'] => {
    if (!entry) return { is_certification: false };
    const { id: _id, verification: _verification, source: _source, doubts: _doubts, ...values } = { id: '', verification: '', source: null, doubts: [], ...entry };
    return values;
  };
  let form = $state(untrack(start));
  let busy = $state(false);

  const submit = async (event: SubmitEvent) => {
    event.preventDefault();
    if (onlocal) { onlocal($state.snapshot(form)); onclose(); return; }
    busy = true;
    const path = `/candidates/${candidate}/education`;
    const data = $state.snapshot(form);
    const ok = await attempt(async () => onsaved?.(saved ? await api.put<Schemas['CandidateOut']>(`${path}/${saved}`, data) : await api.post<Schemas['CandidateOut']>(path, data)), 'Education saved.');
    busy = false;
    if (ok) onclose();
  };
</script>

<Dialog title={saved || onlocal ? 'Edit education' : 'Add education'} {onclose}>
  <form onsubmit={submit} class="space-y-5">
    <label class="tick"><input type="checkbox" bind:checked={form.is_certification} />This is a certification or license</label>
    <label class="field"><span>{form.is_certification ? 'Certification or license' : 'Degree'}</span><input bind:value={form.degree} maxlength="300" /></label>
    <label class="field"><span>{form.is_certification ? 'Issued by' : 'School'}</span><input bind:value={form.institution} maxlength="300" /></label>
    <div class="grid gap-5 sm:grid-cols-2">
      <label class="field"><span>Field of study</span><input bind:value={form.field_of_study} maxlength="300" /></label>
      <label class="field"><span>Year</span><input type="number" min="1900" max="2100" bind:value={form.graduation_year} /></label>
    </div>
    <button class="btn" disabled={busy}>{busy ? 'Saving…' : 'Save education'}</button>
  </form>
</Dialog>
