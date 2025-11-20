// frontend/src/components/Chat.jsx
import { useEffect, useMemo, useRef, useState } from "react";

const API_URL = "http://127.0.0.1:8001/chat";

export default function Chat() {
  const scrollRef = useRef(null);
  const [messages, setMessages] = useState(() => {
    const saved = localStorage.getItem("cloudnest_chat_messages");
    return saved
      ? JSON.parse(saved)
      : [
          { role: "assistant", content: "Hi, I’m the CloudNest assistant. Ask me about mattresses or your order." },
        ];
  });
  const [input, setInput] = useState("");
  const [state, setState] = useState(() => {
    const saved = localStorage.getItem("cloudnest_chat_state");
    return saved ? JSON.parse(saved) : {};
  });
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(false);
  const [emailInput, setEmailInput] = useState("");
  const [orderInput, setOrderInput] = useState("");

  useEffect(() => {
    localStorage.setItem("cloudnest_chat_messages", JSON.stringify(messages));
  }, [messages]);

  useEffect(() => {
    localStorage.setItem("cloudnest_chat_state", JSON.stringify(state));
  }, [state]);

  useEffect(() => {
    // keep auth form in sync with returned state
    if (state?.customer_email && !emailInput) setEmailInput(state.customer_email);
    if (state?.order_number && !orderInput) setOrderInput(state.order_number);
  }, [state]);

  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [messages, loading]);

  const suggestions = useMemo(
    () => [
      "Recommend a mattress for a hot sleeper",
      "What’s your return policy?",
      "Track my order CN-1001",
      "Change shipping address",
    ],
    []
  );

  async function sendMessage() {
    if (!input.trim()) return;

    const newMessages = [...messages, { role: "user", content: input }];
    setMessages(newMessages);
    setInput("");
    setLoading(true);

    const body = {
      messages: newMessages,
      email: state.customer_email || null,
      order_number: state.order_number || null,
    };

    console.log("[Chat] → POST /chat", body);
    try {
      const res = await fetch(API_URL, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      const text = await res.text();
      let data = null;
      try { data = JSON.parse(text); } catch (e) { /* non-JSON error */ }

      if (!res.ok) {
        console.error("[Chat] ← /chat error", res.status, text);
        setError(`Backend error ${res.status}: ${data?.detail || text}`);
        setMessages([...newMessages, { role: "assistant", content: "Sorry—something went wrong. Please try again." }]);
        setLoading(false);
        return;
      }

      console.log("[Chat] ← /chat", data);
      setError(null);
      setMessages([...newMessages, { role: "assistant", content: data.reply }]);
      setState(data.state);
      setLoading(false);
    } catch (err) {
      console.error("[Chat] network failure", err);
      setError("Network error. Is the backend running on 8000?");
      setMessages([...newMessages, { role: "assistant", content: "Can’t reach the server right now." }]);
      setLoading(false);
    }
  }

  async function submitAuthDetails() {
    const email = emailInput.trim();
    const order = orderInput.trim();
    if (!email || !order) return;
    const newState = { ...state, customer_email: email, order_number: order };
    setState(newState);
    setLoading(true);

    const newMessages = [...messages, { role: "user", content: `Email: ${email}, Order: ${order}` }];
    setMessages(newMessages);

    const body = {
      messages: newMessages,
      email,
      order_number: order,
    };

    console.log("[Chat] → POST /chat (auth)", body);
    try {
      const res = await fetch(API_URL, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      const text = await res.text();
      let data = null;
      try { data = JSON.parse(text); } catch {}
      if (!res.ok) {
        console.error("[Chat] ← /chat error", res.status, text);
        setError(`Backend error ${res.status}: ${data?.detail || text}`);
        setMessages([...newMessages, { role: "assistant", content: "Sorry—something went wrong. Please try again." }]);
        setLoading(false);
        return;
      }
      console.log("[Chat] ← /chat", data);
      setError(null);
      setMessages([...newMessages, { role: "assistant", content: data.reply }]);
      setState(data.state);
      setLoading(false);
    } catch (err) {
      console.error("[Chat] network failure", err);
      setError("Network error. Is the backend running?");
      setMessages([...newMessages, { role: "assistant", content: "Can’t reach the server right now." }]);
      setLoading(false);
    }
  }

  function handleSuggestion(text) {
    setInput(text);
  }

  function resetChat() {
    localStorage.removeItem("cloudnest_chat_messages");
    localStorage.removeItem("cloudnest_chat_state");
    setMessages([
      { role: "assistant", content: "Hi, I’m the CloudNest assistant. Ask me about mattresses or your order." },
    ]);
    setState({});
    setEmailInput("");
    setOrderInput("");
    setError(null);
  }

  return (
    <div className="chat-wrapper">
      <div className="chat-card">
        <div className="chat-header">
          <div className="chat-header-left">
            <div className="chat-avatar">☁️</div>
            <div>
              <div className="chat-title">CloudNest Assistant</div>
              <div className="chat-subtitle"><span className="status-dot"/> Online • D2C Mattress Support</div>
            </div>
          </div>
          <div className="chat-header-right">
            <button className="reset-btn" onClick={resetChat} title="Start a new chat">
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
                <path d="M17.65 6.35C16.2 4.9 14.21 4 12 4C7.58 4 4 7.58 4 12C4 16.42 7.58 20 12 20C15.73 20 18.84 17.45 19.73 14H17.65C16.83 16.33 14.61 18 12 18C8.69 18 6 15.31 6 12C6 8.69 8.69 6 12 6C13.66 6 15.14 6.69 16.22 7.78L13 11H20V4L17.65 6.35Z" fill="currentColor"/>
              </svg>
            </button>
            <span className="chip subtle">{new Date().toLocaleDateString()}</span>
          </div>
        </div>

        {/* Suggestions */}
        <div className="chat-suggestions">
          {suggestions.map((s) => (
            <button key={s} className="chip" onClick={() => handleSuggestion(s)}>{s}</button>
          ))}
        </div>

        {/* Messages */}
        <div className="chat-messages" ref={scrollRef}>
          {messages.map((m, idx) => (
            <div key={idx} className={`msg-row ${m.role}`}>
              {m.role === "assistant" && <div className="msg-avatar">🤖</div>}
              <div className={`msg-bubble ${m.role === "user" ? "user" : "assistant"}`}>
                {m.content}
              </div>
              {m.role === "user" && <div className="msg-avatar">🧑</div>}
            </div>
          ))}
          {loading && (
            <div className="msg-row assistant">
              <div className="msg-avatar">🤖</div>
              <div className="msg-bubble assistant">
                <span className="typing">
                  <span/>
                  <span/>
                  <span/>
                </span>
              </div>
            </div>
          )}

          {/* Inline auth form when the backend asks for it */}
          {(state?.missing_field === "auth" || (state?.intent === "order_status" && state?.customer_authed === false)) && (
            <div className="auth-card">
              <div className="auth-title">Verify your order</div>
              <div className="auth-fields">
                <input
                  type="email"
                  placeholder="Email used for purchase"
                  value={emailInput}
                  onChange={(e) => setEmailInput(e.target.value)}
                />
                <input
                  placeholder="Order number (e.g., CN-1001)"
                  value={orderInput}
                  onChange={(e) => setOrderInput(e.target.value)}
                />
                <button className="send-btn" onClick={submitAuthDetails} disabled={loading || !emailInput || !orderInput}>
                  Submit
                </button>
              </div>
              <div className="auth-hint">We’ll use these only to fetch your order status.</div>
            </div>
          )}
        </div>

        {/* Error bar */}
        {error && (
          <div className="error-bar">{error}</div>
        )}

        {/* Input */}
        <div className="chat-input">
          <input
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && !loading && sendMessage()}
            placeholder="Type a message..."
          />
          <button className="send-btn" onClick={sendMessage} disabled={loading || !input.trim()}>
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
              <path d="M4 12L20 4L16 12L20 20L4 12Z" fill="currentColor"/>
            </svg>
          </button>
        </div>

        {/* Footer tiny debug */}
        <div className="chat-footer">
          <span className="chip subtle">API: {API_URL}</span>
        </div>
      </div>
    </div>
  );
}