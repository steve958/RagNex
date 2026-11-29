import React from 'react';
import { BrowserRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

import App from './App';
import { ErrorBoundary } from './components/common/ErrorBoundary';
import { ToastProvider } from './components/common/ToastProvider';
import { AuthProvider } from './store/auth';

/** The whole app with its providers, as main.tsx mounts it. A separate component so a
 *  test can render exactly this tree. */
export const Root: React.FC<{ queryClient?: QueryClient }> = ({ queryClient }) => {
  const [client] = React.useState(() => queryClient ?? new QueryClient());
  return (
    <QueryClientProvider client={client}>
      <BrowserRouter>
        <ErrorBoundary>
          {/* Inside the query client: signing in or out clears its cache. */}
          <AuthProvider>
            <ToastProvider>
              <App />
            </ToastProvider>
          </AuthProvider>
        </ErrorBoundary>
      </BrowserRouter>
    </QueryClientProvider>
  );
};
