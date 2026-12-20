import React, {useState} from 'react';
import {afterEach, expect, test, vi} from 'vitest';
import {act, cleanup, fireEvent, render, screen, within} from '@testing-library/react';
import Community from './Community';
import {mapState} from '../../apiClient';

const context = vi.hoisted(() => ({value: null}));
vi.mock('../../context/DataContext', () => ({useData: () => context.value}));
vi.mock('./CommunityPosts', () => ({default: () => null}));

const seed = {accounts:[{id:'channel',platform:'youtube',name:'Example Channel'}], posts:[{id:'video',platform:'youtube',account_id:'channel',status:'published',visibility:'public'}], assets:[], comments:[], clock:{now:'2026-11-07T00:00:00Z'}};
const videos = mapState(seed, true).state.data.videos;
const actualRows = Array.from({length:123}, (_,i)=>({id:`fixture-${i}`,post_id:'video',author:`Fixture Person ${i}`,author_account_id:`fixture-author-${i}`,text:`Example comment ${i}`,status:'published',created_at:'2026-11-06T10:00:00Z'}));
for(let i=0;i<12;i++)actualRows.push({id:`fixture-reply-${i}`,parent_id:`fixture-${i}`,post_id:'video',author:'Example Reply',text:'An example reply',status:'published',created_at:'2026-11-06T11:00:00Z'});

function Harness({initialRows, control = {}}) {
  const [rows, setRows] = useState(initialRows);
  control.append = incoming => setRows(current => [...current, ...incoming]);
  context.value = {
    data: mapState({...seed, comments: rows}, true).state.data,
    refreshState: vi.fn(), showToast: vi.fn(), addComment: control.addComment || vi.fn(),
    toggleCommentLike: vi.fn(), toggleCommentDislike: vi.fn(), toggleCommentHeart: vi.fn(),
    hideUser: vi.fn(), addModerator: vi.fn(), reportComment: vi.fn(),
    removeComment: vi.fn(async id => setRows(current => current.map(row => row.id === id ? {...row, status: 'removed'} : row))),
  };
  return <Community videos={videos}/>;
}

const visibleIds = container => [...container.querySelectorAll('[data-comment-id]')].map(row => row.dataset.commentId);
const next = () => screen.getByRole('button', {name: 'Next page'});
const previous = () => screen.getByRole('button', {name: 'Previous page'});
function collectPages(container) {
  const pages = [];
  do {
    pages.push(visibleIds(container));
    expect(visibleIds(container).length).toBeLessThanOrEqual(20);
    if (next().disabled) break;
    fireEvent.click(next());
  } while (pages.length < 100);
  return pages.flat();
}
const sampleRows = count => Array.from({length: count}, (_,index) => ({
  id: `page-comment-${index}`, post_id: videos[0].videoId,
  author: `Reader ${index}`, author_account_id: `reader-${index}`,
  text: `Comment ${index}`, status: 'published', like_count: count - index,
  created_at: '2026-11-06T10:00:00+08:00',
}));

afterEach(cleanup);

test('all synthetic batches and final rows remain reachable across pagination', () => {
  const expected = actualRows.filter(row => !row.parent_id && (row.status || 'published') === 'published').map(row => row.id);
  expect(new Set(expected).size).toBe(expected.length);
  const {container} = render(<Harness initialRows={actualRows}/>);
  expect(screen.getByRole('status')).toHaveTextContent(`Showing 1–20 of ${expected.length} comments`);
  expect(previous()).toBeDisabled();
  const visited = collectPages(container);
  expect(visited.length).toBe(expected.length);
  expect(new Set(visited)).toEqual(new Set(expected));
  for (const id of ['fixture-117', 'fixture-118', 'fixture-119']) expect(visited).toContain(id);
  expect(next()).toBeDisabled();
  for (const name of ['Fixture Person 117', 'Fixture Person 118', 'Fixture Person 119']) {
    fireEvent.change(screen.getByPlaceholderText('Filter comments...'), {target: {value: name}});
    expect(screen.getByRole('button', {name: `Actions for comment by ${name}`})).toBeInTheDocument();
    expect(screen.getByRole('status')).toHaveTextContent('Showing 1–1 of 1 comments');
    expect(previous()).toBeDisabled();
    expect(next()).toBeDisabled();
  }
});

