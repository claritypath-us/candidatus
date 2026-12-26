/** A screen address such as `#/candidates?q=cfo`, split into parts. */
export interface Route {
  parts: string[];
  query: URLSearchParams;
}

/** Splits the part of an address after `#`. */
export function parse(hash: string): Route {
  const [path = '', query = ''] = hash.replace(/^#\/?/, '').split('?', 2);
  return { parts: path.split('/').filter(Boolean), query: new URLSearchParams(query) };
}

let current = $state.raw(parse(location.hash));
window.addEventListener('hashchange', () => {
  const next = parse(location.hash);
  if (next.parts.join('/') !== current.parts.join('/')) scrollTo(0, 0);
  current = next;
});

/** Returns the current screen address. */
export function route(): Route {
  return current;
}

/** Opens a screen. */
export function go(path: string): void {
  location.hash = `#${path}`;
}

/** Updates the address without adding a step to the browser's history. */
export function refine(path: string): void {
  history.replaceState(null, '', `#${path}`);
  current = parse(location.hash);
}
