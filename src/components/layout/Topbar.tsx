import React, { useState, useRef, useEffect } from 'react';
import { Bell, User, Moon, Sun, Clock, SlidersHorizontal, Library, ChevronDown } from 'lucide-react';
import { useAppStore } from '../../store';
import { WorkspaceSwitcher } from './WorkspaceSwitcher';
import { ROLE_SDL_STAGE } from '../../data/views';
import type { EnvironmentId, RoleId, ViewId } from '../../types';
import './Topbar.css';
import { browserSignInUrl, signOutBrowserSession } from '../../api/browserSession';

const EnvironmentSwitcher: React.FC = () => {
  const { currentEnvironment, setEnvironment } = useAppStore();
  const [open, setOpen] = useState(false);
  const envOptions: EnvironmentId[] = ['Dev', 'UAT', 'Prod'];

  return (
    <div className="ws-switcher env-switcher" tabIndex={0} onBlur={(event) => {
      if (!event.currentTarget.contains(event.relatedTarget as Node)) setOpen(false);
    }}>
      <button type="button" className="ws-btn" onClick={() => setOpen(previous => !previous)} aria-haspopup="listbox" aria-expanded={open}>
        <span className="ws-workspace">{currentEnvironment}</span>
        <ChevronDown size={14} style={{ color: 'var(--muted-2)' }} />
      </button>
      {open && (
        <div className="env-dropdown">
          {envOptions.map(environment => (
            <button key={environment} type="button" className={`ws-item env-item ${environment === currentEnvironment ? 'selected' : ''}`}
              onClick={() => { setEnvironment(environment); setOpen(false); }}>
              <div className="ws-item-name">{environment}</div>
            </button>
          ))}
        </div>
      )}
    </div>
  );
};

export const Topbar: React.FC = () => {
  const { theme, toggleTheme, fontSize, setFontSize, activeView, setView, timelineHidden, setTimelineHidden, currentProject } = useAppStore();
  const VIEWS_MAP: Record<string, string> = {
    dashboard: 'My Dashboard', intelligence: 'Intelligence & Evidence',
    development: 'Development', quality: 'Quality & Security',
    release: 'Release & Deployment', insights: 'Insights & Command', admin: 'Admin',
    projectsettings: 'Project Settings', projectlibrary: 'Project Library',
  };

  const [notifOpen, setNotifOpen] = useState(false);
  const [profileOpen, setProfileOpen] = useState(false);
  const notifRef = useRef<HTMLDivElement>(null);
  const profileRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const handler = (e: MouseEvent) => {
      if (!notifRef.current?.contains(e.target as Node)) setNotifOpen(false);
      if (!profileRef.current?.contains(e.target as Node)) setProfileOpen(false);
    };
    document.addEventListener('mousedown', handler);
    return () => document.removeEventListener('mousedown', handler);
  }, []);

  const fontLabels = ['Aa', 'A+', 'A++', 'A+++', 'A++++'];

  return (
    <div className="topbar">
      <div className="topbar-left">
        <div className="title">
          <h2>{VIEWS_MAP[activeView] || 'My Dashboard'}</h2>
        </div>
        <WorkspaceSwitcher />
        <EnvironmentSwitcher />
        {currentProject && currentProject !== 'All Projects' && (
          <>
            <div className="topbar-icon-wrap">
              <button type="button" className={`circle-btn topbar-btn ps-btn${activeView === 'projectsettings' ? ' ps-active' : ''}`}
                onClick={() => setView('projectsettings' as ViewId)} aria-label="Project Settings">
                <span className="circle-btn-inner"><SlidersHorizontal size={16} /></span>
                <span className="topbar-btn-label ps-btn-label">Project Settings</span>
              </button>
            </div>
            <div className="topbar-icon-wrap">
              <button type="button" className={`circle-btn topbar-btn pl-btn${activeView === 'projectlibrary' ? ' pl-active' : ''}`}
                onClick={() => setView('projectlibrary' as ViewId)} aria-label="Project Library">
                <span className="circle-btn-inner"><Library size={16} /></span>
                <span className="topbar-btn-label pl-btn-label">Project Library</span>
              </button>
            </div>
          </>
        )}
      </div>

<div className="topbar-right">
 {/* Font adjuster */}
<div className="font-adjuster">
<button className="font-btn" onClick={() => setFontSize(fontSize -1)} disabled={fontSize ===0}>−</button>
<div className="font-sep" />
<span className="font-level">{fontLabels[fontSize]}</span>
<div className="font-sep" />
<button className="font-btn" onClick={() => setFontSize(fontSize +1)} disabled={fontSize ===4}>+</button>
</div>

 {/* Theme toggle */}
<button
 className={`theme-switch ${theme === 'light' ? 'light' : ''}`}
 onClick={toggleTheme}
 aria-label="Toggle theme"
 >
<span className="theme-switch-thumb">
 {theme === 'dark' ?<Moon size={12} /> :<Sun size={12} />}
</span>
</button>

        {/* Notifications */}
        <div className="tb-drop-group" ref={notifRef}>
          <div className="topbar-icon-wrap">
            <button type="button" className="circle-btn topbar-btn" onClick={() => { setNotifOpen(!notifOpen); setProfileOpen(false); }} aria-expanded={notifOpen} aria-label="Notifications">
              <span className="topbar-btn-label">Notifications</span>
              <span className="circle-btn-inner"><Bell size={16} /></span>
            </button>
          </div>
          {notifOpen && <NotifPanel />}
        </div>

        {/* Timeline toggle */}
        <button
          className={`tl-switch ${timelineHidden ? '' : 'active'}`}
          onClick={() => setTimelineHidden(!timelineHidden)}
          aria-label="Toggle timeline"
        >
          <span className="tl-switch-thumb"><Clock size={12} /></span>
        </button>

        {/* Profile */}
        <div className="tb-drop-group" ref={profileRef}>
          <div className="topbar-icon-wrap">
            <span className="circle-btn topbar-btn" onClick={() => { setProfileOpen(!profileOpen); setNotifOpen(false); }}>
              <span className="topbar-btn-label">Profile</span>
              <span className="circle-btn-inner"><User size={16} /></span>
            </span>
          </div>
          {profileOpen && <ProfilePanel />}
        </div>
</div>
</div>
 );
};

