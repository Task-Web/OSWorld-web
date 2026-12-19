import { ChakraProvider } from '@chakra-ui/react';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import CorporatePayments from '../pages/CorporatePayments';
import Dashboard from '../pages/Dashboard';
import Statements from '../pages/Statements';
import { api } from '../apiClient';

const context = vi.hoisted(() => ({ state: { data: {} }, loading: false, error: null }));
vi.mock('../contexts/StateContext', () => ({ useStateContext: () => context }));
const defaultApiBase = api.baseUrl;

beforeEach(() => {
  sessionStorage.clear();
  localStorage.clear();
  window.history.replaceState({}, '', '/?cookie=banking-workspace');
  document.cookie = 'user_id=another-site-workspace; path=/';
  context.state = { data: {} };
});

afterEach(() => {
  api.baseUrl = defaultApiBase;
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  window.history.replaceState({}, '', '/');
});

function show(page) {
  return render(<ChakraProvider><MemoryRouter>{page}</MemoryRouter></ChakraProvider>);
}

function stubDownload(blob) {
  const fetch = vi.fn(async () => ({ ok: true, blob: async () => blob }));
  vi.stubGlobal('fetch', fetch);
  const OriginalURL = URL;
  const createObjectURL = vi.fn(() => 'blob:document');
  const revokeObjectURL = vi.fn();
  vi.stubGlobal('URL', class extends OriginalURL {
    static createObjectURL = createObjectURL;
    static revokeObjectURL = revokeObjectURL;
  });
  vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});
  return { fetch, createObjectURL, revokeObjectURL };
}

it('keeps corporate requests in the explicitly opened banking workspace', async () => {
  const fetch = vi.fn(async () => ({
    ok: true,
    json: async () => ({ accounts: [], corporate: {} }),
  }));
  vi.stubGlobal('fetch', fetch);
  show(<CorporatePayments />);
  await screen.findByRole('heading', { name: 'Payment status' });
  expect(fetch).toHaveBeenCalledWith('/api/corporate?cookie=banking-workspace',
    expect.objectContaining({ method: 'GET', credentials: 'include' }));
});

it('shows account currencies separately instead of adding unlike balances', () => {
  context.state = { data: { accounts: [
    { id: 'gbp', type: 'checking', nickname: 'Sterling', account_number: '1234', currency: 'GBP', current_balance: 25, available_balance: 25 },
    { id: 'eur', type: 'checking', nickname: 'Euro', account_number: '5678', currency: 'EUR', current_balance: 30, available_balance: 30 },
  ] } };
  show(<Dashboard />);
  expect(screen.getByText('Sterling: £25.00')).toBeInTheDocument();
  expect(screen.getByText('Euro: €30.00')).toBeInTheDocument();
  expect(screen.queryByText('$55.00')).not.toBeInTheDocument();
});

it.each([
  ['/api', `${window.location.origin}/api`],
  ['https://bank.example.test/banking/api/', 'https://bank.example.test/banking/api'],
])('downloads statement bytes from %s with the workspace pin and dynamic years', async (baseUrl, apiUrl) => {
  api.baseUrl = baseUrl;
  context.state = { data: { accounts: [{ id: 'gbp', nickname: 'Sterling', statements: [
    { id: 'statement-1', period: '2030-03', url: '/api/statements/statement-1' },
  ] }] } };
  const blob = new Blob(['{"statement":"actual"}'], { type: 'application/json' });
  const { fetch, createObjectURL, revokeObjectURL } = stubDownload(blob);
  show(<Statements />);
  expect(screen.getAllByRole('option', { name: '2030' })).toHaveLength(1);
  await userEvent.click(screen.getByRole('button', { name: 'Download' }));
  await waitFor(() => expect(createObjectURL).toHaveBeenCalledWith(blob));
  expect(fetch).toHaveBeenCalledWith(`${apiUrl}/statements/statement-1?cookie=banking-workspace`,
    { credentials: 'include' });
  expect(revokeObjectURL).toHaveBeenCalledWith('blob:document');
});

it('downloads a bank-hosted tax document in the selected workspace', async () => {
  api.baseUrl = 'https://bank.example.test:9443/banking/api';
  const url = `${api.baseUrl}/files/tax-1.pdf?download=1`;
  context.state = { data: { tax_documents: [{ id: 'tax-1', year: 2030, type: '1099-INT', url }] } };
  const blob = new Blob(['tax document'], { type: 'application/pdf' });
  const { fetch, createObjectURL } = stubDownload(blob);
  show(<Statements />);
  await userEvent.click(screen.getByRole('tab', { name: 'Tax Documents' }));
  await userEvent.click(screen.getByRole('button', { name: 'Download' }));
  await waitFor(() => expect(createObjectURL).toHaveBeenCalledWith(blob));
  expect(fetch).toHaveBeenCalledExactlyOnceWith(`${url}&cookie=banking-workspace`,
    { credentials: 'include' });
});

it.each([
  ['statement', 'https://other.example.test/api/statement.pdf?ticket=123'],
  ['tax document', '//other.example.test/api/tax.pdf'],
  ['tax document', '/api-external/tax.pdf'],
])('downloads a %s at %s without forwarding the bank workspace', async (kind, url) => {
  context.state = { data: kind === 'statement' ? { accounts: [{
    id: 'gbp', nickname: 'Sterling', statements: [{ id: 'statement-1', period: '2030-03', url }],
  }] } : { tax_documents: [{ id: 'tax-1', year: 2030, type: '1099-INT', url }] } };
  const blob = new Blob(['document'], { type: 'application/pdf' });
  const { fetch, createObjectURL } = stubDownload(blob);
  show(<Statements />);
  if (kind === 'tax document') {
    await userEvent.click(screen.getByRole('tab', { name: 'Tax Documents' }));
  }
  await userEvent.click(screen.getByRole('button', { name: 'Download' }));
  await waitFor(() => expect(createObjectURL).toHaveBeenCalledWith(blob));
  expect(fetch).toHaveBeenCalledExactlyOnceWith(new URL(url, document.baseURI).href,
    { credentials: 'omit', referrerPolicy: 'no-referrer' });
});
