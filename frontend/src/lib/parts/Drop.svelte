<script lang="ts">
  import { api, message, uploadResume, uploadToBatch, type Schemas } from '../api';
  import { day } from '../format';
  import { go } from '../route.svelte';
  import { notify } from '../state.svelte';

  /** A place to drop or choose resumes. One file opens its review; several, or a ZIP, become a batch. */
  interface Props { target?: string | undefined; limit: number; onuploaded: () => void }
  const { target, limit, onuploaded }: Props = $props();

  let over = $state(false);
  let sending = $state('');
  let problems = $state<string[]>([]);
  let unfinished = $state('');

  const isZip = (file: File) => /\.zip$/i.test(file.name);
  const isHidden = (file: File) => /^(\.|~\$|thumbs\.db$|desktop\.ini$)/i.test(file.name);

  const one = async (file: File) => {
    sending = `Uploading ${file.name}…`;
    try {
      if (file.size > limit * 1024 * 1024) throw new Error(`This file is larger than ${limit} MB.`);
      const sent = await uploadResume(file, target);
      if (sent.duplicate) notify('This exact file was uploaded before, so here it is.');
      go(sent.document.candidate_id ? `/candidate/${sent.document.candidate_id}` : `/resume/${sent.document.id}`);
    } catch (error) { problems = [`${file.name}: ${message(error)}`]; }
  };
  const many = async (files: File[]) => {
    const folder = files[0]?.webkitRelativePath.split('/')[0];
    const name = files.length === 1 ? files[0]?.name.replace(/\.zip$/i, '') : folder || `${files.length} files, ${day(new Date().toISOString())}`;
    try {
      const batch = await api.post<Schemas['ImportOut']>('/imports', { name: name || 'Resumes' });
      for (const [index, file] of files.entries()) {
        sending = files.length > 1 ? `Uploading ${index + 1} of ${files.length}…` : `Uploading ${file.name}…`;
        try { await uploadToBatch(file, batch.id); }
        catch (error) { problems.push(`${file.name}: ${message(error)}`); }
      }
      if (problems.length) { unfinished = batch.id; onuploaded(); } else go(`/import/${batch.id}`);
    } catch (error) { problems = [message(error)]; }
  };
  const send = async (chosen: File[]) => {
    const files = chosen.filter((file) => !isHidden(file));
    if (sending || !files.length) return;
    problems = [];
    unfinished = '';
    const [first] = files;
    if (target && files.length > 1) problems = ['Add one resume at a time to a profile.'];
    else if (files.some((file) => /\.(csv|xlsx?|tsv)$/i.test(file.name))) problems = ['To add people from a spreadsheet, use “Import a spreadsheet” below.'];
    else if (first && files.length === 1 && (target || !isZip(first))) await one(first);
    else await many(files);
    sending = '';
  };
  const picked = (input: HTMLInputElement) => void send([...(input.files ?? [])]).then(() => (input.value = ''));
  const label = $derived(['focus-within:outline-3 focus-within:outline-offset-2 focus-within:outline-sage', sending && 'opacity-45']);
</script>

<svelte:window onbeforeunload={(event) => { if (sending) event.preventDefault(); }} />

<div
  role="group" aria-label="Upload resumes"
  class={['rounded-3xl border-2 border-dashed p-8 text-center transition-colors sm:p-14', over ? 'border-pine bg-mint' : 'border-sage bg-panel']}
  ondragover={(event) => { event.preventDefault(); over = true; }}
  ondragleave={() => (over = false)}
  ondrop={(event) => { event.preventDefault(); over = false; void send([...(event.dataTransfer?.files ?? [])]); }}
>
  <p class="text-xl font-medium" aria-live="polite">{sending || (target ? 'Drop a newer resume here' : 'Drop resumes here')}</p>
  <p class="hint mt-1 mb-5">{sending ? 'Keep this page open until the upload is done.' : `PDF, Word (DOCX), TXT, or a scan or photo (JPG, PNG), up to ${limit} MB each${target ? '' : '. Or a ZIP with many of them'}`}</p>
  <div class="flex flex-wrap justify-center gap-3">
    <label class={['btn', label]}>
      Choose files
      <input type="file" class="sr-only!" multiple={!target} disabled={!!sending} accept=".pdf,.docx,.txt,.jpg,.jpeg,.png{target ? '' : ',.zip'}" onchange={(event) => picked(event.currentTarget)} />
    </label>
    {#if !target}
      <label class={['btn-quiet max-sm:hidden', label]}>
        Choose a folder
        <input type="file" class="sr-only!" webkitdirectory disabled={!!sending} onchange={(event) => picked(event.currentTarget)} />
      </label>
    {/if}
  </div>
  {#if problems.length}<ul class="error mt-5 max-h-60 space-y-1 overflow-y-auto" role="alert">{#each problems as problem, index (index)}<li class="wrap-anywhere">{problem}</li>{/each}</ul>{/if}
  {#if unfinished}<a class="link" href="#/import/{unfinished}">Open the import with the other files</a>{/if}
</div>
