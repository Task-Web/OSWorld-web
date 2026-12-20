import React from 'react';
import { act, fireEvent, render, screen } from '@testing-library/react';
import { Link, MemoryRouter, Route, Routes } from 'react-router-dom';
import { beforeEach, expect, it, vi } from 'vitest';
import { useApp } from '../context/AppContext';
import DMView from './DMView';
import ChannelView from './ChannelView';
import MainLayout from './MainLayout';

vi.mock('../context/AppContext', () => ({ useApp: vi.fn() }));
vi.mock('./MessageList', () => ({ default: () => null }));
vi.mock('./Message', () => ({ default: () => null }));
vi.mock('./Sidebar', () => ({ default: () => null }));
vi.mock('./TopNav', () => ({ default: () => null }));
vi.mock('./WorkspaceRail', () => ({ default: () => null }));

const ids = ['alpha', 'beta'];
const state = {
  currentUser: { userId: 'me' },
  users: ids.map(id => ({ userId: id, displayName: id, fullName: id })),
  dms: ids.map(dmId => ({ dmId, participants: ['me', dmId] })),
  channels: ids.map(channelId => ({ channelId, name: channelId, members: [] })),
  threads: Object.fromEntries(ids.map(id => [id, { channelId: id, parentMessageId: id, followers: [] }])),
  messages: Object.fromEntries(ids.map(id => [id, [{ messageId: id }]])),
};
let app;
beforeEach(() => {
  app = { state, addMessage: vi.fn(), markDmRead: vi.fn(), uploadAttachments: vi.fn(), showToast: vi.fn() };
  useApp.mockImplementation(() => app);
});

function openConversation(kind) {
  const View = kind === 'dm' ? DMView : ChannelView;
  return render(<MemoryRouter initialEntries={[`/${kind}/alpha`]}>
    <Link to={`/${kind}/beta`}>Open Beta</Link>
    <Routes><Route path={`/${kind}/:${kind}Id`} element={<View />} /></Routes>
  </MemoryRouter>);
}
const switchRecipient = () => fireEvent.click(screen.getByText('Open Beta'));
const editor = () => screen.getByRole('textbox');
function compose(text) {
  editor().textContent = text;
  fireEvent.input(editor());
}
async function send() {
  await act(async () => { fireEvent.keyDown(editor(), { key: 'Enter' }); });
}

it.each(['dm', 'channel'])('isolates unsent text and attached files when switching %s', async kind => {
  const { container } = openConversation(kind);
  app.uploadAttachments.mockResolvedValue([{ id: 'quote', name: 'alpha.pdf', type: 'file' }]);
  compose('Quote for Alpha');
  const file = new File(['quote'], 'alpha.pdf', { type: 'application/pdf' });
  fireEvent.change(container.querySelector('input[type=file]'), { target: { files: [file] } });
  expect(await screen.findByText('alpha.pdf')).toBeInTheDocument();
  switchRecipient();
  expect(editor()).toBeEmptyDOMElement();
  expect(screen.queryByText('alpha.pdf')).toBeNull();
  compose('Beta enquiry');
  await send();
  const target = kind === 'dm' ? [null, 'beta'] : ['beta', null];
  expect(app.addMessage.mock.calls).toEqual([[...target, 'Beta enquiry']]);
});

it('keeps a new DM draft intact when the previous send and upload finish', async () => {
  let finishSend, finishUpload;
  app.addMessage.mockReturnValue(new Promise(resolve => { finishSend = resolve; }));
  app.uploadAttachments.mockReturnValue(new Promise(resolve => { finishUpload = resolve; }));
  const { container } = openConversation('dm');
  fireEvent.change(container.querySelector('input[type=file]'), { target: { files: [new File(['a'], 'old.pdf', { type: 'application/pdf' })] } });
  compose('Alpha enquiry');
  fireEvent.keyDown(editor(), { key: 'Enter' });
  switchRecipient();
  compose('New draft');
  await act(async () => {
    finishSend();
    finishUpload([{ name: 'old.pdf', type: 'file' }]);
  });
  expect(app.addMessage.mock.calls).toEqual([[null, 'alpha', 'Alpha enquiry']]);
  expect(editor()).toHaveTextContent('New draft');
  expect(screen.queryByText('old.pdf')).toBeNull();
  expect(app.showToast).not.toHaveBeenCalled();
});

it('isolates the thread draft and its broadcast choice', async () => {
  app.activeThread = 'alpha';
  const layout = () => <MemoryRouter><MainLayout /></MemoryRouter>;
  const page = render(layout());
  compose('Private reply');
  fireEvent.click(screen.getByRole('checkbox'));
  app.activeThread = 'beta';
  page.rerender(layout());
  expect(screen.getByRole('checkbox')).not.toBeChecked();
  expect(editor()).toBeEmptyDOMElement();
  compose('New reply');
  await send();
  expect(app.addMessage.mock.calls).toEqual([['beta', undefined, 'New reply', 'beta']]);
});

it('submits once while pending and preserves later edits and newly uploaded files', async () => {
  let acknowledge;
  app.addMessage.mockImplementationOnce(() => new Promise(resolve => { acknowledge = resolve; }));
  app.addMessageWithAttachments = vi.fn();
  app.uploadAttachments.mockResolvedValue([{ id: 'second', name: 'second.pdf', type: 'file' }]);
  const { container } = openConversation('dm');
  compose('First request');
  fireEvent.keyDown(editor(), { key: 'Enter' });
  fireEvent.submit(container.querySelector('form'));
  expect(app.addMessage).toHaveBeenCalledTimes(1);
  compose('Second request');
  fireEvent.change(container.querySelector('input[type=file]'), {
    target: { files: [new File(['second'], 'second.pdf', { type: 'application/pdf' })] },
  });
  expect(await screen.findByText('second.pdf')).toBeInTheDocument();
  await act(async () => { acknowledge(); });
  expect(editor()).toHaveTextContent('Second request');
  await send();
  expect(app.addMessageWithAttachments).toHaveBeenCalledWith(null, 'alpha', 'Second request', [
    { id: 'second', name: 'second.pdf', type: 'file' },
  ], []);
  expect(editor()).toBeEmptyDOMElement();
});

it('keeps the draft and permits a retry after a failed send', async () => {
  openConversation('dm');
  app.addMessage.mockRejectedValueOnce(new Error('Service unavailable'));
  compose('Please confirm the slot');
  await send();
  expect(editor()).toHaveTextContent('Please confirm the slot');
  expect(app.showToast).toHaveBeenCalledWith('Service unavailable', 'error');
  await send();
  expect(app.addMessage).toHaveBeenCalledTimes(2);
  expect(editor()).toBeEmptyDOMElement();
});
