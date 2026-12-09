import React, { useState, useEffect, useRef, useCallback } from 'react';
import { Mic, Plus, ChevronDown, ArrowUpRight, Send } from 'lucide-react';
import { useAppStore } from '../../store';
import { ROLES, ROLE_COLORS, VIEWS, PROJECTS } from '../../data/views';
import type { RoleId, ViewId } from '../../types';
import { useScrollbar } from '../../hooks/useScrollbar';
import './ChatPanel.css';

const CHAT_CONTEXT = {
  dashboard: {
    lbl: 'Dev Assistant',
    sub: 'Story context · coverage gaps · code review',
    pills: ['Coverage', 'Brief', 'PR check'],
    messages: [{ role: 'bot' as const, text: 'I noticed a requirement conflict on your active story ENG-4419 against BR-034 (audit trigger). Would you like to review the conflict or see the 4 newly drafted ACs?' }],
    quickPrompts: ['Review conflict', 'Show draft ACs'],
    placeholder: 'Ask about your active story...'
  },
  intelligence: {
    lbl: 'RI Chat',
    sub: 'Requirements analyst · elicitation · AC generation',
    pills: ['Conflicts', 'Enhance', 'Transcripts'],
    messages: [{ role: 'bot' as const, text: 'I detected a logic clash between draft story REQ-142 and active business rule BR-08. Should we resolve this conflict before enhancing the 5 vague Jira tickets?' }],
    quickPrompts: ['Resolve conflict', 'Enhance vague stories'],
    placeholder: 'Ask about requirements...'
  },
  development: {
    lbl: 'Dev Assistant',
    sub: 'Code quality · architecture · gates',
    pills: ['Policies', 'Arch Review', 'PRs'],
    messages: [{ role: 'bot' as const, text: 'Your recent commit has 2 policy violations (missing error boundary and console.log). This is blocking the Security gate. Want me to generate an auto-fix?' }],
    quickPrompts: ['Generate auto-fix', 'View violations'],
    placeholder: 'Ask about code or gates...'
  },
  quality: {
    lbl: 'QA Assistant',
    sub: 'Test coverage · compliance · UAT',
    pills: ['UAT', 'Compliance', 'Drift'],
    messages: [{ role: 'bot' as const, text: 'There is an open PCI-DSS compliance gap (missing encryption at rest). I have an auto-fix queued. Should I apply it now or do you want to review the 3 stale test cases first?' }],
    quickPrompts: ['Apply PCI-DSS fix', 'Review stale tests'],
    placeholder: 'Ask about quality or compliance...'
  },
  release: {
    lbl: 'Release Ops',
    sub: 'Pipelines · deployments · feature flags',
    pills: ['Gates', 'Canary', 'Flags'],
    messages: [{ role: 'bot' as const, text: 'Pre-Prod is currently blocked at the manual gate for FlowLine-api@v2.4.1. Also, the v2.5.0 canary launches in 2h. Need help unblocking or reviewing the plan?' }],
    quickPrompts: ['View manual gate', 'Review canary plan'],
    placeholder: 'Ask about releases or pipelines...'
  },
  insights: {
    lbl: 'Exec Assistant',
    sub: 'Portfolio risk · ROI · engineering metrics',
    pills: ['Budget', 'Dependencies', 'Bottlenecks'],
    messages: [{ role: 'bot' as const, text: 'Warning: AI cost centre is at 91% of budget ($18.2k consumed). Also, there is a critical dependency graph cycle between Checkout and Auth. What would you like to tackle first?' }],
    quickPrompts: ['Optimise budget', 'View dependency cycle'],
    placeholder: 'Ask about metrics or risks...'
  },
  admin: {
    lbl: 'Workspace Admin',
    sub: 'Security · access · infrastructure',
    pills: ['Keys', 'Budget', 'Users'],
    messages: [{ role: 'bot' as const, text: 'Action required: 2 Production API keys are expiring in 24h. Token budget is also at 82% with an overage projected. Should I rotate the keys now?' }],
    quickPrompts: ['Rotate expiring keys', 'Adjust token cap'],
    placeholder: 'Ask about workspace settings...'
  }
} as const;

type Message = { role: 'user' | 'bot'; text: string; options?: string[] };
type UploadedFlow = {question: string; options: string[]}[];

