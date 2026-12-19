
import React, { useMemo, useState, useRef, useEffect } from 'react';
import { teamchatApi } from '../api/teamchatApi';
import { checkStorageCapacity, resolveAttachmentUrl, validateFile } from '../utils/fileHandler';
import FloatingEmojiPicker from './FloatingEmojiPicker';
import MentionAutocomplete from './MentionAutocomplete';
import { useApp } from '../context/AppContext';
import Icon from './Icon';
import './MessageComposer.css';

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
  const childText = Array.from(el.childNodes).map(serializeNode).join('');

  switch (tag) {
    case 'br':
      return '\n';
    case 'div':
    case 'p':
      return `${childText}\n`;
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

const serializeEditor = (root) => {
  if (!root) return '';
  const raw = Array.from(root.childNodes).map(serializeNode).join('');
  return raw.replace(/\n+$/, '');
};

const getCaretOffset = (element) => {
  const selection = window.getSelection();
  if (!selection || selection.rangeCount === 0) return 0;
  const range = selection.getRangeAt(0);
  if (!element.contains(range.endContainer)) return 0;
  const preRange = range.cloneRange();
  preRange.selectNodeContents(element);
  preRange.setEnd(range.endContainer, range.endOffset);
  return preRange.toString().length;
};

const createRangeFromOffsets = (element, start, end) => {
  const range = document.createRange();
  let currentOffset = 0;
  let startNode = null;
  let startOffset = 0;
  let endNode = null;
  let endOffset = 0;

  const walker = document.createTreeWalker(element, NodeFilter.SHOW_TEXT, null);
  while (walker.nextNode()) {
    const node = walker.currentNode;
    const textLength = node.nodeValue?.length || 0;
    const nextOffset = currentOffset + textLength;

    if (!startNode && start <= nextOffset) {
      startNode = node;
      startOffset = Math.max(0, start - currentOffset);
    }
    if (!endNode && end <= nextOffset) {
      endNode = node;
      endOffset = Math.max(0, end - currentOffset);
      break;
    }
    currentOffset = nextOffset;
  }

  if (!startNode) {
    range.selectNodeContents(element);
    range.collapse(false);
    return range;
  }

  range.setStart(startNode, startOffset);
  if (endNode) {
    range.setEnd(endNode, endOffset);
  } else {
    range.setEnd(startNode, startOffset);
  }
  return range;
};

const insertTextAtCursor = (text) => {
  const selection = window.getSelection();
  if (!selection || selection.rangeCount === 0) return;
  const range = selection.getRangeAt(0);
  range.deleteContents();
  const textNode = document.createTextNode(text);
  range.insertNode(textNode);
  range.setStartAfter(textNode);
  range.collapse(true);
  selection.removeAllRanges();
  selection.addRange(range);
};

function MessageComposer({ placeholder, onSend, channelId, dmId, threadId, variant = '', extraFooter = null }) {
  const [plainText, setPlainText] = useState('');
  const [attachments, setAttachments] = useState([]);
  const [showEmojiPicker, setShowEmojiPicker] = useState(false);
  const [showMentionAutocomplete, setShowMentionAutocomplete] = useState(false);
  const [mentionQuery, setMentionQuery] = useState('');
  const [mentionStart, setMentionStart] = useState(null);
  const [mentionIndex, setMentionIndex] = useState(0);
  const [formatState, setFormatState] = useState({
    bold: false,
    italic: false,
    strike: false,
    code: false
  });
  const editorRef = useRef(null);
  const fileInputRef = useRef(null);
  const mentionRangeRef = useRef(null);
  const selectionRangeRef = useRef(null);
  const emojiButtonRef = useRef(null);
  const { state, showToast, uploadAttachments } = useApp();

  const mentionScopeUsers = useMemo(() => {
    if (!state?.users) return [];
    if (channelId) {
      const channel = state.channels?.find((item) => item.channelId === channelId);
      const memberIds = new Set(channel?.members || []);
      return state.users.filter((user) => memberIds.has(user.userId));
    }
    if (dmId) {
      const dm = state.dms?.find((item) => item.dmId === dmId);
      const participantIds = new Set(dm?.participants || []);
      return state.users.filter((user) => participantIds.has(user.userId));
    }
    return state.users;
  }, [state?.users, state?.channels, state?.dms, channelId, dmId]);

  const filteredUsers = useMemo(() => {
    if (!mentionScopeUsers.length) return [];
    const query = mentionQuery.trim().toLowerCase();
    return mentionScopeUsers.filter((user) => {
      if (!query) return true;
      return (
        user.displayName.toLowerCase().includes(query) ||
        user.fullName.toLowerCase().includes(query) ||
        user.email.toLowerCase().includes(query)
      );
    });
  }, [mentionScopeUsers, mentionQuery]);

  useEffect(() => {
    setMentionIndex(0);
  }, [mentionQuery]);

  const saveSelectionRange = () => {
    const editor = editorRef.current;
    const selection = window.getSelection();
    if (!editor || !selection || selection.rangeCount === 0) return;
    const range = selection.getRangeAt(0);
    if (!editor.contains(range.startContainer)) return;
    selectionRangeRef.current = range.cloneRange();
  };

  const restoreSelectionRange = () => {
    const editor = editorRef.current;
    const range = selectionRangeRef.current;
    if (!editor) return;
    const selection = window.getSelection();
    selection.removeAllRanges();
    if (range) {
      selection.addRange(range);
      return;
    }
    const fallbackRange = document.createRange();
    fallbackRange.selectNodeContents(editor);
    fallbackRange.collapse(false);
    selection.addRange(fallbackRange);
  };

  const updateFormatState = () => {
    const editor = editorRef.current;
    const selection = window.getSelection();
    if (!editor || !selection || selection.rangeCount === 0) {
      setFormatState({ bold: false, italic: false, strike: false, code: false });
      return;
    }
    if (!editor.contains(selection.anchorNode)) {
      setFormatState({ bold: false, italic: false, strike: false, code: false });
      return;
    }
    saveSelectionRange();
    const anchorElement = selection.anchorNode.nodeType === Node.ELEMENT_NODE
      ? selection.anchorNode
      : selection.anchorNode.parentElement;
    setFormatState({
      bold: document.queryCommandState('bold'),
      italic: document.queryCommandState('italic'),
      strike: document.queryCommandState('strikeThrough'),
      code: Boolean(anchorElement?.closest('code'))
    });
  };

  useEffect(() => {
    const handleSelectionChange = () => updateFormatState();
    document.addEventListener('selectionchange', handleSelectionChange);
    return () => document.removeEventListener('selectionchange', handleSelectionChange);
  }, []);

  const updateMentionState = () => {
    if (!editorRef.current) return;
    const text = editorRef.current.innerText || '';
    const caretOffset = getCaretOffset(editorRef.current);
    const textBeforeCursor = text.slice(0, caretOffset);
    const lastAtIndex = textBeforeCursor.lastIndexOf('@');

    if (lastAtIndex !== -1) {
      const textAfterAt = textBeforeCursor.slice(lastAtIndex + 1);
      if (!textAfterAt.includes(' ')) {
        setShowMentionAutocomplete(true);
        setMentionQuery(textAfterAt.toLowerCase());
        setMentionStart(lastAtIndex);
        mentionRangeRef.current = { start: lastAtIndex, end: caretOffset };
        return;
      }
    }

    setShowMentionAutocomplete(false);
    setMentionQuery('');
    setMentionStart(null);
    mentionRangeRef.current = null;
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    const content = serializeEditor(editorRef.current).trim();
    if (!content && attachments.length === 0) return;

    if (content.length > 10000) {
      showToast('Messages are limited to 10,000 characters. Attach the document or send shorter excerpts.', 'error');
      return;
    }

    // Extract mentions from content
    const mentionRegex = /@\[(.*?):(.*?)\]/g;
    const mentions = [];
    let match;
    while ((match = mentionRegex.exec(content)) !== null) {
      mentions.push(match[1]); // userId
    }

    try {
      await onSend(content || 'Shared files.', attachments, mentions, threadId);
      if (editorRef.current) {
        editorRef.current.innerHTML = '';
      }
      setPlainText('');
      setAttachments([]);
      selectionRangeRef.current = null;
    } catch (error) {
      showToast(error.message || 'Failed to send message', 'error');
    }
  };

  const handleKeyDown = (e) => {
    if (showMentionAutocomplete && filteredUsers.length > 0) {
      if (e.key === 'ArrowDown') {
        e.preventDefault();
        setMentionIndex((prev) => (prev + 1) % filteredUsers.length);
        return;
      }
      if (e.key === 'ArrowUp') {
        e.preventDefault();
        setMentionIndex((prev) => (prev - 1 + filteredUsers.length) % filteredUsers.length);
        return;
      }
      if (e.key === 'Enter') {
        e.preventDefault();
        handleMentionSelect(filteredUsers[mentionIndex]);
        return;
      }
      if (e.key === 'Escape') {
        e.preventDefault();
        setShowMentionAutocomplete(false);
        setMentionQuery('');
        setMentionStart(null);
        mentionRangeRef.current = null;
        return;
      }
    }

    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSubmit(e);
    }
  };

  const handleFormatting = (syntax) => {
    if (!editorRef.current) return;
    editorRef.current.focus();
    restoreSelectionRange();

    switch (syntax) {
      case 'bold':
        document.execCommand('bold');
        break;
      case 'italic':
        document.execCommand('italic');
        break;
      case 'strikethrough':
        document.execCommand('strikeThrough');
        break;
      case 'link': {
        const url = window.prompt('Enter a URL');
        if (url) {
          document.execCommand('createLink', false, url);
        }
        break;
      }
      case 'code': {
        const selection = window.getSelection();
        if (!selection || selection.rangeCount === 0) return;
        const range = selection.getRangeAt(0);
        const text = range.toString();
        const code = document.createElement('code');
        code.textContent = text || '\u200b';
        range.deleteContents();
        range.insertNode(code);
        range.setStart(code, code.textContent.length);
        range.collapse(true);
        selection.removeAllRanges();
        selection.addRange(range);
        break;
      }
      default:
        break;
    }

    if (editorRef.current) {
      setPlainText(editorRef.current.innerText || '');
      updateMentionState();
      updateFormatState();
    }
  };

  const handleFileSelect = async (e) => {
    const files = e.target.files;
    if (!files || files.length === 0) return;

    // Check storage capacity
    const storage = checkStorageCapacity();
    if (storage.warning) {
      showToast(`Warning: localStorage is ${storage.percentage}% full. Large attachments may fail.`, 'warning');
    }

    const file = files[0]; // Handle one file at a time for simplicity
    const validation = validateFile(file);
    if (!validation.valid) {
      showToast(validation.errors.join('. '), 'error');
      if (fileInputRef.current) {
        fileInputRef.current.value = '';
      }
      return;
    }

    try {
      const uploaded = await uploadAttachments([file]);
      if (uploaded.length > 0) {
        setAttachments([...attachments, ...uploaded]);
        showToast(`File attached: ${file.name}`);
      }
    } catch (error) {
      showToast(error.message || 'Failed to upload attachment', 'error');
    }

    // Reset file input
    if (fileInputRef.current) {
      fileInputRef.current.value = '';
    }
  };

  const handleRemoveAttachment = (index) => {
    setAttachments(attachments.filter((_, i) => i !== index));
  };

  const handleEmojiSelect = (emoji) => {
    if (editorRef.current) {
      editorRef.current.focus();
      restoreSelectionRange();
      insertTextAtCursor(emoji);
      setPlainText(editorRef.current.innerText || '');
    }
    setShowEmojiPicker(false);
  };

  const handleMentionSelect = (user) => {
    if (!editorRef.current) return;
    const rangeData = mentionRangeRef.current;
    const fallbackOffset = getCaretOffset(editorRef.current);
    const start = rangeData?.start ?? mentionStart ?? fallbackOffset;
    const end = rangeData?.end ?? fallbackOffset;
    const range = createRangeFromOffsets(editorRef.current, start, end);
    range.deleteContents();

    const mentionEl = document.createElement('span');
    mentionEl.className = 'composer-mention';
    mentionEl.textContent = `@${user.displayName}`;
    mentionEl.dataset.mention = 'true';
    mentionEl.dataset.userId = user.userId;
    mentionEl.dataset.display = user.displayName;
    mentionEl.setAttribute('contenteditable', 'false');

    range.insertNode(mentionEl);
    const space = document.createTextNode(' ');
    mentionEl.after(space);

    const selection = window.getSelection();
    const newRange = document.createRange();
    newRange.setStartAfter(space);
    newRange.collapse(true);
    selection.removeAllRanges();
    selection.addRange(newRange);

    setShowMentionAutocomplete(false);
    setMentionQuery('');
    setMentionStart(null);
    mentionRangeRef.current = null;
    setPlainText(editorRef.current.innerText || '');
  };

  const composerClass = variant ? `message-composer ${variant}` : 'message-composer';

  return (
    <div className={composerClass}>
      <form onSubmit={handleSubmit}>
        <div className="composer-surface">
          <div className="composer-toolbar">
            <button
              type="button"
              className="toolbar-btn"
              title="Bold (**text**)"
              onClick={() => handleFormatting('bold')}
              data-active={formatState.bold}
            >
              <strong>B</strong>
            </button>
            <button
              type="button"
              className="toolbar-btn"
              title="Italic (*text*)"
              onClick={() => handleFormatting('italic')}
              data-active={formatState.italic}
            >
              <em>I</em>
            </button>
            <button
              type="button"
              className="toolbar-btn"
              title="Strikethrough (~text~)"
              onClick={() => handleFormatting('strikethrough')}
              data-active={formatState.strike}
            >
              <s>S</s>
            </button>
            <button
              type="button"
              className="toolbar-btn"
              title="Link ([text](url))"
              onClick={() => handleFormatting('link')}
            >
              <Icon name="link" size={14} />
            </button>
            <button
              type="button"
              className="toolbar-btn"
              title="Code (`code`)"
              onClick={() => handleFormatting('code')}
              data-active={formatState.code}
            >
              <Icon name="code" size={14} />
            </button>
          </div>

          {attachments.length > 0 && (
            <div className="composer-attachments">
              {attachments.map((attachment, index) => (
                <div key={index} className="attachment-preview">
                  {attachment.type === 'image' ? (
                    <img
                      src={resolveAttachmentUrl(attachment.url, teamchatApi.baseUrl)}
                      alt={attachment.name}
                      className="attachment-preview-image"
                    />
                  ) : (
                    <div className="attachment-file-preview">
                      <span className="file-icon-label">FILE</span>
                      <span className="file-name">{attachment.name}</span>
                      <span className="file-size">({attachment.size})</span>
                    </div>
                  )}
                  <button
                    type="button"
                    className="remove-attachment-btn"
                    onClick={() => handleRemoveAttachment(index)}
                    title="Remove attachment"
                  >
                    <Icon name="close" size={12} />
                  </button>
                </div>
              ))}
            </div>
          )}

          <div className="composer-input-wrapper">
            <div
              ref={editorRef}
              className="composer-editor"
              contentEditable
              role="textbox"
              aria-label={placeholder}
              data-placeholder={placeholder}
              onInput={() => {
                if (!editorRef.current) return;
                if (editorRef.current.innerText === '\n') {
                  editorRef.current.innerHTML = '';
                }
                setPlainText(editorRef.current.innerText || '');
                updateMentionState();
                updateFormatState();
                saveSelectionRange();
              }}
              onKeyDown={handleKeyDown}
              onKeyUp={() => {
                updateMentionState();
                updateFormatState();
                saveSelectionRange();
              }}
              onClick={() => {
                updateMentionState();
                updateFormatState();
                saveSelectionRange();
              }}
              suppressContentEditableWarning
            />

            {showMentionAutocomplete && state && (
              <MentionAutocomplete
                users={filteredUsers}
                selectedIndex={mentionIndex}
                onSelect={handleMentionSelect}
                onHover={setMentionIndex}
                onClose={() => setShowMentionAutocomplete(false)}
              />
            )}
          </div>

          {extraFooter && (
            <div className="composer-meta">
              {extraFooter}
            </div>
          )}

          <div className="composer-actions">
            <div className="composer-actions-left">
              <input
                ref={fileInputRef}
                type="file"
                style={{ display: 'none' }}
                onChange={handleFileSelect}
                accept="image/*,.pdf,.doc,.docx,.xls,.xlsx,.txt,.csv,.md,.json,.pptx"
              />
              <button
                type="button"
                className="action-btn"
                title="Attach file (Max 50MB)"
                onClick={() => fileInputRef.current?.click()}
              >
                <Icon name="paperclip" size={15} />
              </button>
              <button
                type="button"
                className="action-btn"
                title="Insert emoji"
                onMouseDown={(event) => {
                  event.preventDefault();
                  saveSelectionRange();
                }}
                ref={emojiButtonRef}
                onClick={() => setShowEmojiPicker(!showEmojiPicker)}
              >
                <Icon name="smile" size={15} />
              </button>
              <button
                type="button"
                className="action-btn"
                title="Mention user (@)"
                onClick={() => {
                  if (editorRef.current) {
                    editorRef.current.focus();
                    restoreSelectionRange();
                    insertTextAtCursor('@');
                    setPlainText(editorRef.current.innerText || '');
                    updateMentionState();
                  }
                }}
              >
                <span className="action-text">@</span>
              </button>
            </div>
            <button
              type="submit"
              className="send-btn"
              disabled={!plainText.trim() && attachments.length === 0}
            >
              <Icon name="send" size={14} />
              <span>Send</span>
            </button>
          </div>
        </div>
      </form>

      <FloatingEmojiPicker
        anchorRef={emojiButtonRef}
        open={showEmojiPicker}
        onSelect={handleEmojiSelect}
        onClose={() => setShowEmojiPicker(false)}
      />
    </div>
  );
}

export default MessageComposer;
