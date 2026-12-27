<script lang="ts">
  import { onMount } from 'svelte';
  import { api, message, type Schemas } from '../api';
  import { attempt } from '../state.svelte';

  /** Chooses which AI model reads resumes. */
  let options = $state.raw<Schemas['AiOptions'] | null>(null);
  let provider = $state('');
  let model = $state('');
  let models = $state.raw<string[]>([]);
  let problem = $state('');
  let loading = $state(false);
  let agreed = $state(false);
  let meaning = $state.raw<Schemas['MeaningStatus'] | null>(null);

  const chosen = $derived(options?.providers.find((row) => row.id === provider));
  const favourites = $derived(chosen?.preferred_models.filter((name) => models.includes(name)) ?? []);
  const others = $derived(models.filter((name) => !favourites.includes(name)));
  const changed = $derived(!!options && (provider !== options.provider || model !== options.model));

  const list = async () => {
    const wanted = provider;
    loading = true;
    problem = '';
    models = [];
    agreed = false;
    try {
      const found = await api.get<string[]>(`/ai/${wanted}/models`);
      if (wanted === provider) { models = found; if (!found.includes(model)) model = favourites[0] ?? found[0] ?? ''; }
    } catch (error) { if (wanted === provider) problem = message(error); }
    if (wanted === provider) loading = false;
  };
  onMount(async () => {
    try {
      options = await api.get<Schemas['AiOptions']>('/ai');
      ({ provider, model } = options);
      meaning = await api.get<Schemas['MeaningStatus']>('/search/meaning');
      await list();
    } catch (error) { problem = message(error); }
  });
  const save = async (event: SubmitEvent) => {
    event.preventDefault();
    if (await attempt(() => api.put('/ai', { provider, model, allow_cloud: agreed }), 'New resumes will be read by this model.') && options) { options = { ...options, provider, model }; await attempt(async () => { meaning = await api.get<Schemas['MeaningStatus']>('/search/meaning'); }); }
  };
</script>

<form class="panel space-y-5" onsubmit={save}>
  <div><h2>AI for reading resumes</h2><p class="hint">Used for every resume uploaded from now on, and for search questions.</p></div>
  {#if options}
    <div class="grid gap-5 sm:grid-cols-2">
      <label class="field"><span>Provider</span><select bind:value={provider} onchange={list}>{#each options.providers as row (row.id)}<option value={row.id}>{row.name}{row.cloud ? ' – cloud' : ''}</option>{/each}</select></label>
      <label class="field"><span>Model</span><select bind:value={model} disabled={!models.length}>
        {#if !models.length}<option value={model}>{loading ? 'Loading…' : 'None available'}</option>{/if}
        {#if favourites.length}<optgroup label="Your picks">{#each favourites as name (name)}<option value={name}>{name}</option>{/each}</optgroup>{/if}
        {#if others.length}<optgroup label="Everything else">{#each others as name (name)}<option value={name}>{name}</option>{/each}</optgroup>{/if}
      </select></label>
    </div>
    {#if chosen?.cloud && models.length}
      <label class="tick"><input type="checkbox" bind:checked={agreed} />I agree that the text of every new resume is sent to {chosen.name}, as are search questions. For search by meaning, profiles without notes and contact details are sent to {meaning?.provider ?? 'a cloud provider'}.</label>
    {:else if chosen && !chosen.cloud}<p class="hint">Resumes stay on your own server.</p>{/if}
  {/if}
  {#if meaning}
    <div class="border-t border-line pt-4"><h3>Search by meaning</h3>
      <p class="hint">{#if meaning.on}On. Profiles, without notes and contact details, and what you search for are sent to {meaning.provider} and read by {meaning.model}. {meaning.waiting ? `Still to prepare: ${meaning.waiting.toLocaleString()}.` : 'Every candidate is ready.'}{:else}Off. It works only while a cloud provider reads resumes, so nothing leaves this server without your choice.{/if}</p>
    </div>
  {/if}
  {#if problem}<p class="error" role="alert">{problem}</p>{/if}
  <button class="btn" disabled={!changed || !models.length || (chosen?.cloud && !agreed)}>Use this model</button>
</form>
