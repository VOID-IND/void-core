"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Lock,
  MessageSquare,
  PanelLeft,
  PanelLeftClose,
  Plus,
  Send,
  Trash2,
  X,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { WaveformLoader } from "@/components/ui/waveform-loader";
import { MarkdownViewer } from "@/components/ui/markdown-editor";
import { KnowledgeCitations, type KnowledgeCitation } from "@/components/extensions/knowledge-citations";
import { useWorkspace } from "@/components/providers/workspace-provider";
import { ApiClient } from "@/lib/api";

interface GeminiModelInfo {
  id: string;
  label: string;
  description: string;
}

interface ContextProjectOption {
  id: string;
  name: string;
  status: string;
  linked_competition_ids: string[];
}

interface ContextCompetitionOption {
  id: string;
  name: string;
  status: string;
  linked_project_ids: string[];
}

interface ContextTaskOption {
  id: string;
  title: string;
  status: string;
  priority: string;
  project_id?: string | null;
  competition_id?: string | null;
}

interface ContextOptions {
  projects: ContextProjectOption[];
  competitions: ContextCompetitionOption[];
  tasks: ContextTaskOption[];
}

type GraphEndpoint = { id: string; title: string; type: string };
type GraphCitation = { label: string; relation: string; source: GraphEndpoint; target: GraphEndpoint };

interface ChatMessage {
  graphSources?: GraphCitation[];
  id: string;
  role: "user" | "assistant";
  content: string;
  model?: string;
  contextSummary?: string | null;
  usedAppKnowledge?: boolean;
  sourcedFor?: string;
  citations?: KnowledgeCitation[];
  createdAt: string;
}

interface StoredChatSession {
  id: string;
  title: string;
  model: string;
  mode: "rag" | "free";
  projectId: string;
  competitionId: string;
  taskId: string;
  messages: ChatMessage[];
  updatedAt: string;
}

const DEFAULT_MODELS: GeminiModelInfo[] = [
  { id: "gemini-3-flash-preview", label: "Gemini 3 Flash Preview", description: "Fast & active quota" },
  { id: "gemini-3.5-flash", label: "Gemini 3.5 Flash", description: "Fast reasoning & RAG" },
  { id: "gemini-4-hydrogen", label: "Gemini 4 Hydrogen", description: "Text-out (5 RPM)" },
  { id: "gemini-3.8-flash", label: "Gemini 3.8 Flash", description: "Text-out (5 RPM)" },
];

const SOFT_STORAGE_LIMIT_BYTES = 4 * 1024 * 1024; // 4MB soft warning

function historyWithoutSourcedAnswers(chats: StoredChatSession[]) {
  return chats.map((chat) => ({ ...chat, messages: chat.messages.filter((message) => !message.usedAppKnowledge) }));
}

function createEmptySession(model = "gemini-3-flash-preview"): StoredChatSession {
  return {
    id: `chat_${Date.now()}_${Math.random().toString(36).slice(2, 7)}`,
    title: "New Chat",
    model,
    mode: "rag",
    projectId: "",
    competitionId: "",
    taskId: "",
    messages: [],
    updatedAt: new Date().toISOString(),
  };
}

function estimateLocalStorageBytes(): number {
  if (typeof window === "undefined") return 0;
  let total = 0;
  for (let i = 0; i < window.localStorage.length; i++) {
    const k = window.localStorage.key(i) || "";
    const v = window.localStorage.getItem(k) || "";
    total += (k.length + v.length) * 2;
  }
  return total;
}

