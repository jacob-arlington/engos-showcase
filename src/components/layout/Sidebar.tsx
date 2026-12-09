import React from 'react';
import {
  LayoutDashboard, BrainCircuit, Code2, ShieldCheck,
  Rocket, BarChart2, Settings2, MessageSquare,
  PanelLeft
} from 'lucide-react';
import { useAppStore } from '../../store';
import { useScrollbar } from '../../hooks/useScrollbar';
import { VIEWS, ROLE_ALLOWED_VIEWS } from '../../data/views';
import type { ViewId } from '../../types';
import './Sidebar.css';

const NAV_ICONS: Record<string, React.ReactNode> = {
  'layout-dashboard': <LayoutDashboard />,
 'brain-circuit':<BrainCircuit />,
 'code-2':<Code2 />,
 'shield-check':<ShieldCheck />,
 'rocket':<Rocket />,
 'bar-chart-2':<BarChart2 />,
 'settings-2':<Settings2 />,
};

export const Sidebar: React.FC = () => {
 const { activeView, setView, sidebarExpanded, setSidebarExpanded, setChatHidden, userRole } = useAppStore();
 const sidebarRef = useScrollbar<HTMLElement>();

 const handleNavClick = (id: ViewId) => {
 setView(id);
 };

 const allowedViews = ROLE_ALLOWED_VIEWS[userRole];
 const visibleNavViews = VIEWS.filter(v => v.id !== 'admin' && allowedViews.includes(v.id));
 const showAdmin = allowedViews.includes('admin');

 return (
<aside className={`sidebar chrome scrollable ${sidebarExpanded ? 'expanded' : ''}`} ref={sidebarRef}>
 {/* Top */}
<div className="sidebar-top">
<div className="logo">
<svg viewBox="0 0 323.75 325.61" xmlns="http://www.w3.org/2000/svg">
<path d="M123.52,209.36l136.13-78.74c-18.67-54.54-76.36-82.44-129.57-64.56-52.6,17.67-82.22,74.87-64.36,128.78l-53.03,30.98C-25.15,135.05,24.93,32.23,119.29,5.97c93.89-26.14,190.61,36.32,204.46,134.13l-130.58,75.36c-21.77,12.56-48.61,11.04-69.65-6.1Z"/>
<path d="M86.37,230.72c31.52,35.19,83.64,45.42,124.87,21.75l112.09-64.35c-9.69,63.75-56.88,114.54-116.05,131.26-64.89,18.34-132.9-4.58-174.01-57.88l53.11-30.78Z"/>
<path d="M201.84,116.32l-98.86,57.09c-4.81-24.83,7.01-49.87,28.09-62.53,21.83-13.11,49.55-12.19,70.77,5.44Z"/>
</svg>
</div>
<button
 className="nav-btn ri-btn active"
 onClick={() => { setChatHidden(false); document.getElementById('chatInput')?.focus(); }}
 data-tip="RI Assistant"
 >
<span className="nav-icon"><MessageSquare /></span>
<span className="nav-label">RI Chat</span>
</button>
</div>

 {/* Main nav */}
<nav className="nav-group">
 {visibleNavViews.map(v => (
<button
 key={v.id}
 className={`nav-btn ${activeView === v.id ? 'active' : ''}`}
 data-tip={v.title}
 onClick={() => handleNavClick(v.id)}
 >
<span className="nav-icon">{NAV_ICONS[v.icon]}</span>
<span className="nav-label">{v.title}</span>
</button>
 ))}
</nav>

 {/* Bottom */}
<div className="nav-bottom">
<div className="nav-divider" />
<button
 className="nav-btn"
 id="captionToggle"
 aria-label={sidebarExpanded ? 'Collapse sidebar' : 'Expand sidebar'}
 aria-expanded={sidebarExpanded}
 data-tip={sidebarExpanded ? 'Collapse sidebar' : 'Expand sidebar'}
 onClick={() => setSidebarExpanded(!sidebarExpanded)}
 >
<span className="nav-icon"><PanelLeft /></span>
<span className="nav-label">{sidebarExpanded ? 'Collapse sidebar' : 'Expand sidebar'}</span>
</button>
{showAdmin && (
<button
 className={`nav-btn ${activeView === 'admin' ? 'active' : ''}`}
 data-tip="Admin"
 onClick={() => handleNavClick('admin')}
 >
<span className="nav-icon"><Settings2 /></span>
<span className="nav-label">Admin</span>
</button>
)}
</div>
</aside>
 );
};