test('expanded reply threads stay accessible without a full-queue DOM', () => {
  const {container} = render(<Harness initialRows={actualRows}/>);
  let pages = 0;
  let largestPage = 0;
  do {
    for (const button of screen.queryAllByRole('button', {name: /^View \d+ repl/})) fireEvent.click(button);
    largestPage = Math.max(largestPage, container.querySelectorAll('*').length);
    expect(container.querySelectorAll('*').length).toBeLessThan(2500);
    pages++;
    if (next().disabled) break;
    fireEvent.click(next());
  } while (pages < 100);
  expect(pages).toBeGreaterThan(1);
  console.info(`Synthetic community pagination: ${pages} pages; maximum expanded page ${largestPage} DOM elements`);
});

test('removing the last-page row clamps the page and every remaining row stays reachable', async () => {
  const rows = sampleRows(41);
  const {container} = render(<Harness initialRows={rows}/>);
  fireEvent.click(next());
  fireEvent.click(next());
  expect(screen.getByRole('status')).toHaveTextContent('Showing 41–41 of 41 comments');
  fireEvent.click(screen.getByRole('button', {name: 'Actions for comment by Reader 40'}));
  fireEvent.click(screen.getByRole('button', {name: 'Remove', exact: true}));
  expect(await screen.findByText('Showing 21–40 of 40 comments')).toBeInTheDocument();
  expect(next()).toBeDisabled();
  fireEvent.click(screen.getByRole('button', {name: 'Actions for comment by Reader 20'}));
  fireEvent.click(screen.getByRole('button', {name: 'Remove', exact: true}));
  expect(await screen.findByText('Showing 21–39 of 39 comments')).toBeInTheDocument();
  fireEvent.click(previous());
  const visited = collectPages(container);
  expect(new Set(visited)).toEqual(new Set(rows.filter(row => !['page-comment-20','page-comment-40'].includes(row.id)).map(row => row.id)));
  expect(visited.length).toBe(39);
});

test('page selection never carries hidden comments across pages, filters or sort changes', () => {
  render(<Harness initialRows={sampleRows(45)}/>);
  fireEvent.click(screen.getByRole('checkbox', {name: 'Select this page'}));
  expect(screen.getByText('20 selected')).toBeInTheDocument();
  fireEvent.click(next());
  expect(screen.queryByText('20 selected')).not.toBeInTheDocument();
  expect(screen.getByRole('checkbox', {name: 'Select this page'})).not.toBeChecked();
  fireEvent.change(screen.getByPlaceholderText('Filter comments...'), {target: {value: 'Reader 44'}});
  expect(screen.getByRole('status')).toHaveTextContent('Showing 1–1 of 1 comments');
  fireEvent.change(screen.getByPlaceholderText('Filter comments...'), {target: {value: ''}});
  expect(screen.getByRole('status')).toHaveTextContent('Showing 1–20 of 45 comments');
  fireEvent.click(next());
  fireEvent.click(screen.getByRole('button', {name: /Sort by:/}));
  fireEvent.click(screen.getByRole('radio', {name: 'Newest'}));
  fireEvent.click(within(screen.getByRole('radio', {name: 'Newest'}).closest('.p-4')).getByRole('button', {name: 'Apply'}));
  expect(screen.getByRole('status')).toHaveTextContent('Showing 1–20 of 45 comments');
});

test('bulk removal applies only to the visible page and keeps every other row reachable', async () => {
  const rows = sampleRows(45);
  const {container} = render(<Harness initialRows={rows}/>);
  fireEvent.click(screen.getByRole('checkbox', {name: 'Select this page'}));
  fireEvent.click(screen.getByRole('button', {name: 'Remove', exact: true}));
  expect(await screen.findByText('Showing 1–20 of 25 comments')).toBeInTheDocument();
  const visited = collectPages(container);
  expect(visited.length).toBe(25);
  expect(new Set(visited)).toEqual(new Set(rows.slice(20).map(row => row.id)));
});

