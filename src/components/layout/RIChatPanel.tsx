import React, { useEffect, useRef, useState } from 'react';
import { History, LoaderCircle, Plus, Send } from 'lucide-react';
import { apiRequest } from '../../api/client';
import { useAppStore, riSessionScopeKey } from '../../store';
import { useScrollbar } from '../../hooks/useScrollbar';
import { RoleDropdown } from './RoleDropdown';
import { chatRoleForView } from '../../data/views';
import type { RoleId, ViewId } from '../../types';
import './ChatPanel.css';

type Message = { role: 'user' | 'assistant'; content: string; sprint_evidence_warning?: boolean; schedule_evidence_warning?: boolean; delivery_evidence_warning?: boolean };
type Conversation = { id: string; title: string; chat_role: RoleId; created_at: string; updated_at: string };
type ChatReply = { conversation: Conversation; assistant_message: Message };

export const RIChatPanel: React.FC = () => {
  const { activeView, baseView, currentProject, riSessionId, setRiSessionId, userRole, chatRole, setChatRole, chatOverride, setChatOverride } = useAppStore();
  const [mode, setMode] = useState<'general' | 'ri'>('general');
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [activeConversationId, setActiveConversationId] = useState<string | null>(null);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [historySearch, setHistorySearch] = useState('');
  const [historyQuery, setHistoryQuery] = useState('');
  const [historyOffset, setHistoryOffset] = useState(100);
  const [hasOlderChats, setHasOlderChats] = useState(false);
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState('');
  const [loadingConversations, setLoadingConversations] = useState(true);
  const [loadingMessages, setLoadingMessages] = useState(false);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState('');
  const listRef = useScrollbar<HTMLDivElement>();
  const requestGeneration = useRef(0);
  const skipNextLoad = useRef<string | null>(null);
  const mainView = activeView === 'projectsettings' || activeView === 'projectlibrary' ? baseView : activeView;
  const lastNavigation = useRef<{ view: ViewId; userRole: RoleId }>({ view: mainView, userRole });
  const riAvailable = activeView === 'intelligence' && Boolean(riSessionId);
  const usingRI = mode === 'ri' && riAvailable;
  const cardContext = chatOverride?.messages.map(message => message.text).join('\n').slice(0, 8000) || null;
  const projectScope = riSessionScopeKey(useAppStore.getState());
  const scope = `${projectScope}:${activeView}:${usingRI ? `ri:${riSessionId}` : `general:${activeConversationId ?? 'new'}:${cardContext ?? ''}`}:${chatRole}`;
  const lastProjectScope = useRef(projectScope);
  const messagesEndpoint = usingRI
    ? `/ri/sessions/${riSessionId}/messages`
    : activeConversationId
      ? `/chat/conversations/${activeConversationId}/messages`
      : null;
  const scopeRef = useRef(scope);
  scopeRef.current = scope;

  useEffect(() => {
    if (!chatOverride) return;
    requestGeneration.current++;
    setSending(false);
    setMode('general');
    setActiveConversationId(null);
    setMessages([]);
    setInput('');
    setError('');
    setHistoryOpen(false);
  }, [chatOverride]);

  useEffect(() => {
    if (lastProjectScope.current === projectScope) return;
    lastProjectScope.current = projectScope;
    requestGeneration.current++;
    setSending(false);
    setChatOverride(null);
    // A deliberate selection for the new context must survive clearing the old chat.
    if (useAppStore.getState().riSessionScope !== projectScope) setRiSessionId(null);
    setMode('general');
    setActiveConversationId(null);
    skipNextLoad.current = null;
    setMessages([]);
    setInput('');
    setError('');
    setHistoryOpen(false);
  }, [projectScope, setChatOverride, setRiSessionId]);

  useEffect(() => {
    let active = true;
    apiRequest<Conversation[]>('/chat/conversations')
      .then(result => {
        if (!active) return;
        setConversations(result);
        setHasOlderChats(result.length >= 100);
      })
      .catch(reason => { if (active) setError(reason instanceof Error ? reason.message : 'Could not load chat history.'); })
      .finally(() => { if (active) setLoadingConversations(false); });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    if (lastNavigation.current.view === mainView && lastNavigation.current.userRole === userRole) return;
    lastNavigation.current = { view: mainView, userRole };
    const role = chatRoleForView(mainView, userRole);
    requestGeneration.current++;
    setSending(false);
    setMode('general');
    setActiveConversationId(null);
    setMessages([]);
    setInput('');
    setError('');
    setHistoryOpen(false);
    setChatRole(role);
  }, [mainView, userRole, setChatRole]);

  useEffect(() => {
    if (mode === 'ri' && !riAvailable) setMode('general');
  }, [mode, riAvailable]);

  useEffect(() => {
    let active = true;
    if (!usingRI && activeConversationId && skipNextLoad.current === activeConversationId) {
      skipNextLoad.current = null;
      return () => { active = false; };
    }
    setError('');
    if (!messagesEndpoint) {
      setMessages([]);
      setLoadingMessages(false);
      return () => { active = false; };
    }
    setLoadingMessages(true);
    apiRequest<Message[]>(messagesEndpoint)
      .then(result => { if (active) setMessages(result.map(item => ({ role: item.role, content: item.content, sprint_evidence_warning: item.sprint_evidence_warning, schedule_evidence_warning: item.schedule_evidence_warning, delivery_evidence_warning: item.delivery_evidence_warning }))); })
      .catch(reason => { if (active) setError(reason instanceof Error ? reason.message : 'Could not load this conversation.'); })
      .finally(() => { if (active) setLoadingMessages(false); });
    return () => { active = false; };
  }, [messagesEndpoint, usingRI, activeConversationId]);

  useEffect(() => {
    listRef.current?.scrollTo({ top: listRef.current.scrollHeight, behavior: 'smooth' });
  }, [messages, sending, listRef]);

  const startNewChat = () => {
    setChatOverride(null);
    requestGeneration.current++;
    setSending(false);
    setMode('general');
    setActiveConversationId(null);
    setMessages([]);
    setInput('');
    setError('');
    setHistoryOpen(false);
    document.getElementById('chatInput')?.focus();
  };

  const loadHistory = async (search: string, offset = 0) => {
    setLoadingConversations(true);
    setError('');
    try {
      const result = await apiRequest<Conversation[]>(`/chat/conversations?offset=${offset}&search=${encodeURIComponent(search)}`);
      setConversations(previous => [...previous, ...result.filter(item => !previous.some(saved => saved.id === item.id))]);
      setHistoryQuery(search);
      setHistoryOffset(offset + 100);
      setHasOlderChats(result.length >= 100);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Could not load chat history.');
    } finally {
      setLoadingConversations(false);
    }
  };

  const openConversation = (conversationId: string) => {
    if (!usingRI && conversationId === activeConversationId) {
      setHistoryOpen(false);
      return;
    }
    if (usingRI || conversationId !== activeConversationId) {
      // Never display the previous transcript under the newly selected chat.
      setMessages([]);
      setLoadingMessages(true);
      skipNextLoad.current = null;
    }
    setChatOverride(null);
    requestGeneration.current++;
    setSending(false);
    const conversation = conversations.find(item => item.id === conversationId);
    if (conversation) setChatRole(conversation.chat_role);
    setMode('general');
    setActiveConversationId(conversationId);
    setHistoryOpen(false);
    setInput('');
    setError('');
  };

  const selectChatRole = (role: RoleId) => {
    if (role === chatRole) return;
    requestGeneration.current++;
    setSending(false);
    setChatOverride(null);
    setMode('general');
    setActiveConversationId(null);
    setMessages([]);
    setInput('');
    setError('');
    setHistoryOpen(false);
    setChatRole(role);
  };

  const sendMessage = async () => {
    const content = input.trim();
    if (!content || sending || loadingConversations || loadingMessages) return;
    const sentFrom = scope;
    const sentGeneration = requestGeneration.current;
    const stillSelected = () => scopeRef.current === sentFrom && requestGeneration.current === sentGeneration;
    setInput('');
    setSending(true);
    setError('');
    setMessages(previous => [...previous, { role: 'user', content }]);
    try {
      if (usingRI) {
        const result = await apiRequest<Message>(`/ri/sessions/${riSessionId}/messages`, {
          method: 'POST',
          body: JSON.stringify({ content, chat_role: chatRole }),
        });
        if (stillSelected()) setMessages(previous => [...previous, { role: 'assistant', content: result.content }]);
      } else {
        const result = await apiRequest<ChatReply>('/chat/messages', {
          method: 'POST',
          body: JSON.stringify({ conversation_id: activeConversationId, content, chat_role: chatRole, view: activeView, project_name: currentProject || null, card_context: cardContext }),
        });
        setConversations(previous => [result.conversation, ...previous.filter(item => item.id !== result.conversation.id)]);
        if (stillSelected()) {
          setMessages(previous => [...previous, result.assistant_message]);
          if (!activeConversationId) {
            skipNextLoad.current = result.conversation.id;
            setActiveConversationId(result.conversation.id);
          }
        }
      }
    } catch (reason) {
      if (stillSelected()) {
        if (!usingRI) {
          setMessages(previous => previous.slice(0, -1));
          setInput(content);
        }
        setError(reason instanceof Error ? reason.message : 'Chat could not answer. Please try again.');
      }
    } finally {
      if (requestGeneration.current === sentGeneration) setSending(false);
    }
  };

  const activeConversation = conversations.find(item => item.id === activeConversationId);
  const filteredHistory = conversations.filter(conversation => conversation.title.toLowerCase().includes(historyQuery.trim().toLowerCase()));
  const busy = loadingConversations || loadingMessages || sending;

  return (
    <aside className="chat-panel chrome">
      <div className="chat-panel-header">
        <div className="lbl">{usingRI ? 'Requirements Intelligence' : 'EngOS Chat'}</div>
        <div className="chat-toolbar">
          <button type="button" className="chat-tool-btn" onClick={startNewChat} aria-label="New chat" title="New chat"><Plus size={14} /> New</button>
          <button type="button" className={`chat-tool-btn${historyOpen ? ' active' : ''}`} onClick={() => { setMode('general'); setHistoryOpen(value => !value); }} aria-label="Chat history" aria-expanded={historyOpen} title="Chat history"><History size={14} /> History</button>
        </div>
      </div>
      <div className="chat-sub chat-current-title">{usingRI ? 'Saved to the selected RI session' : activeConversation?.title || 'New chat'}</div>
      {riAvailable && (
        <button type="button" className="chat-mode-btn" disabled={sending} onClick={() => { setMode(usingRI ? 'general' : 'ri'); setHistoryOpen(false); setError(''); }}>
          {usingRI ? '← All chats' : 'Open RI session chat →'}
        </button>
      )}
      {historyOpen && (
        <div className="chat-history" aria-label="Past chats">
          <div className="chat-history-label">Past chats</div>
          <form className="chat-history-search" onSubmit={event => { event.preventDefault(); void loadHistory(historySearch); }}>
            <input aria-label="Search saved chats" placeholder="Search chat titles..." maxLength={160} value={historySearch}
              onChange={event => setHistorySearch(event.target.value)} disabled={loadingConversations || loadingMessages} />
            <button type="submit" disabled={loadingConversations || loadingMessages} aria-label="Search chat history">Search</button>
          </form>
          {loadingConversations && <div className="chat-history-empty">Loading history...</div>}
          {!loadingConversations && filteredHistory.length === 0 && <div className="chat-history-empty">{historyQuery ? 'No matching chats.' : 'No past chats yet.'}</div>}
          {filteredHistory.map(conversation => (
            <button key={conversation.id} type="button" className={`chat-history-item${conversation.id === activeConversationId && !usingRI ? ' active' : ''}`}
              onClick={() => openConversation(conversation.id)}>
              {conversation.chat_role} · {conversation.title}
            </button>
          ))}
          {hasOlderChats && <button type="button" className="chat-history-item" disabled={loadingConversations || loadingMessages}
            onClick={() => void loadHistory(historyQuery, historyOffset)}>Load older chats</button>}
        </div>
      )}
      <div className="chat-content scrollable" ref={listRef}>
        {!usingRI && cardContext && (
          <section aria-label="Selected card context" className="ri-feedback" style={{ display: 'block', whiteSpace: 'pre-wrap', overflowWrap: 'anywhere', color: '#b7c7ed' }}>
            {cardContext.split('\n').filter(line => !line.startsWith('Sprint status counts: ') && !line.startsWith('Sprint item evidence: ') && !line.startsWith('Completed sprint item evidence: ') && !line.startsWith('In-progress sprint item evidence: ') && !line.startsWith('Not-started sprint item evidence: ') && !line.startsWith('Blocked sprint item evidence: ') && !line.startsWith('Carry-over sprint item evidence: ') && !line.startsWith('Carry-over detail evidence: ')).join('\n')}
            <div className="tiny">Imported card snapshot for this chat; no source changes are made.</div>
          </section>
        )}
        {loadingMessages && messages.length === 0 && <div className="tiny" style={{ marginTop: 16 }}>Loading conversation…</div>}
        {!loadingMessages && messages.length === 0 && !error && !cardContext && (
          <div className="ri-empty" style={{ marginTop: 16 }}>
            {usingRI ? 'No messages in this RI session yet.' : 'Ask EngOS about saved project requirements and connected evidence. Metrics without current project data are shown as N/A.'}
          </div>
        )}
        {error && <div className="ri-feedback ri-error" role="alert">{error}</div>}
        <div className="chat-messages">
          {messages.map((message, index) => (
            <div key={`${index}-${message.role}`} className={`message ${message.role === 'assistant' ? 'bot' : 'user'}`}>
              {message.sprint_evidence_warning && <div className="tiny" role="note">Earlier sprint answer: values may be incomplete or inaccurate. Open the current AI Suggestions card for updated evidence.</div>}
              {message.schedule_evidence_warning && <div className="tiny" role="note">Earlier schedule answer: completion percentages and dependencies may have been inferred. Open the current Gantt Chart or Delivery Timeline for updated evidence.</div>}
              {message.delivery_evidence_warning && <div className="tiny" role="note">Earlier delivery answer: cycle time may have been rounded to zero. Open the current Delivery Metrics card for updated evidence.</div>}
              <div className="message-text">{message.content}</div>
            </div>
          ))}
        </div>
      </div>
      <div className="composer">
        {!usingRI && chatOverride?.quickPrompts && (
          <div className="quick-stack">
            {chatOverride.quickPrompts.map(prompt => <button key={prompt} type="button" className="quick-item" disabled={busy} onClick={() => setInput(prompt)}>{prompt}</button>)}
          </div>
        )}
        <textarea id="chatInput" aria-label={usingRI ? 'Message Requirements Intelligence' : 'Message EngOS chat'}
          placeholder={usingRI ? 'Ask about this requirement...' : chatOverride?.placeholder ?? 'Ask EngOS anything...'}
          value={input} onChange={event => setInput(event.target.value)}
          onKeyDown={event => { if (event.key === 'Enter' && !event.shiftKey) { event.preventDefault(); void sendMessage(); } }}
          rows={1} style={{ resize: 'none', flex: 1 }} disabled={busy} />
        <div className="composer-foot">
          <div className="composer-right">
            <RoleDropdown disabled={busy} onSelect={selectChatRole} />
            <button className="composer-send" onClick={() => void sendMessage()} disabled={!input.trim() || busy} aria-label="Send message">
              {busy ? <LoaderCircle size={14} className="ri-spin" /> : <Send size={14} />}
            </button>
          </div>
        </div>
      </div>
    </aside>
  );
};
