import { describe, it, expect } from 'vitest';
import { serializeEditor } from './serializeEditor';

describe('composer message serialization', () => {
  it.each([
    ['facebook<div>casey Taylor</div><div>blair Bruno</div>', 'facebook\ncasey Taylor\nblair Bruno'],
    ['first<br>second<br>third', 'first\nsecond\nthird'],
    ['<div>first</div><div>second</div>', 'first\nsecond'],
    ['<p>first</p><p>second</p>', 'first\nsecond'],
    ['first<div><br></div><div>third</div>', 'first\n\nthird'],
    ['<b>bold</b> <i>italic</i> <code>code</code>', '**bold** *italic* `code`'],
    ['<span data-mention="true" data-user-id="loren" data-display="Loren Ipsum">@Loren Ipsum</span>', '@[loren:Loren Ipsum]'],
  ])('preserves visible text and formatting: %s', (html, expected) => {
    const editor = document.createElement('div');
    editor.innerHTML = html;
    expect(serializeEditor(editor)).toBe(expected);
  });
});
