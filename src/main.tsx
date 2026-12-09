import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import App from './App';
import { BrowserSessionBoundary } from './components/auth/BrowserSessionBoundary';

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <BrowserSessionBoundary><App /></BrowserSessionBoundary>
  </StrictMode>
);
