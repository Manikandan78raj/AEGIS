import React, { useState, useRef, useEffect } from "react";
import { Send, Bot, User, Sparkles, Terminal, HelpCircle } from "lucide-react";

interface Message {
  role: "user" | "copilot";
  content: string;
  timestamp: number;
}

interface CopilotChatProps {
  incidentId: string;
  targetService?: string;
}

const QUICK_PROMPTS = [
  "Who is the root cause?",
  "What is the estimated TTF?",
  "What diagnostic commands should I run?",
  "Explain the recommended remediation",
];

export const CopilotChat: React.FC<CopilotChatProps> = ({ incidentId, targetService }) => {
  const [messages, setMessages] = useState<Message[]>([
    {
      role: "copilot",
      content: `Hello! I am your SRE Copilot grounded in active incident telemetry and curated runbooks. Currently monitoring incident ${incidentId} (${targetService || "Boutique Cluster"}). Ask me anything about diagnosis, root-cause confidence, or safe remediation.`,
      timestamp: Date.now(),
    },
  ]);
  const [input, setInput] = useState("");
  const [isLoading, setIsLoading] = useState(false);
  const messagesEndRef = useRef<HTMLDivElement>(null);

  const scrollToBottom = () => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  };

  useEffect(() => {
    scrollToBottom();
  }, [messages]);

  const handleSend = async (questionText?: string) => {
    const q = (questionText || input).trim();
    if (!q || isLoading) return;

    const userMsg: Message = { role: "user", content: q, timestamp: Date.now() };
    setMessages((prev) => [...prev, userMsg]);
    setInput("");
    setIsLoading(true);

    try {
      const res = await fetch("/api/copilot/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: jsonStringify({
          question: q,
          incident_id: incidentId,
        }),
      });

      if (!res.ok) {
        throw new Error(`Chat API error: ${res.statusText}`);
      }

      const data = await res.json();
      const copilotMsg: Message = {
        role: "copilot",
        content: data.answer || "No response received from SRE Copilot engine.",
        timestamp: Date.now(),
      };
      setMessages((prev) => [...prev, copilotMsg]);
    } catch (err: any) {
      setMessages((prev) => [
        ...prev,
        {
          role: "copilot",
          content: `⚠️ Failed to fetch response: ${err.message || "Unknown error"}`,
          timestamp: Date.now(),
        },
      ]);
    } finally {
      setIsLoading(false);
    }
  };

  function jsonStringify(obj: any): string {
    return JSON.stringify(obj);
  }

  return (
    <div className="bg-slate-900/80 border border-slate-800 rounded-xl p-5 flex flex-col h-[520px] shadow-lg backdrop-blur">
      <div className="flex items-center justify-between pb-3 border-b border-slate-800">
        <div className="flex items-center gap-2">
          <div className="p-1.5 rounded-lg bg-indigo-500/20 text-indigo-400">
            <Bot size={20} />
          </div>
          <div>
            <h3 className="text-base font-semibold text-slate-100 flex items-center gap-2">
              SRE Copilot
              <span className="text-xs font-normal px-2 py-0.5 rounded-full bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
                Grounded RAG
              </span>
            </h3>
            <p className="text-xs text-slate-400">Runbook-guided incident resolution</p>
          </div>
        </div>
        <Sparkles size={18} className="text-indigo-400/60" />
      </div>

      {/* Suggested Chips */}
      <div className="py-2.5 flex items-center gap-1.5 overflow-x-auto scrollbar-none border-b border-slate-800/60">
        {QUICK_PROMPTS.map((prompt) => (
          <button
            key={prompt}
            onClick={() => handleSend(prompt)}
            disabled={isLoading}
            className="text-xs px-2.5 py-1 rounded-full bg-slate-800 hover:bg-slate-700/80 text-slate-300 hover:text-white border border-slate-700/60 transition whitespace-nowrap disabled:opacity-50"
          >
            {prompt}
          </button>
        ))}
      </div>

      {/* Messages Thread */}
      <div className="flex-1 overflow-y-auto py-3 space-y-3.5 pr-1">
        {messages.map((m, idx) => (
          <div
            key={idx}
            className={`flex items-start gap-2.5 ${m.role === "user" ? "flex-row-reverse" : "flex-row"}`}
          >
            <div
              className={`w-7 h-7 rounded-lg flex items-center justify-center shrink-0 ${
                m.role === "user" ? "bg-cyan-600 text-white" : "bg-indigo-600/80 text-white"
              }`}
            >
              {m.role === "user" ? <User size={15} /> : <Bot size={15} />}
            </div>
            <div
              className={`max-w-[85%] rounded-xl px-3.5 py-2.5 text-xs leading-relaxed whitespace-pre-line shadow ${
                m.role === "user"
                  ? "bg-cyan-600/90 text-white rounded-tr-none"
                  : "bg-slate-800/90 border border-slate-700/60 text-slate-200 rounded-tl-none font-mono"
              }`}
            >
              {m.content}
            </div>
          </div>
        ))}
        {isLoading && (
          <div className="flex items-center gap-2 text-xs text-slate-400 font-mono">
            <Bot size={15} className="animate-spin text-indigo-400" />
            <span>Consulting runbooks & incident context...</span>
          </div>
        )}
        <div ref={messagesEndRef} />
      </div>

      {/* Chat Input */}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          handleSend();
        }}
        className="pt-3 border-t border-slate-800 flex items-center gap-2"
      >
        <input
          type="text"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Ask Copilot about symptoms, runbook steps, or commands..."
          className="flex-1 bg-slate-950/80 border border-slate-800 rounded-lg px-3.5 py-2 text-xs text-slate-200 placeholder-slate-500 focus:outline-none focus:border-indigo-500 transition"
          disabled={isLoading}
        />
        <button
          type="submit"
          disabled={!input.trim() || isLoading}
          className="p-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-40 text-white transition flex items-center justify-center"
        >
          <Send size={16} />
        </button>
      </form>
    </div>
  );
};