const NotifPanel: React.FC = () => {
 return (
<div className="dropdown-panel notif-panel" style={{ width: 'max-content', minWidth: '320px', maxWidth: '450px' }}>
<div className="panel-head space-between">
<span className="panel-title">Notifications</span>
</div>
<div className="panel-list">
  <div className="notif-item"><div className="notif-body"><div className="notif-text">No live notification feed is connected.</div><div className="notif-meta">Notifications will appear here when the notification API is available.</div></div></div>
</div>
</div>
 );
};

const ProfilePanel: React.FC = () => {
  const { logout, userName, userRole, currentWorkspace, authMode } = useAppStore();
  const [signingOut, setSigningOut] = useState(false);
  const [authError, setAuthError] = useState('');
  const sdlStage = ROLE_SDL_STAGE[userRole as RoleId];

 const handleLogout = async () => {
   if (signingOut) return;
   setSigningOut(true); setAuthError('');
   try { if (authMode === 'oidc') await signOutBrowserSession(); logout(); }
   catch (cause) { setAuthError(cause instanceof Error ? cause.message : 'Sign-out failed.'); setSigningOut(false); }
 };

 return (
<div className="dropdown-panel profile-panel">
<div className="panel-head">
<span aria-hidden="true" style={{ width:42, height:42, borderRadius:12, flexShrink:0, border: '1px solid rgba(111,146,255,.24)', display:'grid', placeItems:'center', background:'#3d5fc4' }}>{userName.substring(0,2).toUpperCase()}</span>
<div>
<div style={{ fontSize: '.8125rem', fontWeight:600, color: '#dde6ff' }}>{userName}</div>
<div style={{ fontSize: '.625rem', color: 'var(--muted-2)', marginTop:2 }}>
  {userRole}{currentWorkspace ? ` · ${currentWorkspace}` : ''}
</div>
<div style={{ fontSize: '.625rem', color: 'var(--accent)', marginTop:2 }}>Stage: {sdlStage}</div>
</div>
</div>
<div className="panel-list">
{['Account settings', 'Security & privacy', 'Notification preferences', 'Keyboard shortcuts'].map(item => (
  <div key={item} className="profile-item">{item}</div>
))}
{authMode === 'development' && <a className="profile-item" href={browserSignInUrl()}>Sign in with verified account</a>}
{authError && <p role="alert">{authError}</p>}
<button type="button" className="profile-item danger" disabled={signingOut} onClick={() => void handleLogout()}>{signingOut ? 'Signing out...' : 'Sign out'}</button>
{authMode === 'oidc' && <p>EngOS sign-out ends this app session, not the identity-provider browser session.</p>}
</div>
</div>
 );
};
