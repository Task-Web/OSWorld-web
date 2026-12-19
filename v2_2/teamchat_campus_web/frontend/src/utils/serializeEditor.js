// Chrome may use a text node for the first line and DIV/P for later lines.
// Preserve both block boundaries and explicit BR line breaks.
const serializeChildren = (root) => {
  let text = '';
  for (const child of root.childNodes) {
    const block = child.nodeType === Node.ELEMENT_NODE && /^(DIV|P)$/.test(child.tagName);
    if (block && text && !text.endsWith('\n')) text += '\n';
    text += serializeNode(child);
  }
  return text;
};

const serializeNode = (node) => {
  if (node.nodeType === Node.TEXT_NODE) {
    return node.nodeValue || '';
  }
  if (node.nodeType !== Node.ELEMENT_NODE) {
    return '';
  }
  const el = node;
  if (el.dataset?.mention === 'true') {
    return `@[${el.dataset.userId}:${el.dataset.display}]`;
  }
  const tag = el.tagName.toLowerCase();
  const childText = serializeChildren(el);

  switch (tag) {
    case 'br':
      return '\n';
    case 'div':
    case 'p':
      return childText.endsWith('\n') ? childText : `${childText}\n`;
    case 'strong':
    case 'b':
      return `**${childText}**`;
    case 'em':
    case 'i':
      return `*${childText}*`;
    case 's':
    case 'strike':
    case 'del':
      return `~${childText}~`;
    case 'code':
      return `\`${childText}\``;
    case 'a': {
      const href = el.getAttribute('href') || '';
      return href ? `[${childText}](${href})` : childText;
    }
    default:
      return childText;
  }
};

export const serializeEditor = (root) => {
  if (!root) return '';
  const raw = serializeChildren(root);
  return raw.replace(/\n+$/, '');
};
