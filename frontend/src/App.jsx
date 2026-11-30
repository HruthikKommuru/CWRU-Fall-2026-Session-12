import { useEffect, useRef, useState } from 'react';
import { post } from './api.js';

function RefundCard({ refund, busy, onDecision }) {
  const approveButton = useRef(null);
  useEffect(() => { if (!busy) approveButton.current?.focus(); }, [busy, refund.approval_id]);
  // The server supplies exact values; the browser sends only a decision and card ID.
  return (
    <section className="refund" aria-labelledby="refund-title">
      <h2 id="refund-title">Review this refund</h2>
      <dl>
        <div><dt>Order</dt><dd>{refund.order_id}</dd></div>
        <div><dt>Amount</dt><dd>${Number(refund.amount).toFixed(2)}</dd></div>
      </dl>
      <p>This records a fictional refund. Approve only after checking the order and handbook.</p>
      <div className="actions">
        <button ref={approveButton} disabled={busy} onClick={() => onDecision('approve')}>Approve refund</button>
        <button className="secondary" disabled={busy} onClick={() => onDecision('reject')}>Reject refund</button>
      </div>
    </section>
  );
}

function ChatMessage({ message }) {
  return (
    <article className={`message ${message.role}`}>
      <h2>{message.role === 'user' ? 'You' : 'TrailMix support'}</h2>
      {/* React escapes text; citations such as [Policies > Returns] stay as written. */}
      <p>{message.text}</p>
      {message.traceUrl && <a href={message.traceUrl} target="_blank" rel="noopener noreferrer">View trace in LangSmith</a>}
    </article>
  );
}

export default function App() {
  // 1. Ordinary state values hold the messages, form, and current conversation.
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState('');
  const [threadId, setThreadId] = useState(null);
  const [refund, setRefund] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const end = useRef(null);
  const textBox = useRef(null);
  const inFlight = useRef(false);

  useEffect(() => { end.current?.scrollIntoView({ block: 'nearest' }); }, [messages, refund, busy]);
  // Restore keyboard focus after React has re-enabled the message box.
  useEffect(() => { if (!busy && !refund) textBox.current?.focus(); }, [busy, refund]);

  async function request(path, body) {
    // 2. One request at a time also blocks fast double-clicks before React redraws.
    if (inFlight.current) return;
    inFlight.current = true;
    setBusy(true);
    setError('');
    try {
      const result = await post(path, body);
      setThreadId(result.thread_id);
      setRefund(result.pending_refund);
      setMessages(previous => [...previous, {
        id: crypto.randomUUID(), role: 'assistant', text: result.reply, traceUrl: result.trace_url,
      }]);
    } catch (problem) {
      setError(problem.message);
    } finally {
      inFlight.current = false;
      setBusy(false);
      textBox.current?.focus();
    }
  }

  async function send(event) {
    // 3. Add the message, then continue the same backend thread.
    event.preventDefault();
    const message = input.trim();
    if (!message || inFlight.current || refund) return;
    setMessages(previous => [...previous, { id: crypto.randomUUID(), role: 'user', text: message }]);
    setInput('');
    await request('/chat', { thread_id: threadId, message });
  }

  async function decide(decision) {
    // 4. A stale card cannot decide a different pending refund.
    await request('/approve', { thread_id: threadId, decision, approval_id: refund.approval_id });
  }

  function newConversation() {
    // 5. Forget the thread ID. The next message starts fresh server memory.
    if (inFlight.current) return;
    setMessages([]); setThreadId(null); setRefund(null); setError(''); setInput('');
    textBox.current?.focus();
  }

  return (
    <div className="app">
      <header>
        <div><h1>TrailMix support</h1><p>Session 12 · Chat, review, and follow the trace</p></div>
        <button className="secondary" disabled={busy} onClick={newConversation}>New conversation</button>
      </header>
      <main>
        <section className="conversation" aria-label="Conversation">
          {messages.length === 0 && <div className="welcome">
            <h2>How can we help?</h2>
            <p>Ask about the handbook or include an order ID for help with an order.</p>
            <p>Try: Can I return a tent I used once?</p>
          </div>}
          <div role="log" aria-label="Chat messages" aria-live="polite" aria-relevant="additions">
            {messages.map(message => <ChatMessage key={message.id} message={message} />)}
          </div>
          {refund && <RefundCard refund={refund} busy={busy} onDecision={decide} />}
          {busy && <p role="status" className="status">Working on your request…</p>}
          {error && <p role="alert" className="error">{error}</p>}
          <div ref={end} />
        </section>
        <form onSubmit={send}>
          <label htmlFor="message">Your message</label>
          <div className="composer">
            <textarea ref={textBox} id="message" value={input} onChange={event => setInput(event.target.value)} rows="2"
              maxLength="10000" disabled={busy || Boolean(refund)} placeholder="Ask a question or describe an order issue" />
            <button type="submit" disabled={busy || Boolean(refund) || !input.trim()}>Send</button>
          </div>
          <p className="hint">{refund ? 'Review the refund above before sending another message.' : 'Fictional orders and refunds. Replies are drafts.'}</p>
        </form>
      </main>
      <footer>{threadId ? <>Conversation <code>{threadId}</code></> : 'A new conversation starts with your first message.'}</footer>
    </div>
  );
}