export default function VoidAiPage() {
  const { user, activeWorkspace, loading: wsLoading } = useWorkspace();
  const storageKey =
    user && activeWorkspace ? `void_ai_chats_${user.id}_${activeWorkspace.id}` : null;

  const [models, setModels] = useState<GeminiModelInfo[]>(DEFAULT_MODELS);
  const [contextOptions, setContextOptions] = useState<ContextOptions>({
    projects: [],
    competitions: [],
    tasks: [],
  });

  const [chats, setChats] = useState<StoredChatSession[]>([]);
  const [activeChatId, setActiveChatId] = useState<string>("");
  const [historyOpen, setHistoryOpen] = useState<boolean>(true);
  const [useGraph, setUseGraph] = useState(false);
  useEffect(() => setUseGraph(false), [activeWorkspace?.id, activeChatId]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [storageWarningOpen, setStorageWarningOpen] = useState(false);
  const [storageBytes, setStorageBytes] = useState(0);

  // Server-enforced Void Agent password gate state
  const [gateLoading, setGateLoading] = useState(true);
  const [gateUnlocked, setGateUnlocked] = useState(false);
  const [agentToken, setAgentToken] = useState<string>("");
  const [gatePassword, setGatePassword] = useState("");
  const [unlocking, setUnlocking] = useState(false);
  const [failedAttempts, setFailedAttempts] = useState(0);
  const [maxAttempts, setMaxAttempts] = useState(5);
  const [cooldownSeconds, setCooldownSeconds] = useState(0);
  const [gateModal, setGateModal] = useState<{
    open: boolean;
    success: boolean;
    title: string;
    message: string;
  }>({ open: false, success: false, title: "", message: "" });

  const messagesEndRef = useRef<HTMLDivElement | null>(null);
  const composerRef = useRef<HTMLTextAreaElement | null>(null);

  const getStoredAgentToken = () => {
    if (typeof window === "undefined") return "";
    return sessionStorage.getItem("void_agent_token") || "";
  };

  // Collapse chat sidebar automatically on mobile screens on first mount
  useEffect(() => {
    if (typeof window !== "undefined" && window.innerWidth < 768) {
      setHistoryOpen(false);
    }
  }, []);

  // Live 1-second cooldown countdown when locked out
  useEffect(() => {
    if (cooldownSeconds <= 0) return;
    const timer = setInterval(() => {
      setCooldownSeconds((s) => (s <= 1 ? 0 : s - 1));
    }, 1000);
    return () => clearInterval(timer);
  }, [cooldownSeconds]);

  const checkGateStatus = useCallback(async (overrideToken?: string) => {
    const tok = overrideToken ?? getStoredAgentToken();
    setGateLoading(true);
    try {
      const res = await ApiClient.request<{
        unlocked: boolean;
        failed_attempts: number;
        max_attempts: number;
        retry_after_seconds: number;
      }>("/ai/gate/status", {
        headers: tok ? { "X-Void-Agent-Token": tok } : {},
      });
      if (res.success && res.data) {
        setGateUnlocked(res.data.unlocked);
        setFailedAttempts(res.data.failed_attempts);
        setMaxAttempts(res.data.max_attempts);
        setCooldownSeconds(res.data.retry_after_seconds || 0);
        if (res.data.unlocked && tok) {
          setAgentToken(tok);
        } else if (!res.data.unlocked && typeof window !== "undefined") {
          sessionStorage.removeItem("void_agent_token");
          setAgentToken("");
        }
      }
    } finally {
      setGateLoading(false);
    }
  }, []);

  useEffect(() => {
    if (user) checkGateStatus();
  }, [user, checkGateStatus]);

  // Load live Gemini models & CapBAC context options ONLY when unlocked
  useEffect(() => {
    if (!activeWorkspace || !gateUnlocked || !agentToken) return;
    const headers = { "X-Void-Agent-Token": agentToken };
    Promise.all([
      ApiClient.request<GeminiModelInfo[]>("/ai/models", { headers }),
      ApiClient.request<ContextOptions>(`/ai/context-options?workspace_id=${activeWorkspace.id}`, {
        headers,
      }),
    ]).then(([mRes, cRes]) => {
      if (mRes.success && mRes.data && mRes.data.length > 0) {
        const liveModels = mRes.data;
        setModels(liveModels);
        const validSet = new Set(liveModels.map((m) => m.id));
        setChats((prev) =>
          prev.map((c) =>
            validSet.has(c.model) ? c : { ...c, model: liveModels[0].id }
          )
        );
      }
      if (cRes.success && cRes.data) setContextOptions(cRes.data);
    });
  }, [activeWorkspace, gateUnlocked, agentToken]);

  const handleUnlock = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!gatePassword.trim() || unlocking || cooldownSeconds > 0) return;
    setUnlocking(true);
    try {
      const res = await ApiClient.request<{ unlocked: boolean; agent_token: string }>(
        "/ai/gate/unlock",
        {
          method: "POST",
          body: JSON.stringify({ password: gatePassword }),
        }
      );
      if (res.success && res.data?.unlocked && res.data.agent_token) {
        if (typeof window !== "undefined") {
          sessionStorage.setItem("void_agent_token", res.data.agent_token);
        }
        setAgentToken(res.data.agent_token);
        setGateUnlocked(true);
        setGatePassword("");
        setFailedAttempts(0);
        setCooldownSeconds(0);
        setGateModal({
          open: true,
          success: true,
          title: "Void Agent Unlocked",
          message: "Password verified. You now have access to Void.",
        });
      } else {
        setGatePassword("");
        await checkGateStatus("");
        setGateModal({
          open: true,
          success: false,
          title:
            res.error?.code === "HTTP_429"
              ? "1-Hour Cooldown Active"
              : "Incorrect Password",
          message:
            res.error?.message ||
            "Invalid password. Contact the creator for the Void Agent password.",
        });
      }
    } finally {
      setUnlocking(false);
    }
  };

  // Load chats from localStorage
  useEffect(() => {
    if (!storageKey || typeof window === "undefined") return;
    try {
      const raw = window.localStorage.getItem(storageKey);
      if (raw) {
        const parsed = JSON.parse(raw) as StoredChatSession[];
        if (Array.isArray(parsed) && parsed.length > 0) {
          setChats(parsed);
          setActiveChatId(parsed[0].id);
          setStorageBytes(estimateLocalStorageBytes());
          return;
        }
      }
    } catch {
      // ignore corrupted storage
    }
    const fresh = createEmptySession();
    setChats([fresh]);
    setActiveChatId(fresh.id);
    setStorageBytes(estimateLocalStorageBytes());
  }, [storageKey]);

  const persistChats = useCallback(
    (nextChats: StoredChatSession[]) => {
      setChats(nextChats);
      if (!storageKey || typeof window === "undefined") return;
      try {
        window.localStorage.setItem(storageKey, JSON.stringify(historyWithoutSourcedAnswers(nextChats)));
        const used = estimateLocalStorageBytes();
        setStorageBytes(used);
        if (used >= SOFT_STORAGE_LIMIT_BYTES) {
          setStorageWarningOpen(true);
        }
      } catch (err) {
        if (
          err instanceof DOMException &&
          (err.name === "QuotaExceededError" || err.code === 22)
        ) {
          setStorageWarningOpen(true);
        }
      }
    },
    [storageKey]
  );

  const activeChat = useMemo(
    () => chats.find((c) => c.id === activeChatId) || chats[0] || null,
    [chats, activeChatId]
  );

  const updateActiveChat = useCallback(
    (updater: (chat: StoredChatSession) => StoredChatSession) => {
      if (!activeChat) return;
      const next = chats.map((c) => (c.id === activeChat.id ? updater(c) : c));
      persistChats(next);
    },
    [activeChat, chats, persistChats]
  );

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [activeChat?.messages.length, sending]);

  useEffect(() => {
    const el = composerRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(160, Math.max(42, el.scrollHeight))}px`;
  }, [input]);

  // Bidirectional Hierarchical Context Filtering
  const filteredOptions = useMemo(() => {
    const selectedTask = activeChat?.taskId
      ? contextOptions.tasks.find((t) => t.id === activeChat.taskId)
      : undefined;
    const selectedProject = activeChat?.projectId
      ? contextOptions.projects.find((p) => p.id === activeChat.projectId)
      : undefined;
    const selectedComp = activeChat?.competitionId
      ? contextOptions.competitions.find((c) => c.id === activeChat.competitionId)
      : undefined;

    let projects = contextOptions.projects;
    if (selectedTask) {
      projects = selectedTask.project_id
        ? projects.filter((p) => p.id === selectedTask.project_id)
        : [];
    } else if (selectedComp) {
      projects = projects.filter((p) => selectedComp.linked_project_ids.includes(p.id));
    }

    let competitions = contextOptions.competitions;
    if (selectedTask) {
      const allowedCompIds = new Set<string>();
      if (selectedTask.competition_id) allowedCompIds.add(selectedTask.competition_id);
      if (selectedTask.project_id) {
        const taskProj = contextOptions.projects.find((p) => p.id === selectedTask.project_id);
        taskProj?.linked_competition_ids.forEach((cid) => allowedCompIds.add(cid));
      }
      competitions = competitions.filter((c) => allowedCompIds.has(c.id));
    } else if (selectedProject) {
      competitions = competitions.filter((c) =>
        selectedProject.linked_competition_ids.includes(c.id)
      );
    }

    let tasks = contextOptions.tasks;
    if (selectedProject && selectedComp) {
      tasks = tasks.filter(
        (t) => t.project_id === selectedProject.id || t.competition_id === selectedComp.id
      );
    } else if (selectedProject) {
      tasks = tasks.filter((t) => t.project_id === selectedProject.id);
    } else if (selectedComp) {
      tasks = tasks.filter(
        (t) =>
          t.competition_id === selectedComp.id ||
          (t.project_id ? selectedComp.linked_project_ids.includes(t.project_id) : false)
      );
    }

    return { projects, competitions, tasks };
  }, [contextOptions, activeChat?.taskId, activeChat?.projectId, activeChat?.competitionId]);

  const handleSelectProject = (newProjId: string) => {
    updateActiveChat((c) => {
      const proj = contextOptions.projects.find((p) => p.id === newProjId);
      const validComp =
        !newProjId ||
        (c.competitionId && proj?.linked_competition_ids.includes(c.competitionId));
      const validTask =
        !newProjId ||
        contextOptions.tasks.some((t) => t.id === c.taskId && t.project_id === newProjId);
      return {
        ...c,
        projectId: newProjId,
        competitionId: validComp ? c.competitionId : "",
        taskId: validTask ? c.taskId : "",
      };
    });
  };

  const handleSelectCompetition = (newCompId: string) => {
    updateActiveChat((c) => {
      const comp = contextOptions.competitions.find((x) => x.id === newCompId);
      const validProj =
        !newCompId || (c.projectId && comp?.linked_project_ids.includes(c.projectId));
      const validTask =
        !newCompId ||
        contextOptions.tasks.some(
          (t) =>
            t.id === c.taskId &&
            (t.competition_id === newCompId ||
              (t.project_id && comp?.linked_project_ids.includes(t.project_id)))
        );
      return {
        ...c,
        competitionId: newCompId,
        projectId: validProj ? c.projectId : "",
        taskId: validTask ? c.taskId : "",
      };
    });
  };

  const handleSelectTask = (newTaskId: string) => {
    updateActiveChat((c) => {
      if (!newTaskId) return { ...c, taskId: "" };
      const t = contextOptions.tasks.find((x) => x.id === newTaskId);
      const nextProjId = t?.project_id || "";
      let nextCompId = t?.competition_id || "";
      if (!nextCompId && nextProjId) {
        const proj = contextOptions.projects.find((p) => p.id === nextProjId);
        if (proj && proj.linked_competition_ids.includes(c.competitionId)) {
          nextCompId = c.competitionId;
        }
      }
      return {
        ...c,
        taskId: newTaskId,
        projectId: nextProjId,
        competitionId: nextCompId,
      };
    });
  };

  const handleNewChat = () => {
    const defaultModel =
      activeChat?.model || models[0]?.id || "gemini-2.5-flash";
    const fresh = createEmptySession(defaultModel);
    const next = [fresh, ...chats];
    persistChats(next);
    setActiveChatId(fresh.id);
    if (typeof window !== "undefined" && window.innerWidth < 768) {
      setHistoryOpen(false);
    }
    setTimeout(() => composerRef.current?.focus(), 40);
  };

  const handleSelectChat = (id: string) => {
    setActiveChatId(id);
    if (typeof window !== "undefined" && window.innerWidth < 768) {
      setHistoryOpen(false);
    }
    setTimeout(() => composerRef.current?.focus(), 40);
  };

  const handleDeleteChat = (id: string) => {
    const remaining = chats.filter((c) => c.id !== id);
    if (remaining.length === 0) {
      const fresh = createEmptySession(models[0]?.id || "gemini-2.5-flash");
      persistChats([fresh]);
      setActiveChatId(fresh.id);
    } else {
      persistChats(remaining);
      if (activeChatId === id) {
        setActiveChatId(remaining[0].id);
      }
    }
  };

  const handleSend = async (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    if (!activeWorkspace || !activeChat || !input.trim() || sending) return;

    const userMsg: ChatMessage = {
      id: `m_${Date.now()}`,
      role: "user",
      content: input.trim(),
      createdAt: new Date().toISOString(),
    };
    const nextMessages = [...activeChat.messages, userMsg];
    const nextTitle =
      activeChat.messages.length === 0
        ? userMsg.content.slice(0, 42) + (userMsg.content.length > 42 ? "..." : "")
        : activeChat.title;

    const updatedChat: StoredChatSession = {
      ...activeChat,
      title: nextTitle,
      messages: nextMessages,
      updatedAt: new Date().toISOString(),
    };
    persistChats(chats.map((c) => (c.id === activeChat.id ? updatedChat : c)));
    setInput("");
    setSending(true);

    try {
      const res = await ApiClient.request<{
        reply: string;
        model: string;
        used_rag: boolean;
        context_summary?: string | null;
        used_lattice: boolean;
        lattice_citations: GraphCitation[];
        used_app_knowledge: boolean;
        citations: KnowledgeCitation[];
      }>(`/ai/chat?workspace_id=${activeWorkspace.id}`, {
        method: "POST",
        headers: agentToken ? { "X-Void-Agent-Token": agentToken } : {},
        body: JSON.stringify({
          model: updatedChat.model,
          mode: updatedChat.mode,
          messages: nextMessages.filter((m) => !m.usedAppKnowledge).map((m) => ({ role: m.role, content: m.content })),
          context:
            updatedChat.mode === "rag"
              ? {
                  lattice_id: useGraph ? updatedChat.taskId || updatedChat.competitionId || updatedChat.projectId || null : null,
                  project_id: updatedChat.projectId || null,
                  competition_id: updatedChat.competitionId || null,
                  task_id: updatedChat.taskId || null,
                }
              : null,
        }),
      });

      if (!res.success && res.error?.code === "HTTP_403") {
        if (typeof window !== "undefined") sessionStorage.removeItem("void_agent_token");
        setAgentToken("");
        setGateUnlocked(false);
        return;
      }

      const assistantMsg: ChatMessage = {
        id: `m_${Date.now()}_ai`,
        role: "assistant",
        content:
          res.success && res.data
            ? res.data.reply
            : res.error?.message || "Failed to generate a response.",
        model: res.data?.model || updatedChat.model,
        contextSummary: res.data?.context_summary || null,
        usedAppKnowledge: res.data?.used_app_knowledge || res.data?.used_lattice,
        graphSources: res.data?.lattice_citations,
        sourcedFor: res.data?.used_app_knowledge || res.data?.used_lattice ? storageKey ?? undefined : undefined,
        citations: res.data?.citations,
        createdAt: new Date().toISOString(),
      };

      const withReply: StoredChatSession = {
        ...updatedChat,
        messages: [...nextMessages, assistantMsg],
        updatedAt: new Date().toISOString(),
      };
      setChats((prev) => {
        const next = prev.map((c) => (c.id === activeChat.id ? withReply : c));
        if (storageKey && typeof window !== "undefined") {
          try {
            window.localStorage.setItem(storageKey, JSON.stringify(historyWithoutSourcedAnswers(next)));
            setStorageBytes(estimateLocalStorageBytes());
          } catch {
            setStorageWarningOpen(true);
          }
        }
        return next;
      });
    } finally {
      setSending(false);
    }
  };

  if (wsLoading || !activeWorkspace || !activeChat) {
    return (
      <div className="py-16 flex justify-center">
        <WaveformLoader label="Initializing Void..." />
      </div>
    );
  }

  return (
    <div className="relative h-[calc(100vh-7rem)] sm:h-[calc(100vh-8.5rem)] rounded-[12px] border border-border-primary bg-surface-primary overflow-hidden flex">
      {/* Mobile Backdrop for Chat History Drawer */}
      {historyOpen && (
        <div
          className="absolute inset-0 z-20 bg-black/50 backdrop-blur-[2px] md:hidden"
          onClick={() => setHistoryOpen(false)}
        />
      )}

      {/* Collapsible Left Chat History Sidebar */}
      <aside
        aria-hidden={!historyOpen}
        className={`absolute inset-y-0 left-0 z-30 md:static bg-canvas md:bg-canvas/50 border-r border-border-subtle flex-shrink-0 overflow-hidden transition-all duration-200 ease-out ${
          historyOpen
            ? "w-60 opacity-100 translate-x-0"
            : "w-0 opacity-0 -translate-x-full md:translate-x-0 border-r-0 pointer-events-none"
        }`}
      >
        <div className="w-60 h-full flex flex-col">
          <div className="p-3 border-b border-border-subtle flex items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-xs font-semibold text-text-primary">
              <div className="w-4 h-4 rounded-[2px] bg-text-primary flex items-center justify-center flex-shrink-0">
                <div className="w-1.5 h-1.5 bg-canvas rounded-[0.5px]" />
              </div>
              <span>Void</span>
            </div>
            <Button size="sm" variant="secondary" onClick={handleNewChat} className="h-7 px-2 gap-1">
              <Plus className="w-3.5 h-3.5" />
              <span>New</span>
            </Button>
          </div>

          <div className="flex-1 min-h-0 overflow-y-auto p-2 space-y-1">
            {chats.map((chat) => {
              const isActive = chat.id === activeChat.id;
              return (
                <div
                  key={chat.id}
                  className={`group flex items-center justify-between gap-1.5 px-2.5 py-2 rounded-[6px] text-xs cursor-pointer transition-colors ${
                    isActive
                      ? "bg-surface-secondary text-text-primary font-medium"
                      : "text-text-secondary hover:bg-surface-hover hover:text-text-primary"
                  }`}
                  onClick={() => handleSelectChat(chat.id)}
                >
                  <div className="flex items-center gap-2 min-w-0">
                    <MessageSquare className="w-3.5 h-3.5 text-text-muted flex-shrink-0" />
                    <span className="truncate">{chat.title}</span>
                  </div>
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      handleDeleteChat(chat.id);
                    }}
                    className="opacity-70 md:opacity-0 group-hover:opacity-100 p-1 text-text-muted hover:text-semantic-danger transition-opacity"
                    title="Delete chat"
                  >
                    <Trash2 className="w-3 h-3" />
                  </button>
                </div>
              );
            })}
          </div>

          <div className="p-3 border-t border-border-subtle text-[10px] font-mono text-text-muted flex items-center justify-between">
            <span>Local: {(storageBytes / 1024).toFixed(1)} KB</span>
            <button
              type="button"
              onClick={() => setStorageWarningOpen(true)}
              className="hover:text-text-primary underline"
            >
              Manage
            </button>
          </div>
        </div>
      </aside>

      {/* Main Conversation Pane */}
      <div className="flex-1 min-w-0 flex flex-col bg-surface-primary">
        {/* Single-Row Top Bar (All controls & dropdowns aligned in one row, scrollable on mobile) */}
        <div className="px-3 py-2 border-b border-border-subtle bg-surface-secondary/30 flex items-center gap-2 overflow-x-auto flex-nowrap">
          <button
            type="button"
            onClick={() => setHistoryOpen((o) => !o)}
            className="h-7 w-7 flex items-center justify-center rounded-[6px] border border-border-primary bg-surface-primary text-text-muted hover:text-text-primary flex-shrink-0 transition-colors"
            title={historyOpen ? "Collapse chat history" : "Expand chat history"}
            aria-label="Toggle chat history"
          >
            {historyOpen ? (
              <PanelLeftClose className="w-3.5 h-3.5" />
            ) : (
              <PanelLeft className="w-3.5 h-3.5" />
            )}
          </button>

          {/* Gemini Model Switcher */}
          <select
            value={activeChat.model}
            onChange={(e) =>
              updateActiveChat((c) => ({ ...c, model: e.target.value }))
            }
            className="h-7 w-40 flex-shrink-0 rounded-[6px] bg-surface-primary border border-border-primary px-2 text-[11px] font-mono text-text-primary truncate"
            title="Select Gemini Model"
          >
            {models.map((m) => (
              <option key={m.id} value={m.id}>
                {m.label}
              </option>
            ))}
          </select>

          {/* RAG vs Free Chat Toggle */}
          <div className="flex items-center rounded-[6px] border border-border-primary bg-surface-primary p-0.5 text-[11px] font-mono flex-shrink-0 whitespace-nowrap">
            <button
              type="button"
              onClick={() => updateActiveChat((c) => ({ ...c, mode: "rag" }))}
              className={`px-2 py-0.5 rounded-[4px] transition-colors ${
                activeChat.mode === "rag"
                  ? "bg-surface-secondary text-text-primary font-medium"
                  : "text-text-muted hover:text-text-primary"
              }`}
            >
              RAG
            </button>
            <button
              type="button"
              onClick={() => updateActiveChat((c) => ({ ...c, mode: "free" }))}
              className={`px-2 py-0.5 rounded-[4px] transition-colors ${
                activeChat.mode === "free"
                  ? "bg-surface-secondary text-text-primary font-medium"
                  : "text-text-muted hover:text-text-primary"
              }`}
            >
              Free
            </button>
          </div>

          {/* Hierarchical Context Dropdowns in the Same Row */}
          {activeChat.mode === "rag" && (
            <>
              <label className="flex items-center gap-1 text-xs whitespace-nowrap" title="Use Core relationships for the selected task, competition or project">
                <input type="checkbox" checked={useGraph} onChange={e=>setUseGraph(e.target.checked)}
                  disabled={!activeChat.taskId && !activeChat.competitionId && !activeChat.projectId}/>
                Lattice
              </label>
              <select
                value={activeChat.projectId}
                onChange={(e) => handleSelectProject(e.target.value)}
                className="h-7 w-36 flex-shrink-0 rounded-[6px] bg-surface-primary border border-border-primary px-2 text-[11px] font-mono text-text-primary truncate"
                title="Scope to Project"
              >
                <option value="">All Projects</option>
                {filteredOptions.projects.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </select>

              <select
                value={activeChat.competitionId}
                onChange={(e) => handleSelectCompetition(e.target.value)}
                className="h-7 w-36 flex-shrink-0 rounded-[6px] bg-surface-primary border border-border-primary px-2 text-[11px] font-mono text-text-primary truncate"
                title="Scope to Hackathon"
              >
                <option value="">All Hackathons</option>
                {filteredOptions.competitions.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </select>

              <select
                value={activeChat.taskId}
                onChange={(e) => handleSelectTask(e.target.value)}
                className="h-7 w-36 flex-shrink-0 rounded-[6px] bg-surface-primary border border-border-primary px-2 text-[11px] font-mono text-text-primary truncate"
                title="Scope to Task"
              >
                <option value="">All Tasks</option>
                {filteredOptions.tasks.map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.title}
                  </option>
                ))}
              </select>

              {(activeChat.projectId || activeChat.competitionId || activeChat.taskId) && (
                <button
                  type="button"
                  onClick={() =>
                    updateActiveChat((c) => ({
                      ...c,
                      projectId: "",
                      competitionId: "",
                      taskId: "",
                    }))
                  }
                  className="h-7 px-2 rounded-[6px] border border-border-subtle text-[10px] font-mono text-text-muted hover:text-text-primary flex-shrink-0 whitespace-nowrap"
                >
                  Clear
                </button>
              )}
            </>
          )}
        </div>

        {/* Messages Feed */}
        <div className="flex-1 min-h-0 overflow-y-auto p-4 sm:p-6 space-y-4 sm:space-y-5">
          {activeChat.messages.length === 0 ? (
            <div className="h-full flex flex-col items-center justify-center text-center max-w-md mx-auto space-y-3 px-2">
              <div className="w-10 h-10 rounded-[10px] border border-border-primary bg-surface-secondary flex items-center justify-center">
                <div className="w-5 h-5 rounded-[3px] bg-text-primary flex items-center justify-center">
                  <div className="w-2 h-2 bg-canvas rounded-[0.5px]" />
                </div>
              </div>
              <h2 className="text-base font-medium text-text-primary">Void</h2>
              <p className="text-xs text-text-muted leading-relaxed">
                Ask anything in Free Chat or ground answers in your authorized{" "}
                <span className="text-text-secondary">Projects</span>,{" "}
                <span className="text-text-secondary">Hackathons</span>, and{" "}
                <span className="text-text-secondary">Tasks</span>, and eligible records from your apps.
              </p>
            </div>
          ) : (
            activeChat.messages.filter((msg) => !msg.usedAppKnowledge || msg.sourcedFor === storageKey).map((msg) => (
              <div
                key={msg.id}
                className={`flex ${msg.role === "user" ? "justify-end" : "justify-start"}`}
              >
                <div
                  className={`max-w-[92%] sm:max-w-[82%] rounded-[10px] px-3.5 py-2.5 sm:px-4 sm:py-3 ${
                    msg.role === "user"
                      ? "bg-surface-elevated border border-border-primary text-xs text-text-primary whitespace-pre-wrap"
                      : "bg-surface-secondary/40 border border-border-subtle text-text-primary"
                  }`}
                >
                  {msg.role === "assistant" && (
                    <div className="flex flex-wrap items-center gap-1.5 text-[10px] font-mono text-text-muted mb-2">
                      <span className="text-text-secondary font-medium">VOID</span>
                      {msg.model && <span>· {msg.model}</span>}
                      {msg.contextSummary && <span>· {msg.contextSummary}</span>}
                    </div>
                  )}
                  {msg.usedAppKnowledge ? (
                    <>
                      <p className="whitespace-pre-wrap break-words text-sm">{msg.content}</p>
                      {msg.graphSources?.map(citation=>(
                        <a className="block mt-2 text-xs underline" key={citation.label}
                          href={`/dashboard/lattice?focus=${citation.source.id}`}>
                          [{citation.label}] {citation.source.title} → {citation.relation.replaceAll("_"," ")} → {citation.target.title}
                        </a>
                      ))}
                      {!!msg.citations?.length && <KnowledgeCitations citations={msg.citations} agentToken={agentToken} />}
                    </>
                  ) : msg.role === "assistant" ? (
                    <MarkdownViewer content={msg.content} />
                  ) : (
                    msg.content
                  )}
                </div>
              </div>
            ))
          )}
          {sending && (
            <div className="flex justify-start">
              <div className="px-4 py-2.5 rounded-[10px] border border-border-subtle bg-surface-secondary/40">
                <WaveformLoader size="sm" label="Void is thinking..." />
              </div>
            </div>
          )}
          <div ref={messagesEndRef} />
        </div>

        {/* Bottom Composer */}
        <form
          onSubmit={handleSend}
          className="p-3 sm:p-4 border-t border-border-subtle bg-surface-primary flex items-end gap-2"
        >
          <textarea
            ref={composerRef}
            rows={1}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                handleSend();
              }
            }}
            placeholder={
              activeChat.mode === "rag"
                ? "Ask Void about this workspace or your selected project..."
                : "Chat freely with Void..."
            }
            className="flex-1 px-3 py-2.5 rounded-[8px] border border-border-primary bg-surface-secondary/40 text-xs text-text-primary placeholder:text-text-muted focus:outline-none focus:border-border-strong resize-none leading-relaxed"
          />
          <Button type="submit" size="sm" disabled={sending || !input.trim()} className="h-9 px-3 flex-shrink-0">
            <Send className="w-3.5 h-3.5" />
          </Button>
        </form>
      </div>

      {/* LocalStorage Quota Management Modal */}
      {storageWarningOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/60 backdrop-blur-md"
          onClick={() => setStorageWarningOpen(false)}
        >
          <div
            className="w-full max-w-md rounded-[12px] border border-border-primary bg-surface-elevated p-5 space-y-4 shadow-elevation-modal"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2 text-sm font-medium text-text-primary">
                <AlertTriangle className="w-4 h-4 text-semantic-warning" />
                <span>Local Chat Storage</span>
              </div>
              <button
                type="button"
                onClick={() => setStorageWarningOpen(false)}
                className="text-text-muted hover:text-text-primary"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <p className="text-xs text-text-muted">
              Browser localStorage is using{" "}
              <span className="font-mono text-text-primary">
                {(storageBytes / 1024).toFixed(1)} KB
              </span>
              . Delete older chats below to free up space if storage approaches capacity.
            </p>
            <div className="max-h-56 overflow-y-auto divide-y divide-border-subtle border border-border-subtle rounded-[8px]">
              {chats.map((c) => (
                <div key={c.id} className="px-3 py-2 flex items-center justify-between gap-2 text-xs">
                  <div className="min-w-0">
                    <div className="truncate text-text-primary font-medium">{c.title}</div>
                    <div className="text-[10px] font-mono text-text-muted">
                      {c.messages.length} msgs · {new Date(c.updatedAt).toLocaleDateString()}
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={() => handleDeleteChat(c.id)}
                    className="p-1.5 text-text-muted hover:text-semantic-danger"
                    title="Delete chat"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
              ))}
            </div>
            <div className="flex justify-end">
              <Button size="sm" variant="secondary" onClick={() => setStorageWarningOpen(false)}>
                Done
              </Button>
            </div>
          </div>
        </div>
      )}

      {/* Blurred Password Lock Overlay over Main Pane (Server-Enforced) */}
      {!gateUnlocked && (
        <div className="absolute inset-0 z-40 bg-black/65 backdrop-blur-md flex items-center justify-center p-4">
          <div className="w-full max-w-sm rounded-[12px] border border-border-primary bg-surface-elevated p-6 shadow-elevation-modal space-y-4">
            <div className="flex items-center gap-2.5">
              <div className="w-5 h-5 rounded-[3px] bg-text-primary flex items-center justify-center flex-shrink-0">
                <div className="w-2 h-2 bg-canvas rounded-[0.5px]" />
              </div>
              <div>
                <h2 className="text-sm font-semibold text-text-primary">
                  Void Agent Locked
                </h2>
                <p className="text-[11px] font-mono text-text-muted">
                  Password required to access the Void Agent
                </p>
              </div>
            </div>

            {gateLoading ? (
              <div className="text-xs font-mono text-text-muted py-4">
                Verifying security gate...
              </div>
            ) : cooldownSeconds > 0 ? (
              <div className="p-3.5 rounded-[8px] border border-semantic-danger/30 bg-semantic-danger/10 space-y-1.5">
                <div className="flex items-center gap-2 text-xs font-medium text-semantic-danger">
                  <Lock className="w-3.5 h-3.5" />
                  <span>Too many failed attempts (5/{maxAttempts})</span>
                </div>
                <p className="text-[11px] font-mono text-text-secondary">
                  Cooldown active: {Math.floor(cooldownSeconds / 60)}m{" "}
                  {String(cooldownSeconds % 60).padStart(2, "0")}s remaining.
                </p>
              </div>
            ) : (
              <form onSubmit={handleUnlock} className="space-y-3">
                <div>
                  <Input
                    type="password"
                    required
                    autoFocus
                    value={gatePassword}
                    onChange={(e) => setGatePassword(e.target.value)}
                    placeholder="Enter Void Agent password..."
                  />
                  <p className="text-[11px] text-text-muted mt-1.5">
                    Contact the creator for password.{" "}
                    <a
                      href="mailto:rijurajdatta8@gmail.com"
                      className="text-text-secondary underline hover:text-text-primary"
                    >
                      rijurajdatta8@gmail.com
                    </a>
                  </p>
                </div>

                {failedAttempts > 0 && (
                  <div className="text-[11px] font-mono text-semantic-warning">
                    Failed attempts: {failedAttempts} / {maxAttempts}
                  </div>
                )}

                <Button type="submit" size="sm" className="w-full gap-1.5" disabled={unlocking}>
                  <Lock className="w-3.5 h-3.5" />
                  <span>{unlocking ? "Verifying..." : "Unlock Void Agent"}</span>
                </Button>
              </form>
            )}
          </div>
        </div>
      )}

      {/* Password Result Feedback Modal (Right or Wrong) */}
      {gateModal.open && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/65 backdrop-blur-md"
          onClick={() => setGateModal((m) => ({ ...m, open: false }))}
        >
          <div
            className="w-full max-w-sm rounded-[12px] border border-border-primary bg-surface-elevated p-5 space-y-4 shadow-elevation-modal"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2 text-sm font-medium text-text-primary">
                {gateModal.success ? (
                  <CheckCircle2 className="w-4 h-4 text-semantic-success" />
                ) : (
                  <Lock className="w-4 h-4 text-semantic-danger" />
                )}
                <span>{gateModal.title}</span>
              </div>
              <button
                type="button"
                onClick={() => setGateModal((m) => ({ ...m, open: false }))}
                className="text-text-muted hover:text-text-primary"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <p className="text-xs text-text-secondary leading-relaxed">{gateModal.message}</p>
            <div className="flex justify-end">
              <Button
                size="sm"
                variant={gateModal.success ? "primary" : "secondary"}
                onClick={() => setGateModal((m) => ({ ...m, open: false }))}
              >
                {gateModal.success ? "Continue" : "Close"}
              </Button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
