import React from 'react';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';
import Avatar from './Avatar';

afterEach(cleanup);

describe('Avatar', () => {
  it.each([undefined, null, '', '   '])('uses local initials for missing source %s', (src) => {
    render(<Avatar src={src} alt="Alex Chen" className="message-avatar" />);
    const image = screen.getByRole('img', { name: 'Alex Chen' });
    expect(image.src).toMatch(/^data:image\/svg\+xml,/);
    expect(decodeURIComponent(image.src)).toContain('>AC</text>');
    expect(image).toHaveClass('message-avatar');
  });

  it('preserves valid images and falls back once on a load failure', () => {
    render(<Avatar src="/missing-avatar.png" alt="Alex Chen" />);
    const image = screen.getByRole('img', { name: 'Alex Chen' });
    expect(image.getAttribute('src')).toBe('/missing-avatar.png');
    fireEvent.error(image);
    const fallback = image.src;
    expect(fallback).toMatch(/^data:image\/svg\+xml,/);
    fireEvent.error(image);
    expect(image.src).toBe(fallback);
  });

  it('tries a new source after failure and updates fallback initials when the name changes', () => {
    const { rerender } = render(<Avatar src="/missing.png" alt="Alex Chen" />);
    fireEvent.error(screen.getByRole('img'));
    rerender(<Avatar src="/missing.png" alt="Morgan Lee" />);
    expect(decodeURIComponent(screen.getByRole('img').src)).toContain('>ML</text>');
    rerender(<Avatar src="/new.png" alt="Morgan Lee" />);
    expect(screen.getByRole('img').getAttribute('src')).toBe('/new.png');
  });

  it('escapes initials in the SVG and renders an unnamed silhouette', () => {
    const { rerender } = render(<Avatar alt="< &" />);
    const svg = decodeURIComponent(screen.getByRole('img').src);
    expect(svg).toContain('>&#60;&#38;</text>');
    expect(new DOMParser().parseFromString(svg.split(',').slice(1).join(','), 'image/svg+xml').querySelector('parsererror')).toBeNull();
    rerender(<Avatar alt="" />);
    expect(decodeURIComponent(document.querySelector('img').src)).toContain('<circle');
  });
});
