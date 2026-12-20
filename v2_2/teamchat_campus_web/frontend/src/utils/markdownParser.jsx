
import React from 'react';

// Parse inline markdown syntax and return React elements
const parseInlineMarkdown = (text, keyPrefix = '') => {
  if (!text || typeof text !== 'string') return text;

  const elements = [];
  let currentIndex = 0;
  let key = 0;

  const patterns = [
    { regex: /\[([^\]]+)\]\(([^)]+)\)/g, type: 'link' },
    { regex: /`([^`]+)`/g, type: 'code' },
    { regex: /\*\*([^*]+)\*\*/g, type: 'bold' },
    { regex: /(?:\*|_)([^*_]+)(?:\*|_)/g, type: 'italic' },
    { regex: /~([^~]+)~/g, type: 'strikethrough' },
  ];

  const matches = [];
  patterns.forEach((pattern) => {
    let match;
    const regex = new RegExp(pattern.regex.source, pattern.regex.flags);
    while ((match = regex.exec(text)) !== null) {
      matches.push({
        type: pattern.type,
        start: match.index,
        end: match.index + match[0].length,
        fullMatch: match[0],
        content: match[1],
        url: match[2] || null,
      });
    }
  });

  matches.sort((a, b) => a.start - b.start);

  const filteredMatches = [];
  let lastEnd = -1;
  matches.forEach((match) => {
    if (match.start >= lastEnd) {
      filteredMatches.push(match);
      lastEnd = match.end;
    }
  });

  filteredMatches.forEach((match) => {
    if (currentIndex < match.start) {
      const plainText = text.substring(currentIndex, match.start);
      elements.push(<span key={`${keyPrefix}${key++}`}>{plainText}</span>);
    }

    switch (match.type) {
      case 'bold':
        elements.push(<strong key={`${keyPrefix}${key++}`}>{match.content}</strong>);
        break;
      case 'italic':
        elements.push(<em key={`${keyPrefix}${key++}`}>{match.content}</em>);
        break;
      case 'strikethrough':
        elements.push(<del key={`${keyPrefix}${key++}`}>{match.content}</del>);
        break;
      case 'code':
        elements.push(
          <code key={`${keyPrefix}${key++}`} className="md-inline-code">
            {match.content}
          </code>
        );
        break;
      case 'link':
        elements.push(
          <a
            key={`${keyPrefix}${key++}`}
            href={match.url}
            target="_blank"
            rel="noopener noreferrer"
            className="md-link"
          >
            {match.content}
          </a>
        );
        break;
      default:
        elements.push(<span key={`${keyPrefix}${key++}`}>{match.fullMatch}</span>);
    }

    currentIndex = match.end;
  });

  if (currentIndex < text.length) {
    const plainText = text.substring(currentIndex);
    elements.push(<span key={`${keyPrefix}${key++}`}>{plainText}</span>);
  }

  return elements.length > 0 ? elements : text;
};

// Parse full markdown content including block-level elements
export const parseMarkdown = (text) => {
  if (!text || typeof text !== 'string') return text;

  const blocks = [];
  let key = 0;

  // Split into lines for block-level processing
  const lines = text.split('\n');
  let i = 0;

  while (i < lines.length) {
    const line = lines[i];

    // Fenced code block: ```
    if (line.trimStart().startsWith('```')) {
      const lang = line.trimStart().slice(3).trim();
      const codeLines = [];
      i++;
      while (i < lines.length && !lines[i].trimStart().startsWith('```')) {
        codeLines.push(lines[i]);
        i++;
      }
      // Skip closing ```
      if (i < lines.length) i++;
      blocks.push(
        <pre key={key++} className="md-code-block">
          <code className={lang ? `language-${lang}` : ''}>
            {codeLines.join('\n')}
          </code>
        </pre>
      );
      continue;
    }

    // Heading: # text
    const headingMatch = line.match(/^(#{1,6})\s+(.+)$/);
    if (headingMatch) {
      const level = headingMatch[1].length;
      const content = headingMatch[2];
      const Tag = `h${level}`;
      blocks.push(
        <Tag key={key++} className={`md-heading md-h${level}`}>
          {parseInlineMarkdown(content, `h${key}-`)}
        </Tag>
      );
      i++;
      continue;
    }

    // Blockquote: > text
    if (line.trimStart().startsWith('> ')) {
      const quoteLines = [];
      while (i < lines.length && lines[i].trimStart().startsWith('> ')) {
        quoteLines.push(lines[i].trimStart().slice(2));
        i++;
      }
      blocks.push(
        <blockquote key={key++} className="md-blockquote">
          {quoteLines.map((ql, qi) => (
            <React.Fragment key={qi}>
              {parseInlineMarkdown(ql, `bq${key}-${qi}-`)}
              {qi < quoteLines.length - 1 && <br />}
            </React.Fragment>
          ))}
        </blockquote>
      );
      continue;
    }

    // Unordered list: - item or * item
    if (/^\s*[-*]\s+/.test(line)) {
      const listItems = [];
      while (i < lines.length && /^\s*[-*]\s+/.test(lines[i])) {
        const itemContent = lines[i].replace(/^\s*[-*]\s+/, '');
        listItems.push(itemContent);
        i++;
      }
      blocks.push(
        <ul key={key++} className="md-list md-ul">
          {listItems.map((item, li) => (
            <li key={li}>{parseInlineMarkdown(item, `ul${key}-${li}-`)}</li>
          ))}
        </ul>
      );
      continue;
    }

    // Ordered list: 1. item
    if (/^\s*\d+\.\s+/.test(line)) {
      const listItems = [];
      while (i < lines.length && /^\s*\d+\.\s+/.test(lines[i])) {
        const itemContent = lines[i].replace(/^\s*\d+\.\s+/, '');
        listItems.push(itemContent);
        i++;
      }
      blocks.push(
        <ol key={key++} className="md-list md-ol">
          {listItems.map((item, li) => (
            <li key={li}>{parseInlineMarkdown(item, `ol${key}-${li}-`)}</li>
          ))}
        </ol>
      );
      continue;
    }

    // Horizontal rule: --- or *** or ___
    if (/^(---+|\*\*\*+|___+)\s*$/.test(line)) {
      blocks.push(<hr key={key++} className="md-hr" />);
      i++;
      continue;
    }

    // Empty line
    if (line.trim() === '') {
      i++;
      continue;
    }

    // Regular paragraph - collect consecutive non-empty, non-block lines
    const paraLines = [];
    while (
      i < lines.length &&
      lines[i].trim() !== '' &&
      !lines[i].trimStart().startsWith('```') &&
      !lines[i].match(/^#{1,6}\s+/) &&
      !lines[i].trimStart().startsWith('> ') &&
      !/^\s*[-*]\s+/.test(lines[i]) &&
      !/^\s*\d+\.\s+/.test(lines[i]) &&
      !/^(---+|\*\*\*+|___+)\s*$/.test(lines[i])
    ) {
      paraLines.push(lines[i]);
      i++;
    }

    if (paraLines.length > 0) {
      blocks.push(
        <span key={key++} className="md-paragraph">
          {paraLines.map((pl, pi) => (
            <React.Fragment key={pi}>
              {parseInlineMarkdown(pl, `p${key}-${pi}-`)}
              {pi < paraLines.length - 1 && <br />}
            </React.Fragment>
          ))}
        </span>
      );
    }
  }

  return blocks.length > 0 ? blocks : text;
};

// Helper function to insert markdown syntax at cursor position
export const insertMarkdownSyntax = (textarea, syntax, wrapSelection = true) => {
  if (!textarea) return;

  const start = textarea.selectionStart;
  const end = textarea.selectionEnd;
  const text = textarea.value;
  const selectedText = text.substring(start, end);

  let newText;
  let newCursorPos;

  switch (syntax) {
    case 'bold':
      if (wrapSelection && selectedText) {
        newText = text.substring(0, start) + `**${selectedText}**` + text.substring(end);
        newCursorPos = end + 4;
      } else {
        newText = text.substring(0, start) + '****' + text.substring(end);
        newCursorPos = start + 2;
      }
      break;

    case 'italic':
      if (wrapSelection && selectedText) {
        newText = text.substring(0, start) + `*${selectedText}*` + text.substring(end);
        newCursorPos = end + 2;
      } else {
        newText = text.substring(0, start) + '**' + text.substring(end);
        newCursorPos = start + 1;
      }
      break;

    case 'strikethrough':
      if (wrapSelection && selectedText) {
        newText = text.substring(0, start) + `~${selectedText}~` + text.substring(end);
        newCursorPos = end + 2;
      } else {
        newText = text.substring(0, start) + '~~' + text.substring(end);
        newCursorPos = start + 1;
      }
      break;

    case 'code':
      if (wrapSelection && selectedText) {
        newText = text.substring(0, start) + `\`${selectedText}\`` + text.substring(end);
        newCursorPos = end + 2;
      } else {
        newText = text.substring(0, start) + '``' + text.substring(end);
        newCursorPos = start + 1;
      }
      break;

    case 'link':
      if (wrapSelection && selectedText) {
        newText = text.substring(0, start) + `[${selectedText}](url)` + text.substring(end);
        newCursorPos = start + selectedText.length + 3;
      } else {
        newText = text.substring(0, start) + '[link text](url)' + text.substring(end);
        newCursorPos = start + 1;
      }
      break;

    default:
      return;
  }

  textarea.value = newText;
  textarea.setSelectionRange(newCursorPos, newCursorPos);
  textarea.focus();

  const event = new Event('input', { bubbles: true });
  textarea.dispatchEvent(event);
};

// Helper to extract plain text from markdown (for previews)
export const stripMarkdown = (text) => {
  if (!text || typeof text !== 'string') return text;

  return text
    .replace(/```[\s\S]*?```/g, '') // Code blocks
    .replace(/\[([^\]]+)\]\([^)]+\)/g, '$1') // Links
    .replace(/`([^`]+)`/g, '$1') // Code
    .replace(/\*\*([^*]+)\*\*/g, '$1') // Bold
    .replace(/\*([^*]+)\*/g, '$1') // Italic
    .replace(/_([^_]+)_/g, '$1') // Italic
    .replace(/~([^~]+)~/g, '$1') // Strikethrough
    .replace(/^#{1,6}\s+/gm, '') // Headings
    .replace(/^>\s+/gm, '') // Blockquotes
    .replace(/^\s*[-*]\s+/gm, '') // Unordered lists
    .replace(/^\s*\d+\.\s+/gm, ''); // Ordered lists
};