export const ChatPanel: React.FC = () => {
  const { activeView, chatRole, setChatRole, chatHidden, chatOverride } = useAppStore();
  const [input, setInput] = useState('');
  const [roleOpen, setRoleOpen] = useState(false);
  const [flowMessages, setFlowMessages] = useState<Message[]>([]);
  const [uploadedFlow, setUploadedFlow] = useState<UploadedFlow>([]);
  const [currentQIndex, setCurrentQIndex] = useState(0);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const listRef = useScrollbar<HTMLDivElement>();
  const skipResetRef = useRef(false);
  const base = CHAT_CONTEXT[activeView as keyof typeof CHAT_CONTEXT] || CHAT_CONTEXT.dashboard;
  const ctx = chatOverride
    ? { ...base, pills: chatOverride.pills!, messages: chatOverride.messages!, placeholder: chatOverride.placeholder!, quickPrompts: chatOverride.quickPrompts ?? base.quickPrompts }
    : base;

  const scrollToBottom = useCallback(() => {
    listRef.current?.scrollTo({ top: listRef.current.scrollHeight, behavior: 'smooth' });
  }, [listRef]);

  useEffect(() => {
    if (skipResetRef.current) {
      skipResetRef.current = false;
      setTimeout(scrollToBottom, 50);
      return;
    }
    setFlowMessages(ctx.messages.map((m) => ({ role: m.role, text: m.text } as Message)));
    setUploadedFlow([]);
    setCurrentQIndex(0);
    setTimeout(scrollToBottom, 50);
  }, [activeView, chatOverride, ctx.messages, scrollToBottom]);

  const parseFlow = (text: string): { view: string | null, project: string | null, flow: UploadedFlow } => {
    const lines = text.split('\n').map(l => l.trim()).filter(Boolean);
    const flow: UploadedFlow = [];
    let view: string | null = null;
    let project: string | null = null;
    let i = 0;
    while (i < lines.length) {
      if (lines[i].toLowerCase().startsWith('/#/')) {
        const fullPath = lines[i].substring(3).trim();
        const parts = fullPath.split('/');
        view = parts[0].toLowerCase();
        if (parts.length > 1) project = decodeURIComponent(parts.slice(1).join('/')).toLowerCase().replace(/\s+/g, '-');
        i++;
        continue;
      }
      if (lines[i].startsWith('question')) {
        i++;
        let question = '';
        while (i < lines.length && !lines[i].toLowerCase().startsWith('answers') && !lines[i].startsWith('question') && !lines[i].toLowerCase().startsWith('/#/')) {
          question += lines[i] + '\n';
          i++;
        }
        question = question.trim();
        if (lines[i]?.toLowerCase().startsWith('answers')) {
          i++;
          const options: string[] = [];
          while (i < lines.length && !lines[i].startsWith('question') && !lines[i].toLowerCase().startsWith('/#/')) {
            options.push(lines[i]);
            i++;
          }
          if (question && options.length > 0) flow.push({question, options});
        }
      } else i++;
    }
    return { view, project, flow };
  };

  const handleUpload = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    file.text().then(text => {
      const { view, project, flow } = parseFlow(text);
      if (flow.length > 0) {
        if (view && Object.keys(CHAT_CONTEXT).includes(view)) {
          if (view !== activeView) {
            skipResetRef.current = true;
            useAppStore.setState({ activeView: view as ViewId });
          }
          if (project) {
            let matchedProject = project;
            for (const wsProjects of Object.values<Array<{ name: string; meta: string; badge?: string }>>(PROJECTS)) {
              const found = wsProjects.find(p => p.name.toLowerCase().replace(/\s+/g, '-') === project);
              if (found) {
                matchedProject = found.name;
                break;
              }
            }
            useAppStore.setState({ currentProject: matchedProject });
          }
          const viewConfig = VIEWS.find(v => v.id === view);
          if (viewConfig?.role) setChatRole(viewConfig.role as RoleId);
        }
        setUploadedFlow(flow);
        setCurrentQIndex(0);
        const firstMsg: Message = { role: 'bot', text: flow[0].question, options: flow[0].options };
        setFlowMessages([firstMsg]);
        scrollToBottom();
      }
    });
    e.target.value = '';
  };

  const handleOption = (option: string) => {
    const userMsg: Message = { role: 'user', text: option };
    setFlowMessages(prev => [...prev, userMsg]);
    scrollToBottom();
    const nextIndex = currentQIndex + 1;
    setCurrentQIndex(nextIndex);
    if (nextIndex < uploadedFlow.length) {
      const nextQ = uploadedFlow[nextIndex];
      const nextMsg: Message = { role: 'bot', text: nextQ.question, options: nextQ.options };
      setFlowMessages(prev => [...prev, nextMsg]);
    } else {
      const doneMsg: Message = { role: 'bot', text: '**Flow complete! Ready for Jira sync.**' };
      setFlowMessages(prev => [...prev, doneMsg]);
    }
    scrollToBottom();
  };

  const sendMessage = () => {
    const trimmed = input.trim();
    if (!trimmed) return;
    const userMsg: Message = { role: 'user', text: trimmed };
    setFlowMessages(prev => [...prev, userMsg]);
    setInput('');
    scrollToBottom();
  };

  const allMessages = flowMessages.length > 0 ? flowMessages : ctx.messages.map((m) => ({ role: m.role, text: m.text } as Message));

  return (
    <aside className={`chat-panel chrome${chatHidden ? ' chat-panel--hidden' : ''}`}>
      <div className="chat-content scrollable" ref={listRef}>
        <div className="lbl">{ctx.lbl}</div>
        <div className="chat-sub">{ctx.sub}</div>
        <div className="pill-row" style={{ marginTop: 8 }}>
          {ctx.pills.map((p: string) => <span key={p} className="soft-pill">{p}</span>)}
        </div>

        <div className="chat-messages">
          {allMessages.map((m: Message, i: number) => (
            <div key={i} className={`message ${m.role}`}>
              <div className="message-text">{m.text}</div>
              {m.options && m.role === 'bot' && (
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.5rem', marginTop: '0.75rem' }}>
                  {m.options.map((opt: string, j: number) => (
                    <button
                      key={j}
                      style={{
                        background: 'var(--bg-2)',
                        border: '1px solid var(--border)',
                        padding: '0.375rem 0.875rem',
                        borderRadius: '0.375rem',
                        fontSize: '0.875rem',
                        cursor: 'pointer',
                        color: 'var(--text)',
                        transition: 'all 0.2s'
                      }}
                      onClick={() => handleOption(opt)}
                      onMouseEnter={e => e.currentTarget.style.background = 'var(--bg-1)'} 
                      onMouseLeave={e => e.currentTarget.style.background = 'var(--bg-2)'} 
                    >
                      {opt}
                    </button>
                  ))}
                </div>
              )}
            </div>
          ))}
        </div>

        <div style={{ marginTop: 4 }}>
          <div className="lbl" style={{ marginBottom: 7 }}>Quick prompts</div>
          <div className="quick-stack">
            {ctx.quickPrompts?.map((q: string) => (
              <button key={q} className="quick-item" onClick={() => {
                setFlowMessages(prev => [...prev, { role: 'user', text: q }]);
                setTimeout(scrollToBottom, 50);
              }}>
                {q} <ArrowUpRight style={{ width: '0.8125em', height: '0.8125em', flexShrink: 0 }} />
              </button>
            ))}
          </div>
        </div>
      </div>

      <div className="composer">
        <textarea
          id="chatInput"
          placeholder={ctx.placeholder}
          value={input}
          onChange={e => setInput(e.target.value)}
          onFocus={e => { e.target.placeholder = ''; }}
          onBlur={e => { if (!e.target.value) e.target.placeholder = ctx.placeholder; }}
          onKeyDown={e => {
            if (e.key === 'Enter' && !e.shiftKey) {
              e.preventDefault();
              sendMessage();
            }
          }}
          rows={1}
          style={{ resize: 'none', flex: 1 }}
        />
        <div className="composer-foot">
          <div className="composer-left">
            <input ref={fileInputRef} type="file" accept=".txt" style={{display: 'none'}} onChange={handleUpload} />
            <button className="composer-add" onClick={() => fileInputRef.current?.click()} title="Upload flow (.txt)">
              <Plus size={16} />
            </button>
          </div>
          <div className="composer-right">
            <div className="role-wrap" style={{ position: 'relative' }}>
              <button className="composer-model" onClick={() => setRoleOpen(!roleOpen)}>
                <span>{chatRole}</span>
                <ChevronDown size={11} />
              </button>
              {roleOpen && (
                <div className="role-dropdown open" style={{ bottom: 'calc(100% + 8px)', top: 'auto' }}>
                  {ROLES.map(r => (
                    <button key={r} className={`role-item ${chatRole === r ? 'selected' : ''}`}
                      onClick={() => { setChatRole(r as RoleId); setRoleOpen(false); }}>
                      <span className="role-dot" style={{ background: ROLE_COLORS[r] }} />
                      {r}
                    </button>
                  ))}
                </div>
              )}
            </div>
            <button className="composer-mic"><Mic size={14} /></button>
            <button 
              className="composer-send" 
              onClick={sendMessage} 
              disabled={!input.trim()}
              style={{ opacity: input.trim() ? 1 : 0.5 }}
              title="Send message"
            >
              <Send size={14} />
            </button>
          </div>
        </div>
      </div>
    </aside>
  );
};
