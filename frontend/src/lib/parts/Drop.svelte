<script lang="ts">
  import { message, uploadResume, type Schemas } from '../api';
  import { go } from '../route.svelte';
  import { notify } from '../state.svelte';

  /** A place to drop or choose resumes. One file opens its review; several go to the waiting list. */
  interface Props { target?: string | undefined; limit: number; onuploaded: () => void }
  const { target, limit, onuploaded }: Props = $props();

  let over = $state(false);
  let sending = $state('');
  let problems = $state<string[]>([]);

  const send = async (files: File[]) => {
    if (sending || !files.length) return;
    problems = [];
    let last: Schemas['Uploaded'] | null = null;
    for (const [index, file] of files.entries()) {
      sending = files.length > 1 ? `Uploading ${index + 1} of ${files.length}…` : `Uploading ${file.name}…`;
      try {
        if (file.size > limit * 1024 * 1024) throw new Error(`This file is larger than ${limit} MB.`);
        last = await uploadResume(file, target);
        if (last.duplicate && files.length > 1) problems.push(`${file.name}: this exact file was uploaded before.`);
      } catch (error) {
        problems.push(`${file.name}: ${message(error)}`);
      }
    }
    sending = '';
    if (files.length === 1 && last) {
      if (last.duplicate) notify('This exact file was uploaded before, so here it is.');
      go(last.document.candidate_id ? `/candidate/${last.document.candidate_id}` : `/resume/${last.document.id}`);
    } else onuploaded();
  };
</script>

<div
  role="group" aria-label="Upload resumes"
  class={['rounded-3xl border-2 border-dashed p-8 text-center transition-colors sm:p-14', over ? 'border-pine bg-mint' : 'border-sage bg-panel']}
  ondragover={(event) => { event.preventDefault(); over = true; }}
  ondragleave={() => (over = false)}
  ondrop={(event) => { event.preventDefault(); over = false; void send([...(event.dataTransfer?.files ?? [])]); }}
>
  <p class="text-xl font-medium">{sending || (target ? 'Drop a newer resume here' : 'Drop resumes here')}</p>
  <p class="hint mt-1 mb-5">PDF, Word (DOCX), TXT, or a scan or photo (JPG, PNG), up to {limit} MB each</p>
  <label class={['btn focus-within:outline-3 focus-within:outline-offset-2 focus-within:outline-sage', sending && 'opacity-45']}>
    Choose files
    <input type="file" class="sr-only!" multiple={!target} disabled={!!sending} accept=".pdf,.docx,.txt,.jpg,.jpeg,.png" onchange={(event) => { const input = event.currentTarget; void send([...(input.files ?? [])]).then(() => (input.value = '')); }} />
  </label>
  {#if problems.length}<ul class="error mt-5 space-y-1" role="alert">{#each problems as problem (problem)}<li class="wrap-anywhere">{problem}</li>{/each}</ul>{/if}
</div>