test('newest arrivals clear a page selection when selected rows move off the current page', () => {
  const rows = sampleRows(45).map((row, index) => ({...row, created_at: new Date(Date.UTC(2026, 10, 6, 2, 0, index)).toISOString()}));
  const control = {};
  const {container} = render(<Harness initialRows={rows} control={control}/>);
  fireEvent.click(screen.getByRole('button', {name: /Sort by:/}));
  fireEvent.click(screen.getByRole('radio', {name: 'Newest'}));
  fireEvent.click(within(screen.getByRole('radio', {name: 'Newest'}).closest('.p-4')).getByRole('button', {name: 'Apply'}));
  fireEvent.click(next());
  const before = visibleIds(container);
  fireEvent.click(screen.getByRole('checkbox', {name: 'Select this page'}));
  act(() => control.append([{...rows[0], id: 'newest-arrival', author: 'Newest Reader', created_at: '2026-11-06T11:00:00+08:00'}]));
  expect(visibleIds(container)).not.toContain(before.at(-1));
  expect(screen.queryByText('20 selected')).not.toBeInTheDocument();
  expect(screen.getByRole('checkbox', {name: 'Select this page'})).not.toBeChecked();
});

test('removing one selected row clears the stale page selection before another bulk action', async () => {
  const {container} = render(<Harness initialRows={sampleRows(45)}/>);
  fireEvent.click(screen.getByRole('checkbox', {name: 'Select this page'}));
  const row = container.querySelector('[data-comment-id="page-comment-5"]');
  fireEvent.click(within(row).getByRole('button', {name: 'Actions for comment by Reader 5'}));
  fireEvent.click(within(row).getByRole('button', {name: 'Remove', exact: true}));
  expect(await screen.findByText('Showing 1–20 of 44 comments')).toBeInTheDocument();
  expect(screen.queryByText(/\d+ selected/)).not.toBeInTheDocument();
  expect(screen.getByRole('checkbox', {name: 'Select this page'})).not.toBeChecked();
});

test('a later arriving batch updates the last-page total and remains reachable', () => {
  const rows = sampleRows(40);
  const control = {};
  const {container} = render(<Harness initialRows={rows} control={control}/>);
  fireEvent.click(next());
  expect(next()).toBeDisabled();
  // Use the actual input path: the context replaces its state after an elapsed-event refresh.
  const arrival = [{...sampleRows(1)[0], id: 'arrived-later', author: 'Later Reader'}];
  act(() => control.append(arrival));
  // React applies the asynchronous hydration update on its next render.
  return screen.findByText('Showing 21–40 of 41 comments').then(() => {
    expect(next()).not.toBeDisabled();
    fireEvent.click(next());
    expect(visibleIds(container)).toEqual(['arrived-later']);
    expect(screen.getByText('Later Reader')).toBeInTheDocument();
  });
});


test('an unresolved reply is synchronously locked against repeated activation', async () => {
  let finish;
  const addComment = vi.fn(() => new Promise(resolve => { finish = resolve; }));
  render(<Harness initialRows={sampleRows(1)} control={{addComment}}/>);
  fireEvent.click(screen.getByRole('button', {name: 'Reply', exact: true}));
  fireEvent.change(screen.getByPlaceholderText('Add a reply...'), {target: {value: 'Thanks for watching.'}});
  const submit = screen.getAllByRole('button', {name: 'Reply', exact: true}).at(-1);
  act(() => { submit.click(); submit.click(); });
  expect(addComment).toHaveBeenCalledTimes(1);
  expect(submit).toBeDisabled();
  await act(async () => finish());
  expect(screen.queryByPlaceholderText('Add a reply...')).not.toBeInTheDocument();
});

test('failure keeps the draft and allows a single normal retry', async () => {
  let fail;
  const addComment = vi.fn().mockImplementationOnce(() => new Promise((_, reject) => { fail = reject; })).mockResolvedValueOnce({});
  const consoleError = vi.spyOn(console, 'error').mockImplementation(() => {});
  try {
    render(<Harness initialRows={sampleRows(1)} control={{addComment}}/>);
    fireEvent.click(screen.getByRole('button', {name: 'Reply', exact: true}));
    fireEvent.change(screen.getByPlaceholderText('Add a reply...'), {target: {value: 'Thanks for watching.'}});
    fireEvent.click(screen.getAllByRole('button', {name: 'Reply', exact: true}).at(-1));
    await act(async () => fail(new Error('Offline request failure')));
    expect(screen.getByPlaceholderText('Add a reply...')).toHaveValue('Thanks for watching.');
    const submit = screen.getAllByRole('button', {name: 'Reply', exact: true}).at(-1);
    expect(submit).toBeEnabled();
    await act(async () => fireEvent.click(submit));
    expect(addComment).toHaveBeenCalledTimes(2);
    expect(screen.queryByPlaceholderText('Add a reply...')).not.toBeInTheDocument();
  } finally { consoleError.mockRestore(); }
});
