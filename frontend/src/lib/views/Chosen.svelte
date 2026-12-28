<script lang="ts">
  import { api, type Schemas } from '../api';
  import { access, options } from '../labels';
  import Dialog from '../parts/Dialog.svelte';
  import Give from '../parts/Give.svelte';
  import Words from '../parts/Words.svelte';
  import AddToSlate from './AddToSlate.svelte';
  import { app, attempt, loadLists, myGroups, notify, tagsInUse } from '../state.svelte';

  /** What can be done with the candidates chosen in the list. `selection` is ids, or a whole search. */
  interface Props { selection: Partial<Schemas['TransferIn']>; count: number; held: boolean; ondone: () => void }
  const { selection, count, held, ondone }: Props = $props();

  let giving = $state(false);
  let sharing = $state(false);
  let tagging = $state(false);
  let slating = $state(false);
  let tags = $state<string[]>([]);
  let audience = $state('');
  let level = $state<Schemas['Sharing']>('view');
  let busy = $state(false);

  const people = (amount: number) => `${amount.toLocaleString()} ${amount === 1 ? 'candidate' : 'candidates'}`;
  const others = $derived(app.people.some((one) => one.is_active && (held || one.id !== app.me?.id)));

  const give = async (to: { id: string; name: string }) => {
    let moved = 0;
    if (await attempt(async () => { moved = (await api.post<Schemas['Changed']>('/candidates/transfer', { ...selection, owner_id: to.id })).candidates; })) {
      giving = false;
      notify(`${to.name} owns ${people(moved)} more now.`);
      ondone();
    }
  };
  const tag = async (remove: boolean) => {
    if (!tags.length) return;
    busy = true;
    let changed = 0;
    if (await attempt(async () => { changed = (await api.post<Schemas['Changed']>('/candidates/tags', { ...selection, tags, remove })).candidates; await loadLists(); })) {
      tagging = false;
      tags = [];
      notify(changed ? `Changed the tags of ${people(changed)}.` : 'Nothing had to change.');
      ondone();
    }
    busy = false;
  };
  const share = async (event: SubmitEvent) => {
    event.preventDefault();
    busy = true;
    let changed = 0;
    if (await attempt(async () => { changed = (await api.post<Schemas['Changed']>('/candidates/share', { ...selection, sharing: level, group_id: audience === 'everyone' ? null : audience })).candidates; })) {
      sharing = false;
      notify(changed ? `Changed who can open ${people(changed)}.` : 'Nothing had to change.');
      ondone();
    }
    busy = false;
  };
</script>

{#if selection.candidate_ids}<button type="button" class="btn-quiet" disabled={!count} onclick={() => (slating = true)}>Add to slate…</button>{/if}
<button type="button" class="btn-quiet" disabled={!count} onclick={() => (tagging = true)}>Tag…</button>
{#if others}<button type="button" class="btn-quiet" disabled={!count} onclick={() => (giving = true)}>Give to…</button>{/if}
{#if !held}<button type="button" class="btn-quiet" disabled={!count} onclick={() => (sharing = true)}>Share…</button>{/if}

{#if slating && selection.candidate_ids}<AddToSlate candidates={selection.candidate_ids} {ondone} onclose={() => (slating = false)} />{/if}
{#if tagging}
  <Dialog title="Tag {people(count)}" onclose={() => (tagging = false)}>
    <form onsubmit={(event) => { event.preventDefault(); void tag(false); }} class="space-y-5">
      <Words label="Tags" bind:values={tags} suggestions={tagsInUse()} hint="As many as you like. The number shows how many candidates have a tag." />
      <div class="flex flex-wrap gap-3"><button class="btn" disabled={busy}>Add these tags</button><button type="button" class="btn-quiet" disabled={busy} onclick={() => tag(true)}>Take these tags off</button></div>
    </form>
  </Dialog>
{/if}
{#if giving}
  <Give title="Give {people(count)} to someone{held ? '' : ' else'}" self={held} onyes={give} onclose={() => (giving = false)}
    note={held ? 'They will own these candidates, and decide who can open them. Every history records it.' : 'You will not be able to open the private ones any more. Every history records it.'} />
{/if}
{#if sharing}
  <Dialog title="Share {people(count)}" onclose={() => (sharing = false)}>
    <form onsubmit={share} class="space-y-5">
      <label class="field"><span>With</span><select bind:value={audience} required><option value="">Choose…</option>{#each myGroups() as group (group.id)}<option value={group.id}>{group.name}</option>{/each}<option value="everyone">Everyone here</option></select></label>
      <label class="field"><span>They</span><select bind:value={level}>{#each options(access) as [code, name] (code)}<option value={code}>{name}</option>{/each}</select></label>
      <p class="hint">{level === 'private' ? 'This stops the sharing with them. Other groups are not affected.' : 'They will see the whole profiles: contact details, notes, history and resumes.'}</p>
      <button class="btn" disabled={busy || !audience}>{busy ? 'Saving…' : level === 'private' ? 'Stop sharing' : 'Share'}</button>
    </form>
  </Dialog>
{/if}
