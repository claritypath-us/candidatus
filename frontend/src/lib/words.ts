/** A word that is already in use, and on how many candidates if that is known. */
export interface Suggestion { name: string; count?: number }

const same = (one: string, other: string) => one.trim().toLowerCase() === other.trim().toLowerCase();

/** Finds the suggestion with this name, whatever its capitals. */
export function known(name: string, suggestions: Suggestion[]): Suggestion | undefined {
  return suggestions.find((one) => same(one.name, name));
}

/** Shows a word with how often it is used, such as "python (1,134)". */
export function withCount(name: string, suggestions: Suggestion[]): string {
  const count = known(name, suggestions)?.count;
  return count === undefined ? name : `${name} (${count.toLocaleString()})`;
}

/** Lists what fits the typed letters: words that start with them first, then the most used. */
export function matching(typed: string, suggestions: Suggestion[], taken: string[], most = 8): Suggestion[] {
  const letters = typed.trim().toLowerCase();
  const starts = (one: Suggestion) => Number(one.name.toLowerCase().startsWith(letters));
  return suggestions
    .filter((one) => one.name.toLowerCase().includes(letters) && !taken.some((word) => same(word, one.name)))
    .sort((a, b) => starts(b) - starts(a) || (b.count ?? 0) - (a.count ?? 0) || a.name.localeCompare(b.name))
    .slice(0, most);
}

/** Adds typed words, separated by commas, in the spelling that is already in use. */
export function added(typed: string, values: string[], suggestions: Suggestion[], existing: boolean): string[] {
  const result = [...values];
  for (const part of typed.split(',').map((word) => word.trim()).filter(Boolean)) {
    const found = known(part, suggestions);
    if ((found || !existing) && !result.some((word) => same(word, part))) result.push(found?.name ?? part);
  }
  return result;
}
