import React from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { ChakraProvider } from '@chakra-ui/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import AccountDetails from './AccountDetails';

const fixture = vi.hoisted(() => ({ state: null }));
vi.mock('../contexts/StateContext', () => ({ useStateContext: () => ({ state: fixture.state }) }));
const show = (transaction) => {
  fixture.state = { data: { accounts: [{
    id: 'studio-checking', type: 'checking', nickname: 'Studio Checking',
    account_number: '12345678', currency: 'USD', available_balance: 500,
    current_balance: 500, transactions: [{
      id: 'native-credit-400', date: '2026-10-23T10:00:00Z', type: 'credit',
      description: 'Client balance transfer', amount: 400, running_balance: 500,
      ...transaction,
    }],
  }] } };
  render(<ChakraProvider><MemoryRouter initialEntries={['/accounts/studio-checking']}>
    <Routes><Route path='/accounts/:id' element={<AccountDetails />} /></Routes>
  </MemoryRouter></ChakraProvider>);
};

describe('native transaction bank reference', () => {
  afterEach(() => { fixture.state = null; });
  it('shows the bank reference when the customer expands a credit', async () => {
    show({ reference: 'BANK-ROSA-400' });
    fireEvent.click(await screen.findByRole('button', { name: 'Expand transaction details' }));
    expect(screen.getByText('Bank reference')).toBeInTheDocument();
    await waitFor(() => expect(screen.getByText('BANK-ROSA-400')).toBeVisible());
    expect(screen.queryByText('native-credit-400')).not.toBeInTheDocument();
  });
  it('uses the actual transaction ID when no separate bank reference exists', async () => {
    show({});
    fireEvent.click(await screen.findByRole('button', { name: 'Expand transaction details' }));
    await waitFor(() => expect(screen.getByText('native-credit-400')).toBeVisible());
  });
});
