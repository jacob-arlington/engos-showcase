import React, { useState } from 'react';
import { useAppStore } from '../../store';
import type { RoleId } from '../../types';
import './Login.css';
import { browserSignInUrl } from '../../api/browserSession';

const PERSONAS: Array<{ id: RoleId; title: string; desc: string; color: string }> = [
  { id: 'Developer',       title: 'Developer',              desc: 'Build and test features',              color: 'var(--blue)' },
  { id: 'BA / PO',         title: 'BA / Product Owner',     desc: 'Elicit & manage requirements',         color: 'var(--purple)' },
  { id: 'QA Engineer',     title: 'QA Engineer',            desc: 'Generate and execute tests',           color: 'var(--cyan)' },
  { id: 'QA Lead',         title: 'QA Lead / Manager',      desc: 'Test approvals and quality oversight',  color: '#b196ff' },
  { id: 'SDET',            title: 'SDET',                   desc: 'Automation scripts, CI & coverage',    color: '#38bdf8' },
  { id: 'Release Manager', title: 'Release Manager',        desc: 'Approve and manage deployments',       color: 'var(--green)' },
  { id: 'DevSecOps',       title: 'DevSecOps',              desc: 'Security, compliance & supply chain',  color: '#f97316' },
  { id: 'Eng Manager',     title: 'Engineering Manager',    desc: 'Govern AI agents & team',              color: 'var(--orange)' },
  { id: 'Stakeholder',     title: 'Executive / Stakeholder', desc: 'View high-level metrics',             color: 'var(--gray)' },
  { id: 'Admin',           title: 'Admin',                  desc: 'Full access to all views and cards',   color: '#f472b6' },
  { id: 'Super Admin',     title: 'Super Admin',            desc: 'Platform controls · access must be granted', color: '#fb7185' },
];

export const Login: React.FC = () => {
  const [step, setStep] = useState<'name' | 'persona'>('name');
  const [fullName, setFullName] = useState('');
  const [selectedPersona, setSelectedPersona] = useState<RoleId | null>(null);
  const { login, developmentSignInEnabled } = useAppStore();

  const handleNameSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (fullName.trim()) {
      setStep('persona');
    }
  };

  const handlePersonaSelect = (persona: RoleId) => {
    setSelectedPersona(persona);
    login(fullName, persona);
  };

  return (
    <div className="login-wrapper">
      <div className="login-container">
        <div className="login-header">
          <h1>Engineering OS</h1>
          <p>The operating system for AI-assisted software engineering</p>
        </div>

        <div className="login-form">
          <a className="low-btn" href={browserSignInUrl()}>Sign in with EngOS account</a>
          <p>Use your verified account for workspace invitations. Identity-provider sign-in may remain active after signing out of EngOS.</p>
          {developmentSignInEnabled && <p>Development-only name/persona access below is not verified identity.</p>}
        </div>

        {developmentSignInEnabled && step === 'name' && (
          <form onSubmit={handleNameSubmit} className="login-form">
            <label htmlFor="fullName">What's your name?</label>
            <input
              id="fullName"
              type="text"
              placeholder="e.g. Jacob Arlington"
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              autoFocus
              required
            />
            <button type="submit" disabled={!fullName.trim()}>
              Next
            </button>
          </form>
        )}

        {developmentSignInEnabled && step === 'persona' && (
          <div className="login-personas">
            <h2>Select your role, {fullName.split(' ')[0]}</h2>
            <div className="personas-grid">
              {PERSONAS.map((p) => (
                <button
                  key={p.id}
                  className={`persona-card ${selectedPersona === p.id ? 'selected' : ''}`}
                  onClick={() => handlePersonaSelect(p.id)}
                  style={{
                    borderColor: selectedPersona === p.id ? p.color : 'rgba(111,135,204,.2)',
                    boxShadow: selectedPersona === p.id ? `0 0 20px ${p.color}40` : 'none',
                  }}
                >
                  <div className="persona-dot" style={{ background: p.color }} />
                  <div className="persona-title">{p.title}</div>
                  <div className="persona-desc">{p.desc}</div>
                </button>
              ))}
            </div>
            <button
              type="button"
              className="login-back-btn"
              onClick={() => {
                setStep('name');
                setSelectedPersona(null);
              }}
            >
              <span style={{ marginRight: '8px' }}>←</span> Change name
            </button>
          </div>
        )}
      </div>

      <div className="login-footer">
        <p>This is a demo of Engineering OS, the governance layer for AI-assisted software delivery.</p>
        <p style={{ fontSize: '.75rem', color: 'var(--muted-2)', marginTop: '0.5rem' }}>
          See <strong>PERSONAS.md</strong> for detailed role descriptions and capabilities.
        </p>
      </div>
    </div>
  );
};
