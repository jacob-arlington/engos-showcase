import './styles/globals.css';
import './styles/layout.css';
import { useAppStore } from './store';
import { AppShell } from './components/layout/AppShell';
import { Onboarding } from './components/onboarding/Onboarding';
import { Login } from './components/auth/Login';
import { WorkspaceJoinDialog } from './components/admin/WorkspaceJoinDialog';
import { useEffect, useRef } from 'react';

function App() {
  const { isAuthenticated, userRole, activeView, setView, defaultViewForRole, workspaceJoinOpen, setWorkspaceJoinOpen } = useAppStore();
  const navigated = useRef(false);

  // Navigate to role-appropriate default view on first login, avoiding infinite loops
  useEffect(() => {
    if (isAuthenticated && !navigated.current) {
      const path = window.location.hash.replace(/^#\/?/, '').split('?')[0];
      // AppShell resolves explicit links and applies role access after project lookup.
      if (!path) {
        const defaultView = defaultViewForRole(userRole);
        if (defaultView !== activeView) setView(defaultView);
      }
      navigated.current = true;
    }
  }, [isAuthenticated, userRole, activeView, setView, defaultViewForRole]);

  if (!isAuthenticated) {
    return <Login />;
  }

  return (
    <>
      <AppShell />
      <Onboarding />
      {workspaceJoinOpen && <WorkspaceJoinDialog onClose={() => setWorkspaceJoinOpen(false)} />}
    </>
  );
}

export default App;
