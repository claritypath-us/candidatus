import { expect, it } from 'vitest';
import { added, matching, withCount } from './words';

const used = [{ name: 'Python', count: 1134 }, { name: 'Go', count: 3 }, { name: 'Micropython', count: 9000 }, { name: 'PyTorch', count: 40 }];

it('shows how often a tag is used', () => {
  expect(withCount('python', used)).toBe(`python (${(1134).toLocaleString()})`);
  expect(withCount('Rust', used)).toBe('Rust');
});
it('suggests what starts with the letters first, then the most used, without what was chosen', () => {
  expect(matching('py', used, []).map((one) => one.name)).toEqual(['Python', 'PyTorch', 'Micropython']);
  expect(matching('', used, ['python'], 2).map((one) => one.name)).toEqual(['Micropython', 'PyTorch']);
});
it('adds words once, in the spelling already in use', () => {
  expect(added('python, Rust,go ,', ['Go'], used, false)).toEqual(['Go', 'Python', 'Rust']);
  expect(added('python, Rust', [], used, true)).toEqual(['Python']);
});
