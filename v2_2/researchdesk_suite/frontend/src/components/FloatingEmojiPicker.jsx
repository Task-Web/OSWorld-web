import React, { useLayoutEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import EmojiPicker from './EmojiPicker';

const VIEWPORT_MARGIN = 8;
const DEFAULT_WIDTH = 320;
const DEFAULT_HEIGHT = 360;

const computePosition = (anchorRect, panelRect, align) => {
  const width = panelRect?.width || DEFAULT_WIDTH;
  const height = panelRect?.height || DEFAULT_HEIGHT;
  const spaceBelow = window.innerHeight - anchorRect.bottom - VIEWPORT_MARGIN;
  const spaceAbove = anchorRect.top - VIEWPORT_MARGIN;
  const placeBelow = spaceBelow >= height || spaceBelow >= spaceAbove;

  let top = placeBelow
    ? anchorRect.bottom + VIEWPORT_MARGIN
    : anchorRect.top - height - VIEWPORT_MARGIN;
  top = Math.max(VIEWPORT_MARGIN, Math.min(top, window.innerHeight - height - VIEWPORT_MARGIN));

  let left = align === 'right' ? anchorRect.right - width : anchorRect.left;
  left = Math.max(VIEWPORT_MARGIN, Math.min(left, window.innerWidth - width - VIEWPORT_MARGIN));

  return { top, left };
};

function FloatingEmojiPicker({ anchorRef, open, onSelect, onClose, align = 'left' }) {
  const panelRef = useRef(null);
  const [style, setStyle] = useState({
    position: 'fixed',
    top: 0,
    left: 0,
    bottom: 'auto',
    marginBottom: 0,
    zIndex: 3001,
  });

  useLayoutEffect(() => {
    if (!open) return;

    const updatePosition = () => {
      const anchor = anchorRef?.current;
      const panel = panelRef.current;
      if (!anchor || !panel) return;
      const anchorRect = anchor.getBoundingClientRect();
      const panelRect = panel.getBoundingClientRect();
      const { top, left } = computePosition(anchorRect, panelRect, align);
      setStyle((prev) => ({
        ...prev,
        top,
        left,
      }));
    };

    const handle = () => updatePosition();

    updatePosition();
    const raf = requestAnimationFrame(updatePosition);
    window.addEventListener('resize', handle);
    window.addEventListener('scroll', handle, true);

    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener('resize', handle);
      window.removeEventListener('scroll', handle, true);
    };
  }, [open, align, anchorRef]);

  if (!open) return null;

  return createPortal(
    <EmojiPicker
      onSelect={onSelect}
      onClose={onClose}
      style={style}
      pickerRef={panelRef}
    />,
    document.body
  );
}

export default FloatingEmojiPicker;
