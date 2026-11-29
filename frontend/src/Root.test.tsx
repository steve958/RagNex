import React from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';

import { Root } from './Root';

// The component tests wrap each component in the providers it needs; this renders the
// app as main.tsx mounts it, so a provider missing from the real tree fails here. (The
// app once never started: AuthProvider wasn't mounted, and every test still passed.)
describe('Root', () => {
  beforeEach(() => {
    window.localStorage.clear();
    window.history.pushState({}, '', '/');
    // ErrorBoundary logs what it catches; keep the output readable.
    vi.spyOn(console, 'error').mockImplementation(() => {});
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('starts signed out on the login page', async () => {
    render(<Root />);
    expect(await screen.findByRole('heading', { name: 'Login' })).toBeInTheDocument();
    expect(screen.queryByText('Something went wrong')).not.toBeInTheDocument();
    expect(window.location.pathname).toBe('/login');
  });
});
