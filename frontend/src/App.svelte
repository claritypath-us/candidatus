<script lang="ts">
  import { onMount } from 'svelte';
  import { route } from './lib/route.svelte';
  import { app, leave, resume } from './lib/state.svelte';
  import Add from './lib/views/Add.svelte';
  import Batch from './lib/views/Batch.svelte';
  import Candidate from './lib/views/Candidate.svelte';
  import CandidateForm from './lib/views/CandidateForm.svelte';
  import Candidates from './lib/views/Candidates.svelte';
  import Dashboard from './lib/views/Dashboard.svelte';
  import Duplicates from './lib/views/Duplicates.svelte';
  import Holding from './lib/views/Holding.svelte';
  import ImportList from './lib/views/ImportList.svelte';
  import Merge from './lib/views/Merge.svelte';
  import Project from './lib/views/Project.svelte';
  import Projects from './lib/views/Projects.svelte';
  import Review from './lib/views/Review.svelte';
  import Settings from './lib/views/Settings.svelte';
  import SignIn from './lib/views/SignIn.svelte';
  import SignInLink from './lib/views/SignInLink.svelte';
  import Slate from './lib/views/Slate.svelte';

  const NAV = [['', 'Dashboard'], ['projects', 'Projects'], ['candidates', 'Candidates'], ['settings', 'Settings']] as const;
  const parts = $derived(route().parts);
  const section = $derived(['candidate', 'new', 'resume', 'import', 'duplicates', 'merge'].includes(parts[0] ?? '') ? 'candidates' : ['project', 'slate'].includes(parts[0] ?? '') ? 'projects' : parts[0] === 'holding' ? 'settings' : (parts[0] ?? ''));

  /** The server sleeps when nobody uses it, so say why the first visit takes longer. */
  let slow = $state(false);
  onMount(() => {
    const timer = setTimeout(() => (slow = true), 2000);
    void resume().finally(() => clearTimeout(timer));
  });
</script>

<a href="#main" class="sr-only focus:not-sr-only" onclick={(event) => { event.preventDefault(); document.getElementById('main')?.focus(); }}>Skip to content</a>

<!-- Every ClarityPath app: its own logo top left, ClarityPath top right. -->
{#snippet bar()}
  <header class="mx-auto flex max-w-[96rem] items-center gap-3 px-4 py-3 lg:px-6">
    <a href="#/" class="mr-auto flex min-w-0 items-center gap-3" aria-label="CANDIDATUS, Executive Talent Vault">
      <img src="{import.meta.env.BASE_URL}icons/icon-192.png" alt="" class="size-12 rounded-xl" />
      <span class="leading-tight"><span class="block text-xl font-bold tracking-wide text-pine">CANDIDATUS</span><span class="hidden text-xs text-muted min-[400px]:block">Executive Talent Vault</span></span>
    </a>
    {#if app.me}<span class="hint hidden md:block">{app.me.name}</span><button type="button" class="btn-quiet px-3!" onclick={leave}>Sign out</button>{/if}
    <a href="https://claritypath.us" target="_blank" rel="noopener" class="flex min-h-11 items-center gap-2 text-sm font-medium text-pine" aria-label="ClarityPath website">
      <img src="{import.meta.env.BASE_URL}brand/emblem.png" alt="" class="size-11" /><span class="hidden sm:block">ClarityPath</span>
    </a>
  </header>
{/snippet}

{#if app.notice && !(app.notice.bad && app.dialogs)}
  <div class="fixed inset-x-4 bottom-4 z-20 mx-auto flex max-w-xl items-center gap-4 rounded-2xl px-5 py-3 shadow-lg {app.notice.bad ? 'bg-alert text-white' : 'bg-pine text-mint'}" role={app.notice.bad ? 'alert' : 'status'}>
    <p class="mr-auto">{app.notice.text}</p>
    <button type="button" class="min-h-11 underline" onclick={() => (app.notice = null)}>Close</button>
  </div>
{/if}

{#if !app.ready}
  <p class="p-10 text-center text-muted" role="status">{slow ? 'Waking up the server. The first visit after a quiet time takes a few seconds.' : 'Opening…'}</p>
{:else if parts[0] === 'link'}
  {@render bar()}<main id="main" tabindex="-1" class="mx-auto max-w-md px-4 py-10"><SignInLink token={parts[1] ?? ''} /></main>
{:else if !app.me}
  {@render bar()}<main id="main" tabindex="-1" class="mx-auto max-w-md px-4 py-10"><SignIn problem={parts[0] === 'sign-in' ? parts[1] : undefined} /></main>
{:else}
  {@render bar()}
  <div class="mx-auto max-w-[96rem] lg:flex lg:gap-8 lg:px-6">
    <nav class="flex gap-1 px-3 sm:px-4 lg:sticky lg:top-0 lg:w-48 lg:flex-none lg:flex-col lg:self-start lg:px-0 lg:py-6" aria-label="Main">
      {#each NAV as [path, name] (path)}
        <a href="#/{path}" aria-current={section === path ? 'page' : undefined} class="flex min-h-11 items-center rounded-xl px-2 text-[0.95rem] font-medium text-pine sm:px-3 sm:text-base hover:bg-mint aria-[current=page]:bg-[#dfeae4] lg:px-4">{name}</a>
      {/each}
    </nav>
    <main id="main" tabindex="-1" class="min-w-0 flex-1 px-4 py-6 outline-none lg:px-0 lg:py-8">
      {#if parts[0] === 'candidates'}<Candidates />
      {:else if parts[0] === 'new' && parts[1] === 'by-hand'}<CandidateForm />
      {:else if parts[0] === 'new' && parts[1] === 'list'}<ImportList />
      {:else if parts[0] === 'import' && parts[1]}{#key parts[1]}<Batch id={parts[1]} />{/key}
      {:else if parts[0] === 'duplicates'}<Duplicates />
      {:else if parts[0] === 'merge' && parts[1]}{#key parts.join('/')}<Merge kept={parts[1]} other={parts[2]} />{/key}
      {:else if parts[0] === 'new'}{const target = $derived(route().query.get('for') ?? undefined)}{#key target}<Add {target} />{/key}
      {:else if parts[0] === 'resume' && parts[1]}{#key parts[1]}<Review id={parts[1]} batch={route().query.get('batch') ?? undefined} />{/key}
      {:else if parts[0] === 'candidate' && parts[1]}{#key parts[1]}<Candidate id={parts[1]} screen={parts[2] ?? 'profile'} />{/key}
      {:else if parts[0] === 'projects'}<Projects held={route().query.get('held') === 'true'} />
      {:else if parts[0] === 'project' && parts[1]}{#key parts[1]}<Project id={parts[1]} />{/key}
      {:else if parts[0] === 'slate' && parts[1]}{#key parts[1]}<Slate id={parts[1]} />{/key}
      {:else if parts[0] === 'holding'}<Holding />
      {:else if parts[0] === 'settings'}<Settings />
      {:else}<Dashboard />{/if}
    </main>
  </div>
{/if}
