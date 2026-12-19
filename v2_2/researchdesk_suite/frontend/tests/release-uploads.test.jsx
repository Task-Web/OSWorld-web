import React from 'react';
import { cleanup, fireEvent, render, waitFor } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import MessageComposer from '../src/components/MessageComposer';
import { useApp } from '../src/context/AppContext';
import { validateFile } from '../src/utils/fileHandler';

vi.mock('../src/context/AppContext', () => ({ useApp: vi.fn() }));

afterEach(cleanup);

it.each([
  ['table.xlsx', 'application/wps-office.xlsx', true],
  ['summary.docx', 'application/wps-office.docx', true],
  ['slides.pptx', 'application/wps-office.pptx', true],
  ['data.csv', 'text/csv', true],
  ['report.pdf', 'application/pdf', true],
  ['slides.pptx', 'application/vnd.openxmlformats-officedocument.presentationml.presentation', true],
  ['notes.md', 'text/markdown', true],
  ['numbers.json', 'application/json', true],
  ['NOTES.MD', '', true],
  ['data.json', '', true],
  ['notes.md', 'application/octet-stream', false],
  ['notes.md.exe', '', false],
])('checks %s with MIME type %s', (name, type, valid) => {
  expect(validateFile({ name, type, size: 10 }).valid).toBe(valid);
});

it('allows exactly 50 MiB and reports the limit above it', () => {
  const file = { name: 'data.csv', type: 'text/csv', size: 50 * 1024 * 1024 };
  expect(validateFile(file).valid).toBe(true);
  const result = validateFile({ ...file, size: file.size + 1 });
  expect(result.valid).toBe(false);
  expect(result.errors[0]).toContain('50MB');
});

function compose() {
  const onSend = vi.fn();
  const showToast = vi.fn();
  const uploadAttachments = vi.fn().mockResolvedValue([{ name: 'report.md', size: 2 }]);
  useApp.mockReturnValue({ state: {}, showToast, uploadAttachments });
  const view = render(<MessageComposer placeholder="Message" onSend={onSend} />);
  const form = view.container.querySelector('form');
  return { view, onSend, showToast, submit: () => fireEvent.submit(form) };
}

it('sends a caption only when a file is present without text', async () => {
  const { view, onSend, submit } = compose();
  submit();
  expect(onSend).not.toHaveBeenCalled();
  const file = new File(['ok'], 'report.md');
  fireEvent.change(view.container.querySelector('input[type=file]'), { target: { files: [file] } });
  await waitFor(() => expect(view.container.querySelector('.send-btn').disabled).toBe(false));
  submit();
  await waitFor(() => expect(onSend).toHaveBeenCalledOnce());
  expect(onSend.mock.calls[0].slice(0, 2)).toEqual(['Shared files.', [{ name: 'report.md', size: 2 }]]);
});

it('rejects overlong messages and allows a corrected message at the limit', async () => {
  const { view, onSend, showToast, submit } = compose();
  const editor = view.getByRole('textbox');
  editor.textContent = 'x'.repeat(10001);
  submit();
  expect(onSend).not.toHaveBeenCalled();
  expect(showToast).toHaveBeenCalledWith(expect.stringContaining('10,000'), 'error');
  editor.textContent = 'x'.repeat(10000);
  submit();
  await waitFor(() => expect(onSend).toHaveBeenCalledOnce());
  expect(onSend.mock.calls[0][0]).toHaveLength(10000);
});
