// @vitest-environment jsdom
import React from 'react';
import {test,expect,vi} from 'vitest';
import {render,screen,fireEvent,cleanup} from '@testing-library/react';
import TimedCaptionEditor from './TimedCaptionEditor';

test('cue text and timing edits serialize actual captions and timeline seeks use the selected cue',()=>{
 const change=vi.fn();render(<TimedCaptionEditor content={'1\n00:00:01,000 --> 00:00:03,000\nOriginal text.'} format="srt" onChange={change} src="/actual.mp4"/>);
 fireEvent.change(screen.getByLabelText('Caption 1 text'),{target:{value:'Current English caption.'}});
 expect(change.mock.lastCall[0]).toContain('00:00:01,000 --> 00:00:03,000\nCurrent English caption.');
 fireEvent.change(screen.getByLabelText('Caption 1 end'),{target:{value:'00:00:04.500'}});expect(change.mock.lastCall[0]).toContain('00:00:04,500');
 const video=document.querySelector('video');Object.defineProperty(video,'duration',{value:6});fireEvent.loadedMetadata(video);fireEvent.click(screen.getByLabelText('Caption 1 on timeline'));expect(video.currentTime).toBe(1);cleanup();
});
