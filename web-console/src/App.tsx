import {
  Activity,
  Bot,
  Camera,
  Clock3,
  Database,
  Image,
  LayoutDashboard,
  ListChecks,
  LoaderCircle,
  Printer,
  RefreshCw,
  ScrollText,
  Send,
  TerminalSquare,
  Waves,
} from "lucide-react";
import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type FormEvent,
} from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { cn } from "@/lib/utils";

type ToolTrace = {
  id: number | null;
  name: string;
  arguments: Record<string, unknown>;
  status: "completed" | "failed";
  result: Record<string, unknown>;
  created_at?: string | null;
  finished_at?: string | null;
};

type SessionSummary = {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
  message_count: number;
  last_message?: string | null;
};

type MessageRecord = {
  id: number;
  session_id: string;
  role: "user" | "assistant";
  content: string;
  created_at: string;
  tool_calls: ToolTrace[];
};

type SessionMessagesResponse = {
  session: SessionSummary;
  messages: MessageRecord[];
};

type DashboardItem = {
  type: string;
  title: string;
  summary: string;
  created_at: string;
};

type DashboardResponse = {
  today: string;
  counts: Record<string, number>;
  recent_activity: DashboardItem[];
  timeline: DashboardItem[];
};

type TimelineEntry = {
  id: number;
  start_at: string;
  end_at: string;
  title: string;
  summary: string;
  category: string;
  confidence?: number | null;
};

type TimelineEntriesResponse = {
  date: string;
  counts: Record<string, number>;
  entries: TimelineEntry[];
};

type TimelineBatch = {
  id: number;
  start_at: string;
  end_at: string;
  capture_count: number;
  status: string;
  created_at: string;
};

type TimelineStatusResponse = {
  running: boolean;
  configured: boolean;
  provider?: string | null;
  observation_model?: string | null;
  text_model?: string | null;
  last_capture_at?: string | null;
  last_batch_at?: string | null;
  last_analysis_at?: string | null;
  last_recompute_at?: string | null;
  last_error?: string | null;
  counts: Record<string, number>;
};

type ObservationRecord = {
  id: number;
  batch_id: number;
  start_at: string;
  end_at: string;
  summary: string;
  detail: string;
  confidence?: number | null;
};

type CameraStatusPayload = {
  enabled: boolean;
  running: boolean;
  ready: boolean;
  opencv_installed: boolean;
  camera_open: boolean;
  device_index: number;
  device_path: string;
  interval_seconds: number;
  frame_width?: number | null;
  frame_height?: number | null;
  jpeg_quality: number;
  captures_dir: string;
  last_error?: string | null;
  last_capture?: Record<string, unknown> | null;
};

type CameraDebugCapture = {
  id: number;
  source_type: string;
  storage_path: string;
  mime_type: string;
  captured_at: string;
  width?: number | null;
  height?: number | null;
  sha256: string;
  source_meta: Record<string, unknown>;
  status: string;
  error_message?: string | null;
  created_at: string;
  image_url: string;
  batch?: TimelineBatch | null;
  observations: ObservationRecord[];
  timeline_entries: TimelineEntry[];
};

type CameraAiLog = {
  kind: string;
  created_at?: string | null;
  status: string;
  title: string;
  detail: string;
  payload: Record<string, unknown>;
};

type CameraDebugResponse = {
  camera_status: CameraStatusPayload;
  timeline_status: TimelineStatusResponse;
  dashboard: DashboardResponse;
  recent_captures: CameraDebugCapture[];
  ai_logs: CameraAiLog[];
};

type CronJob = {
  id: number;
  name: string;
  schedule_type: "once" | "interval" | "cron";
  schedule_expr: string;
  prompt: string;
  enabled: boolean;
  next_run_at?: string | null;
  last_run_at?: string | null;
  created_at: string;
  updated_at: string;
};

type PrintLogRecord = {
  id: number;
  content: string;
  backend: string;
  status: string;
  detail?: string | null;
  error_message?: string | null;
  created_at: string;
  finished_at: string;
};

type PrinterStatusPayload = {
  backend: string;
  ready: boolean;
  port?: string | null;
  baud?: number | null;
  width?: number | null;
  feed_lines?: number | null;
  font_size?: number | null;
  dependencies_ready?: boolean;
  issues?: string[];
  last_error?: string | null;
  detail?: string;
  status_raw?: Record<string, unknown> | null;
  status_decoded?: Record<string, unknown> | null;
  wired?: boolean;
  status?: string;
  print_log_count?: number;
};

type PrinterPrintTextResponse = {
  printed: boolean;
  backend: string;
  detail?: string | null;
  error?: string | null;
  print_log: PrintLogRecord;
};

type StatusResponse = {
  runtime: Record<string, unknown>;
  scheduler: Record<string, unknown>;
  storage: Record<string, unknown>;
  devices: Record<string, unknown>;
};

type BrokerEvent = {
  type: string;
  payload: Record<string, unknown>;
};

type OverviewState = {
  sessions: SessionSummary[];
  toolCalls: ToolTrace[];
  cronJobs: CronJob[];
  dashboard: DashboardResponse | null;
  status: StatusResponse | null;
  timeline: TimelineEntriesResponse | null;
  timelineStatus: TimelineStatusResponse | null;
  timelineBatches: TimelineBatch[];
  printLogs: PrintLogRecord[];
  cameraDebug: CameraDebugResponse | null;
};

type StreamState = {
  active: boolean;
  content: string;
};

const initialOverview: OverviewState = {
  sessions: [],
  toolCalls: [],
  cronJobs: [],
  dashboard: null,
  status: null,
  timeline: null,
  timelineStatus: null,
  timelineBatches: [],
  printLogs: [],
  cameraDebug: null,
};

function formatTime(value?: string | null) {
  if (!value) {
    return "n/a";
  }
  try {
    return new Date(value).toLocaleString();
  } catch {
    return value;
  }
}

function pretty(value: unknown) {
  return JSON.stringify(value, null, 2);
}

function normalizePrinterStatus(value: unknown): PrinterStatusPayload | null {
  if (!value || typeof value !== "object") {
    return null;
  }
  const payload = value as Record<string, unknown>;
  return {
    backend: typeof payload.backend === "string" ? payload.backend : "unknown",
    ready: Boolean(payload.ready),
    port: typeof payload.port === "string" ? payload.port : null,
    baud: typeof payload.baud === "number" ? payload.baud : null,
    width: typeof payload.width === "number" ? payload.width : null,
    feed_lines: typeof payload.feed_lines === "number" ? payload.feed_lines : null,
    font_size: typeof payload.font_size === "number" ? payload.font_size : null,
    dependencies_ready:
      typeof payload.dependencies_ready === "boolean" ? payload.dependencies_ready : undefined,
    issues: Array.isArray(payload.issues)
      ? payload.issues.filter((item): item is string => typeof item === "string")
      : [],
    last_error: typeof payload.last_error === "string" ? payload.last_error : null,
    detail: typeof payload.detail === "string" ? payload.detail : undefined,
    status_raw:
      payload.status_raw && typeof payload.status_raw === "object"
        ? (payload.status_raw as Record<string, unknown>)
        : null,
    status_decoded:
      payload.status_decoded && typeof payload.status_decoded === "object"
        ? (payload.status_decoded as Record<string, unknown>)
        : null,
    wired: typeof payload.wired === "boolean" ? payload.wired : undefined,
    status: typeof payload.status === "string" ? payload.status : undefined,
    print_log_count: typeof payload.print_log_count === "number" ? payload.print_log_count : undefined,
  };
}

async function extractError(response: Response) {
  const detail = await response.text();
  try {
    const parsed = JSON.parse(detail);
    return parsed.detail || parsed.message || detail || response.statusText;
  } catch {
    return detail || response.statusText;
  }
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  if (!response.ok) {
    throw new Error(await extractError(response));
  }
  return (await response.json()) as T;
}

function parseSseBlock(block: string) {
  const lines = block.split(/\r?\n/);
  let event = "message";
  const dataLines: string[] = [];
  for (const line of lines) {
    if (line.startsWith("event:")) {
      event = line.slice(6).trim();
      continue;
    }
    if (line.startsWith("data:")) {
      dataLines.push(line.slice(5).trim());
    }
  }
  if (!dataLines.length) {
    return null;
  }
  return {
    type: event,
    data: JSON.parse(dataLines.join("\n")) as Record<string, unknown>,
  };
}

async function streamChat(
  body: Record<string, unknown>,
  onEvent: (event: { type: string; data: Record<string, unknown> }) => Promise<void>,
) {
  const response = await fetch("/api/chat/stream", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!response.ok) {
    throw new Error(await extractError(response));
  }
  if (!response.body) {
    throw new Error("Browser streaming is unavailable.");
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  while (true) {
    const { value, done } = await reader.read();
    buffer += decoder.decode(value || new Uint8Array(), { stream: !done });
    let boundary = buffer.indexOf("\n\n");
    while (boundary !== -1) {
      const block = buffer.slice(0, boundary).trim();
      buffer = buffer.slice(boundary + 2);
      if (block) {
        const event = parseSseBlock(block);
        if (event) {
          await onEvent(event);
        }
      }
      boundary = buffer.indexOf("\n\n");
    }
    if (done) {
      break;
    }
  }
}

function StatPill({
  label,
  value,
}: {
  label: string;
  value: string | number | undefined;
}) {
  return (
    <div className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2">
      <div className="text-[11px] uppercase tracking-[0.12em] text-slate-500">
        {label}
      </div>
      <div className="mt-1 text-lg font-semibold text-slate-950">{value ?? "n/a"}</div>
    </div>
  );
}

export function App() {
  const [overview, setOverview] = useState<OverviewState>(initialOverview);
  const [activeCenterTab, setActiveCenterTab] = useState<"chat" | "camera" | "printer">("chat");
  const [selectedSessionId, setSelectedSessionId] = useState<string | null>(null);
  const [sessionMessages, setSessionMessages] = useState<SessionMessagesResponse | null>(null);
  const [chatInput, setChatInput] = useState("");
  const [chatStatus, setChatStatus] = useState("");
  const [cameraActionStatus, setCameraActionStatus] = useState("");
  const [printerInput, setPrinterInput] = useState("你好，打印机。\nThis is a printer debug test.");
  const [printerActionStatus, setPrinterActionStatus] = useState("");
  const [printerStatus, setPrinterStatus] = useState<PrinterStatusPayload | null>(null);
  const [printing, setPrinting] = useState(false);
  const [livePreviewEnabled, setLivePreviewEnabled] = useState(false);
  const [livePreviewUrl, setLivePreviewUrl] = useState<string | null>(null);
  const [livePreviewCapturedAt, setLivePreviewCapturedAt] = useState<string | null>(null);
  const [livePreviewError, setLivePreviewError] = useState("");
  const [streamState, setStreamState] = useState<StreamState>({ active: false, content: "" });
  const [events, setEvents] = useState<BrokerEvent[]>([]);
  const [cronForm, setCronForm] = useState({
    name: "",
    schedule_type: "interval",
    schedule_expr: "",
    prompt: "",
  });
  const eventsSocketRef = useRef<WebSocket | null>(null);
  const livePreviewObjectUrlRef = useRef<string | null>(null);

  const selectedSession = useMemo(
    () => overview.sessions.find((item) => item.id === selectedSessionId) ?? null,
    [overview.sessions, selectedSessionId],
  );

  async function loadOverview() {
    const [
      sessions,
      toolCalls,
      cronJobs,
      dashboard,
      status,
      timeline,
      timelineStatus,
      timelineBatches,
      printLogs,
      cameraDebug,
    ] = await Promise.all([
      request<SessionSummary[]>("/api/sessions"),
      request<ToolTrace[]>("/api/tool-calls"),
      request<CronJob[]>("/api/cron/jobs"),
      request<DashboardResponse>("/api/dashboard/today"),
      request<StatusResponse>("/api/status"),
      request<TimelineEntriesResponse>("/api/timeline/today"),
      request<TimelineStatusResponse>("/api/timeline/status"),
      request<TimelineBatch[]>("/api/timeline/batches"),
      request<PrintLogRecord[]>("/api/print-logs"),
      request<CameraDebugResponse>("/api/device/camera/debug"),
    ]);
    setOverview({
      sessions,
      toolCalls,
      cronJobs,
      dashboard,
      status,
      timeline,
      timelineStatus,
      timelineBatches,
      printLogs,
      cameraDebug,
    });
    setSelectedSessionId((current) => current ?? sessions[0]?.id ?? null);
  }

  async function loadMessages(sessionId: string) {
    const payload = await request<SessionMessagesResponse>(`/api/sessions/${sessionId}/messages`);
    setSessionMessages(payload);
  }

  async function refreshLivePreview() {
    try {
      const response = await fetch(`/api/device/camera/preview?ts=${Date.now()}`, {
        cache: "no-store",
      });
      if (!response.ok) {
        throw new Error(await extractError(response));
      }
      const blob = await response.blob();
      const nextUrl = URL.createObjectURL(blob);
      if (livePreviewObjectUrlRef.current) {
        URL.revokeObjectURL(livePreviewObjectUrlRef.current);
      }
      livePreviewObjectUrlRef.current = nextUrl;
      setLivePreviewUrl(nextUrl);
      setLivePreviewCapturedAt(response.headers.get("X-Captured-At"));
      setLivePreviewError("");
    } catch (error) {
      setLivePreviewError(error instanceof Error ? error.message : "camera preview failed");
    }
  }

  async function handleManualCameraCapture() {
    setCameraActionStatus("capturing");
    try {
      await request("/api/device/camera/capture", {
        method: "POST",
        body: JSON.stringify({
          reason: "web-console manual capture",
          source: "manual",
          register_timeline: true,
        }),
      });
      setCameraActionStatus("captured");
      await loadOverview();
    } catch (error) {
      setCameraActionStatus(error instanceof Error ? error.message : "camera capture failed");
    }
  }

  async function refreshPrinterStatus() {
    const payload = await request<PrinterStatusPayload>("/api/device/printer/status");
    setPrinterStatus(payload);
    return payload;
  }

  async function handlePrinterRefresh() {
    setPrinterActionStatus("refreshing printer status");
    try {
      await Promise.all([loadOverview(), refreshPrinterStatus()]);
      setPrinterActionStatus("printer status refreshed");
    } catch (error) {
      setPrinterActionStatus(error instanceof Error ? error.message : "printer status failed");
    }
  }

  async function handlePrinterSubmit(event: FormEvent) {
    event.preventDefault();
    const text = printerInput.trim();
    if (!text || printing) {
      return;
    }
    setPrinting(true);
    setPrinterActionStatus("printing");
    try {
      const result = await request<PrinterPrintTextResponse>("/api/device/printer/print-text", {
        method: "POST",
        body: JSON.stringify({ text }),
      });
      await Promise.all([loadOverview(), refreshPrinterStatus()]);
      setPrinterActionStatus(result.detail || `printed via ${result.backend}`);
    } catch (error) {
      setPrinterActionStatus(error instanceof Error ? error.message : "printer request failed");
      try {
        await refreshPrinterStatus();
      } catch {
        // keep the original action error visible
      }
    } finally {
      setPrinting(false);
    }
  }

  useEffect(() => {
    void loadOverview();
  }, []);

  useEffect(() => {
    if (activeCenterTab !== "printer" || printerStatus) {
      return;
    }
    void refreshPrinterStatus().catch(() => undefined);
  }, [activeCenterTab, printerStatus]);

  useEffect(() => {
    if (!livePreviewEnabled || activeCenterTab !== "camera") {
      return;
    }
    void refreshLivePreview();
    const timer = window.setInterval(() => {
      void refreshLivePreview();
    }, 2500);
    return () => window.clearInterval(timer);
  }, [activeCenterTab, livePreviewEnabled]);

  useEffect(() => {
    if (!selectedSessionId) {
      setSessionMessages(null);
      return;
    }
    void loadMessages(selectedSessionId);
  }, [selectedSessionId]);

  useEffect(() => {
    const timer = window.setInterval(() => {
      void loadOverview();
      if (selectedSessionId) {
        void loadMessages(selectedSessionId);
      }
    }, 15000);
    return () => window.clearInterval(timer);
  }, [selectedSessionId]);

  useEffect(() => {
    const protocol = window.location.protocol === "https:" ? "wss" : "ws";
    const socket = new WebSocket(`${protocol}://${window.location.host}/ws/events`);
    eventsSocketRef.current = socket;
    socket.onmessage = (event) => {
      const payload = JSON.parse(event.data) as BrokerEvent;
      setEvents((current) => [payload, ...current].slice(0, 120));
      if (
        [
          "message.created",
          "tool_call.created",
          "cron.updated",
          "cron.deleted",
          "cron.run",
          "session.updated",
          "timeline.capture.registered",
        ].includes(payload.type)
      ) {
        void loadOverview();
        if (selectedSessionId) {
          void loadMessages(selectedSessionId);
        }
      }
    };
    return () => socket.close();
  }, [selectedSessionId]);

  async function handleChatSubmit(event: FormEvent) {
    event.preventDefault();
    const message = chatInput.trim();
    if (!message || streamState.active) {
      return;
    }
    setChatInput("");
    setChatStatus("streaming");
    setStreamState({ active: true, content: "" });
    try {
      await streamChat(
        { message, session_id: selectedSessionId },
        async (streamEvent) => {
          if (streamEvent.type === "session") {
            const sessionId = String(streamEvent.data.session_id || "");
            setSelectedSessionId(sessionId);
            return;
          }
          if (streamEvent.type === "delta") {
            setStreamState((current) => ({
              active: true,
              content: `${current.content}${String(streamEvent.data.text || "")}`,
            }));
            return;
          }
          if (streamEvent.type === "done") {
            setChatStatus(String(streamEvent.data.runtime || "done"));
          }
          if (streamEvent.type === "error") {
            setChatStatus(String(streamEvent.data.message || "error"));
          }
        },
      );
      await loadOverview();
      if (selectedSessionId) {
        await loadMessages(selectedSessionId);
      }
    } catch (error) {
      setChatStatus(error instanceof Error ? error.message : "chat failed");
    } finally {
      setStreamState((current) => ({ active: false, content: current.content }));
    }
  }

  async function handleCronSubmit(event: FormEvent) {
    event.preventDefault();
    await request("/api/cron/jobs", {
      method: "POST",
      body: JSON.stringify({
        ...cronForm,
        enabled: true,
      }),
    });
    setCronForm({
      name: "",
      schedule_type: "interval",
      schedule_expr: "",
      prompt: "",
    });
    await loadOverview();
  }

  async function toggleCron(job: CronJob) {
    await request(`/api/cron/jobs/${job.id}`, {
      method: "PUT",
      body: JSON.stringify({ enabled: !job.enabled }),
    });
    await loadOverview();
  }

  async function triggerCron(jobId: number) {
    await request(`/api/cron/jobs/${jobId}/trigger`, { method: "POST" });
    await loadOverview();
  }

  async function deleteCron(jobId: number) {
    await request(`/api/cron/jobs/${jobId}`, { method: "DELETE" });
    await loadOverview();
  }

  useEffect(() => {
    return () => {
      eventsSocketRef.current?.close();
      if (livePreviewObjectUrlRef.current) {
        URL.revokeObjectURL(livePreviewObjectUrlRef.current);
      }
    };
  }, []);

  const assistantDraft = streamState.content;
  const cameraDebug = overview.cameraDebug;
  const fallbackPreviewUrl = cameraDebug?.recent_captures[0]?.image_url ?? null;
  const previewImageUrl = livePreviewUrl ?? fallbackPreviewUrl;
  const printerSnapshot = normalizePrinterStatus(overview.status?.devices?.printer);
  const currentPrinterStatus = printerStatus ?? printerSnapshot;

  return (
    <div className="min-h-screen p-4 text-slate-950 md:p-6">
      <div className="mx-auto grid max-w-[1600px] gap-4 xl:grid-cols-[280px_minmax(0,1fr)_440px]">
        <Card className="h-[calc(100vh-2rem)] overflow-hidden">
          <CardHeader>
            <div>
              <div className="text-[11px] uppercase tracking-[0.16em] text-slate-500">
                Jiligulu
              </div>
              <CardTitle className="mt-1">Sessions</CardTitle>
            </div>
            <Button variant="outline" className="h-8 px-3" onClick={() => void loadOverview()}>
              <RefreshCw className="mr-2 h-4 w-4" />
              刷新
            </Button>
          </CardHeader>
          <CardContent className="h-[calc(100%-73px)] overflow-y-auto space-y-2">
            {overview.sessions.length === 0 ? (
              <div className="rounded-lg border border-dashed border-slate-200 p-4 text-sm text-slate-500">
                数据库里还没有 session。
              </div>
            ) : null}
            {overview.sessions.map((session) => (
              <button
                key={session.id}
                type="button"
                onClick={() => setSelectedSessionId(session.id)}
                className={cn(
                  "w-full rounded-lg border px-3 py-3 text-left transition",
                  selectedSessionId === session.id
                    ? "border-slate-950 bg-slate-950 text-white"
                    : "border-slate-200 bg-white hover:border-slate-400",
                )}
              >
                <div className="text-sm font-semibold">{session.title}</div>
                <div
                  className={cn(
                    "mt-1 text-xs",
                    selectedSessionId === session.id ? "text-slate-300" : "text-slate-500",
                  )}
                >
                  {session.message_count} messages
                </div>
                <div
                  className={cn(
                    "mt-2 line-clamp-2 text-xs",
                    selectedSessionId === session.id ? "text-slate-200" : "text-slate-600",
                  )}
                >
                  {session.last_message || "暂无消息"}
                </div>
              </button>
            ))}
          </CardContent>
        </Card>

        <div className="grid gap-4">
          <Card className="overflow-hidden">
            <CardHeader>
              <div>
                <div className="flex items-center gap-2">
                  <Badge variant="muted">Debug Console</Badge>
                  <Badge
                    variant={
                      activeCenterTab === "chat"
                        ? streamState.active
                          ? "warning"
                          : "success"
                        : activeCenterTab === "camera"
                          ? cameraDebug?.camera_status.ready
                            ? "success"
                            : "warning"
                          : currentPrinterStatus?.ready
                            ? "success"
                            : "warning"
                    }
                  >
                    {activeCenterTab === "chat"
                      ? streamState.active
                        ? "streaming"
                        : "idle"
                      : activeCenterTab === "camera"
                        ? cameraDebug?.camera_status.ready
                          ? "camera ready"
                          : "camera debug"
                        : currentPrinterStatus?.ready
                          ? "printer ready"
                          : "printer debug"}
                  </Badge>
                  <div className="ml-2 flex items-center gap-1 rounded-lg border border-slate-200 bg-slate-50 p-1">
                    <button
                      type="button"
                      onClick={() => setActiveCenterTab("chat")}
                      className={cn(
                        "inline-flex items-center gap-2 rounded-md px-3 py-1.5 text-xs font-medium transition",
                        activeCenterTab === "chat"
                          ? "bg-slate-950 text-white"
                          : "text-slate-600 hover:bg-white",
                      )}
                    >
                      <TerminalSquare className="h-3.5 w-3.5" />
                      Chat
                    </button>
                    <button
                      type="button"
                      onClick={() => setActiveCenterTab("camera")}
                      className={cn(
                        "inline-flex items-center gap-2 rounded-md px-3 py-1.5 text-xs font-medium transition",
                        activeCenterTab === "camera"
                          ? "bg-slate-950 text-white"
                          : "text-slate-600 hover:bg-white",
                      )}
                    >
                      <Camera className="h-3.5 w-3.5" />
                      Camera Debug
                    </button>
                    <button
                      type="button"
                      onClick={() => setActiveCenterTab("printer")}
                      className={cn(
                        "inline-flex items-center gap-2 rounded-md px-3 py-1.5 text-xs font-medium transition",
                        activeCenterTab === "printer"
                          ? "bg-slate-950 text-white"
                          : "text-slate-600 hover:bg-white",
                      )}
                    >
                      <Printer className="h-3.5 w-3.5" />
                      Printer Debug
                    </button>
                  </div>
                </div>
                <CardTitle className="mt-2 text-base">
                  {activeCenterTab === "chat"
                    ? "Chat / Tool Calls / Real Runtime Data"
                    : activeCenterTab === "camera"
                      ? "Camera / AI Analysis / Dashboard"
                      : "Printer / Text Debug / Print Logs"}
                </CardTitle>
              </div>
              <div className="text-right text-xs text-slate-500">
                {selectedSession ? formatTime(selectedSession.updated_at) : "未选择 session"}
              </div>
            </CardHeader>
            <CardContent>
              {activeCenterTab === "chat" ? (
                <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_320px]">
                  <div className="space-y-4">
                    <div className="grid gap-3 md:grid-cols-3">
                      <StatPill label="Messages Today" value={overview.dashboard?.counts.messages} />
                      <StatPill label="Tool Calls Today" value={overview.dashboard?.counts.tool_calls} />
                      <StatPill label="Job Runs Today" value={overview.dashboard?.counts.job_runs} />
                    </div>

                    <div className="max-h-[420px] space-y-3 overflow-y-auto rounded-lg border border-slate-200 bg-slate-50 p-3">
                      {sessionMessages?.messages.map((message) => (
                        <div
                          key={message.id}
                          className={cn(
                            "rounded-lg border px-3 py-3",
                            message.role === "assistant"
                              ? "border-emerald-100 bg-white"
                              : "border-slate-200 bg-white",
                          )}
                        >
                          <div className="flex items-center justify-between gap-3 text-xs text-slate-500">
                            <span className="inline-flex items-center gap-1">
                              {message.role === "assistant" ? (
                                <Bot className="h-3.5 w-3.5" />
                              ) : (
                                <Activity className="h-3.5 w-3.5" />
                              )}
                              {message.role}
                            </span>
                            <span>{formatTime(message.created_at)}</span>
                          </div>
                          <div className="mt-2 whitespace-pre-wrap text-sm leading-6 text-slate-900">
                            {message.content}
                          </div>
                          {message.tool_calls.length ? (
                            <div className="mt-3 flex flex-wrap gap-2">
                              {message.tool_calls.map((tool) => (
                                <Badge
                                  key={`${message.id}-${tool.id ?? tool.name}`}
                                  variant={tool.status === "completed" ? "success" : "danger"}
                                >
                                  {tool.name}
                                </Badge>
                              ))}
                            </div>
                          ) : null}
                        </div>
                      ))}
                      {streamState.active || assistantDraft ? (
                        <div className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-3">
                          <div className="flex items-center gap-2 text-xs text-amber-700">
                            <LoaderCircle className="h-3.5 w-3.5 animate-spin" />
                            assistant draft
                          </div>
                          <div className="mt-2 whitespace-pre-wrap text-sm leading-6 text-slate-900">
                            {assistantDraft || "等待输出..."}
                          </div>
                        </div>
                      ) : null}
                    </div>

                    <form className="space-y-3" onSubmit={(event) => void handleChatSubmit(event)}>
                      <Textarea
                        value={chatInput}
                        onChange={(event) => setChatInput(event.target.value)}
                        placeholder="真实调用 FastAPI / SSE。试试：status / timeline / print 你好 / !pwd"
                        className="min-h-28"
                      />
                      <div className="flex items-center justify-between gap-3">
                        <div className="text-xs text-slate-500">
                          {chatStatus || "使用现有 chat runtime，输出全部来自真实接口。"}
                        </div>
                        <Button type="submit" disabled={streamState.active}>
                          <Send className="mr-2 h-4 w-4" />
                          发送
                        </Button>
                      </div>
                    </form>
                  </div>

                  <div className="space-y-4">
                    <Card className="border-slate-200 shadow-none">
                      <CardHeader>
                        <CardTitle className="flex items-center gap-2">
                          <Clock3 className="h-4 w-4" />
                          今日活动
                        </CardTitle>
                      </CardHeader>
                      <CardContent className="space-y-3">
                        {overview.dashboard?.recent_activity.length ? (
                          overview.dashboard.recent_activity.map((item, index) => (
                            <div
                              key={`${item.created_at}-${index}`}
                              className="rounded-lg border border-slate-200 p-3"
                            >
                              <div className="flex items-center justify-between gap-3">
                                <div className="text-sm font-medium">{item.title}</div>
                                <Badge variant="muted">{item.type}</Badge>
                              </div>
                              <div className="mt-2 text-xs text-slate-500">{formatTime(item.created_at)}</div>
                              <div className="mt-2 text-sm text-slate-700">{item.summary}</div>
                            </div>
                          ))
                        ) : (
                          <div className="text-sm text-slate-500">今天还没有活动记录。</div>
                        )}
                      </CardContent>
                    </Card>

                    <Card className="border-slate-200 shadow-none">
                      <CardHeader>
                        <CardTitle className="flex items-center gap-2">
                          <Waves className="h-4 w-4" />
                          Timeline
                        </CardTitle>
                      </CardHeader>
                      <CardContent className="space-y-3">
                        <div className="grid gap-2 md:grid-cols-2">
                          <StatPill label="Entries" value={overview.timeline?.counts.entries} />
                          <StatPill label="Batches" value={overview.timelineStatus?.counts.analysis_batches} />
                        </div>
                        <div className="rounded-lg border border-slate-200 p-3 text-xs text-slate-600">
                          <div>running: {String(overview.timelineStatus?.running ?? false)}</div>
                          <div>configured: {String(overview.timelineStatus?.configured ?? false)}</div>
                          <div>last analysis: {formatTime(overview.timelineStatus?.last_analysis_at)}</div>
                        </div>
                        <div className="max-h-52 space-y-2 overflow-y-auto">
                          {overview.timeline?.entries.length ? (
                            overview.timeline.entries.map((entry) => (
                              <div key={entry.id} className="rounded-lg border border-slate-200 p-3">
                                <div className="flex items-center justify-between gap-3">
                                  <div className="text-sm font-medium">{entry.title}</div>
                                  <Badge variant="muted">{entry.category}</Badge>
                                </div>
                                <div className="mt-1 text-xs text-slate-500">
                                  {formatTime(entry.start_at)} - {formatTime(entry.end_at)}
                                </div>
                                <div className="mt-2 text-sm text-slate-700">{entry.summary}</div>
                              </div>
                            ))
                          ) : (
                            <div className="rounded-lg border border-dashed border-slate-200 p-3 text-sm text-slate-500">
                              timeline_entries 表里今天还没有数据。
                            </div>
                          )}
                        </div>
                      </CardContent>
                    </Card>
                  </div>
                </div>
              ) : activeCenterTab === "camera" ? (
                <div className="grid gap-4 xl:grid-cols-[minmax(0,1.2fr)_360px]">
                  <div className="space-y-4">
                    <div className="grid gap-3 md:grid-cols-4">
                      <StatPill label="Camera Status" value={cameraDebug?.camera_status.ready ? "ready" : "offline"} />
                      <StatPill label="Recent Captures" value={cameraDebug?.recent_captures.length ?? 0} />
                      <StatPill label="Timeline Batches" value={cameraDebug?.timeline_status.counts.batches} />
                      <StatPill label="Timeline Entries" value={cameraDebug?.timeline_status.counts.entries} />
                    </div>

                    <div className="flex flex-wrap items-center gap-2 rounded-lg border border-slate-200 bg-slate-50 p-3">
                      <Button
                        variant={livePreviewEnabled ? "outline" : "default"}
                        onClick={() => setLivePreviewEnabled((current) => !current)}
                      >
                        <Camera className="mr-2 h-4 w-4" />
                        {livePreviewEnabled ? "停止实时画面" : "开启实时画面"}
                      </Button>
                      <Button variant="outline" onClick={() => void handleManualCameraCapture()}>
                        <Image className="mr-2 h-4 w-4" />
                        手动拍一张
                      </Button>
                      <Button variant="outline" onClick={() => void loadOverview()}>
                        <RefreshCw className="mr-2 h-4 w-4" />
                        刷新数据
                      </Button>
                      <div className="text-xs text-slate-500">
                        {cameraActionStatus || livePreviewError || cameraDebug?.camera_status.last_error || cameraDebug?.camera_status.device_path}
                      </div>
                    </div>

                    <div className="overflow-hidden rounded-2xl border border-slate-200 bg-slate-950">
                      <div className="flex items-center justify-between border-b border-slate-800 px-4 py-3 text-xs text-slate-300">
                        <span>Live Preview</span>
                        <span>{formatTime(livePreviewCapturedAt ?? cameraDebug?.recent_captures[0]?.captured_at)}</span>
                      </div>
                      <div className="relative aspect-[16/10] bg-[radial-gradient(circle_at_top,#1e293b,transparent_58%),linear-gradient(180deg,#020617,#0f172a)]">
                        {previewImageUrl ? (
                          <img
                            src={previewImageUrl}
                            alt="camera preview"
                            className="h-full w-full object-cover"
                          />
                        ) : (
                          <div className="flex h-full items-center justify-center px-6 text-center text-sm text-slate-400">
                            当前没有可显示的画面。相机未就绪时，这里会显示错误而不是空白成功态。
                          </div>
                        )}
                        <div className="absolute bottom-3 left-3 rounded-full bg-black/50 px-3 py-1 text-[11px] text-white backdrop-blur">
                          {cameraDebug?.camera_status.ready ? "camera ready" : cameraDebug?.camera_status.last_error || "camera not ready"}
                        </div>
                      </div>
                    </div>

                    <div className="space-y-3">
                      <div className="flex items-center gap-2">
                        <Image className="h-4 w-4 text-slate-500" />
                        <div className="text-sm font-semibold text-slate-900">最近十张照片与 AI 内容</div>
                      </div>
                      <div className="grid gap-4 md:grid-cols-2">
                        {cameraDebug?.recent_captures.length ? (
                          cameraDebug.recent_captures.map((capture) => (
                            <div key={capture.id} className="overflow-hidden rounded-xl border border-slate-200 bg-white">
                              <img src={capture.image_url} alt={`capture-${capture.id}`} className="aspect-[4/3] w-full object-cover" />
                              <div className="space-y-3 p-4">
                                <div className="flex items-start justify-between gap-3">
                                  <div>
                                    <div className="text-sm font-semibold text-slate-950">
                                      Capture #{capture.id}
                                    </div>
                                    <div className="mt-1 text-xs text-slate-500">
                                      {formatTime(capture.captured_at)}
                                    </div>
                                  </div>
                                  <Badge variant="muted">{capture.source_type}</Badge>
                                </div>
                                <div className="grid gap-2 text-xs text-slate-600 md:grid-cols-2">
                                  <div>{capture.width ?? "?"} x {capture.height ?? "?"}</div>
                                  <div>batch: {capture.batch?.id ?? "n/a"}</div>
                                </div>
                                <div className="space-y-2">
                                  <div className="text-xs font-semibold uppercase tracking-[0.12em] text-slate-500">
                                    AI Observations
                                  </div>
                                  {capture.observations.length ? (
                                    capture.observations.slice(0, 3).map((item) => (
                                      <div key={item.id} className="rounded-lg border border-emerald-100 bg-emerald-50/60 p-3">
                                        <div className="text-sm font-medium text-slate-900">{item.summary}</div>
                                        <div className="mt-1 text-xs text-slate-500">
                                          {formatTime(item.start_at)} - {formatTime(item.end_at)}
                                        </div>
                                        <div className="mt-2 text-sm text-slate-700">{item.detail}</div>
                                      </div>
                                    ))
                                  ) : (
                                    <div className="rounded-lg border border-dashed border-slate-200 p-3 text-sm text-slate-500">
                                      这张图还没有关联 observation。
                                    </div>
                                  )}
                                </div>
                                <div className="space-y-2">
                                  <div className="text-xs font-semibold uppercase tracking-[0.12em] text-slate-500">
                                    Dashboard Entries
                                  </div>
                                  {capture.timeline_entries.length ? (
                                    capture.timeline_entries.slice(0, 2).map((entry) => (
                                      <div key={entry.id} className="rounded-lg border border-slate-200 p-3">
                                        <div className="flex items-center justify-between gap-3">
                                          <div className="text-sm font-medium text-slate-900">{entry.title}</div>
                                          <Badge variant="muted">{entry.category}</Badge>
                                        </div>
                                        <div className="mt-2 text-sm text-slate-700">{entry.summary}</div>
                                      </div>
                                    ))
                                  ) : (
                                    <div className="rounded-lg border border-dashed border-slate-200 p-3 text-sm text-slate-500">
                                      还没有进入最终 dashboard。
                                    </div>
                                  )}
                                </div>
                              </div>
                            </div>
                          ))
                        ) : (
                          <div className="rounded-xl border border-dashed border-slate-200 p-6 text-sm text-slate-500 md:col-span-2">
                            还没有 camera captures。先用手动拍照，或者确认 scheduler 已在真机上采样。
                          </div>
                        )}
                      </div>
                    </div>
                  </div>

                  <div className="space-y-4">
                    <Card className="border-slate-200 shadow-none">
                      <CardHeader>
                        <CardTitle className="flex items-center gap-2">
                          <LayoutDashboard className="h-4 w-4" />
                          Final Dashboard
                        </CardTitle>
                      </CardHeader>
                      <CardContent className="space-y-3">
                        <div className="grid gap-2 md:grid-cols-3">
                          <StatPill label="Messages" value={cameraDebug?.dashboard.counts.messages} />
                          <StatPill label="Tool Calls" value={cameraDebug?.dashboard.counts.tool_calls} />
                          <StatPill label="Job Runs" value={cameraDebug?.dashboard.counts.job_runs} />
                        </div>
                        <div className="max-h-72 space-y-2 overflow-y-auto">
                          {cameraDebug?.dashboard.timeline.length ? (
                            cameraDebug.dashboard.timeline.map((item, index) => (
                              <div key={`${item.created_at}-${index}`} className="rounded-lg border border-slate-200 p-3">
                                <div className="flex items-center justify-between gap-3">
                                  <div className="text-sm font-medium">{item.title}</div>
                                  <Badge variant="muted">{item.type}</Badge>
                                </div>
                                <div className="mt-1 text-xs text-slate-500">{formatTime(item.created_at)}</div>
                                <div className="mt-2 text-sm text-slate-700">{item.summary}</div>
                              </div>
                            ))
                          ) : (
                            <div className="text-sm text-slate-500">dashboard 里还没有 timeline 结果。</div>
                          )}
                        </div>
                      </CardContent>
                    </Card>

                    <Card className="border-slate-200 shadow-none">
                      <CardHeader>
                        <CardTitle className="flex items-center gap-2">
                          <ScrollText className="h-4 w-4" />
                          AI Logs
                        </CardTitle>
                      </CardHeader>
                      <CardContent className="space-y-3">
                        <div className="rounded-lg border border-slate-200 p-3 text-xs text-slate-600">
                          <div>configured: {String(cameraDebug?.timeline_status.configured ?? false)}</div>
                          <div>running: {String(cameraDebug?.timeline_status.running ?? false)}</div>
                          <div>last capture: {formatTime(cameraDebug?.timeline_status.last_capture_at)}</div>
                          <div>last analysis: {formatTime(cameraDebug?.timeline_status.last_analysis_at)}</div>
                          <div>last error: {cameraDebug?.timeline_status.last_error || "n/a"}</div>
                        </div>
                        <div className="max-h-[720px] space-y-3 overflow-y-auto">
                          {cameraDebug?.ai_logs.length ? (
                            cameraDebug.ai_logs.map((log, index) => (
                              <div key={`${log.kind}-${log.created_at ?? index}`} className="rounded-lg border border-slate-200 p-3">
                                <div className="flex items-center justify-between gap-3">
                                  <div>
                                    <div className="text-sm font-medium text-slate-950">{log.title}</div>
                                    <div className="mt-1 text-xs text-slate-500">{formatTime(log.created_at)}</div>
                                  </div>
                                  <div className="flex items-center gap-2">
                                    <Badge variant="muted">{log.kind}</Badge>
                                    <Badge variant={log.status === "completed" ? "success" : log.status === "captured" ? "success" : "warning"}>
                                      {log.status}
                                    </Badge>
                                  </div>
                                </div>
                                <div className="mt-2 text-sm text-slate-700">{log.detail}</div>
                                <pre className="mt-3 overflow-x-auto rounded bg-slate-950 p-2 text-[11px] text-slate-50">
                                  {pretty(log.payload)}
                                </pre>
                              </div>
                            ))
                          ) : (
                            <div className="text-sm text-slate-500">还没有 AI logs。</div>
                          )}
                        </div>
                      </CardContent>
                    </Card>
                  </div>
                </div>
              ) : (
                <div className="grid gap-4 xl:grid-cols-[minmax(0,1.15fr)_360px]">
                  <div className="space-y-4">
                    <div className="grid gap-3 md:grid-cols-4">
                      <StatPill label="Backend" value={currentPrinterStatus?.backend ?? "n/a"} />
                      <StatPill
                        label="Ready"
                        value={currentPrinterStatus?.ready ? "ready" : "offline"}
                      />
                      <StatPill
                        label="Dependencies"
                        value={
                          currentPrinterStatus?.dependencies_ready === false ? "missing" : "ok"
                        }
                      />
                      <StatPill
                        label="Print Logs"
                        value={
                          currentPrinterStatus?.print_log_count ?? overview.printLogs.length ?? 0
                        }
                      />
                    </div>

                    <Card className="border-slate-200 shadow-none">
                      <CardHeader>
                        <CardTitle className="flex items-center gap-2">
                          <Printer className="h-4 w-4" />
                          Text Print Debug
                        </CardTitle>
                      </CardHeader>
                      <CardContent className="space-y-4">
                        <form className="space-y-3" onSubmit={(event) => void handlePrinterSubmit(event)}>
                          <Textarea
                            value={printerInput}
                            onChange={(event) => setPrinterInput(event.target.value)}
                            placeholder="输入要直接发给真实打印机的文字。支持中英文和换行。"
                            className="min-h-40"
                          />
                          <div className="flex flex-wrap items-center justify-between gap-3">
                            <div className="text-xs text-slate-500">
                              {printerActionStatus || "这里会直接调用 /api/device/printer/print-text。"}
                            </div>
                            <div className="flex flex-wrap gap-2">
                              <Button
                                type="button"
                                variant="outline"
                                onClick={() => void handlePrinterRefresh()}
                              >
                                <RefreshCw className="mr-2 h-4 w-4" />
                                刷新状态
                              </Button>
                              <Button type="submit" disabled={printing || !printerInput.trim()}>
                                {printing ? (
                                  <LoaderCircle className="mr-2 h-4 w-4 animate-spin" />
                                ) : (
                                  <Send className="mr-2 h-4 w-4" />
                                )}
                                {printing ? "打印中" : "打印文本"}
                              </Button>
                            </div>
                          </div>
                        </form>

                        <div className="rounded-xl border border-slate-200 bg-slate-50 p-4">
                          <div className="flex flex-wrap items-center gap-2">
                            <Badge variant={currentPrinterStatus?.ready ? "success" : "warning"}>
                              {currentPrinterStatus?.ready ? "ready" : "not ready"}
                            </Badge>
                            <Badge variant="muted">
                              {currentPrinterStatus?.backend || "unknown backend"}
                            </Badge>
                            {typeof currentPrinterStatus?.wired === "boolean" ? (
                              <Badge variant={currentPrinterStatus.wired ? "success" : "warning"}>
                                {currentPrinterStatus.wired ? "wired" : "mock"}
                              </Badge>
                            ) : null}
                          </div>
                          <div className="mt-3 grid gap-2 text-sm text-slate-700 md:grid-cols-2">
                            <div>port: {currentPrinterStatus?.port || "n/a"}</div>
                            <div>baud: {currentPrinterStatus?.baud ?? "n/a"}</div>
                            <div>width: {currentPrinterStatus?.width ?? "n/a"}</div>
                            <div>feed lines: {currentPrinterStatus?.feed_lines ?? "n/a"}</div>
                            <div>font size: {currentPrinterStatus?.font_size ?? "n/a"}</div>
                            <div>status: {currentPrinterStatus?.status || "n/a"}</div>
                          </div>
                          <div className="mt-3 text-sm text-slate-700">
                            {currentPrinterStatus?.detail || "还没有拿到打印机状态详情。"}
                          </div>
                          {currentPrinterStatus?.last_error ? (
                            <div className="mt-3 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">
                              {currentPrinterStatus.last_error}
                            </div>
                          ) : null}
                          {currentPrinterStatus?.issues?.length ? (
                            <div className="mt-3 flex flex-wrap gap-2">
                              {currentPrinterStatus.issues.map((issue) => (
                                <Badge key={issue} variant="warning">
                                  {issue}
                                </Badge>
                              ))}
                            </div>
                          ) : null}
                        </div>
                      </CardContent>
                    </Card>

                    <Card className="border-slate-200 shadow-none">
                      <CardHeader>
                        <CardTitle className="flex items-center gap-2">
                          <ScrollText className="h-4 w-4" />
                          Recent Print Logs
                        </CardTitle>
                      </CardHeader>
                      <CardContent className="max-h-[640px] space-y-3 overflow-y-auto">
                        {overview.printLogs.length ? (
                          overview.printLogs.map((item) => (
                            <div key={item.id} className="rounded-xl border border-slate-200 bg-white p-4">
                              <div className="flex items-start justify-between gap-3">
                                <div>
                                  <div className="text-sm font-semibold text-slate-950">
                                    Log #{item.id}
                                  </div>
                                  <div className="mt-1 text-xs text-slate-500">
                                    {formatTime(item.created_at)} {"->"} {formatTime(item.finished_at)}
                                  </div>
                                </div>
                                <div className="flex items-center gap-2">
                                  <Badge variant="muted">{item.backend}</Badge>
                                  <Badge
                                    variant={item.status === "completed" ? "success" : "danger"}
                                  >
                                    {item.status}
                                  </Badge>
                                </div>
                              </div>
                              <div className="mt-3 whitespace-pre-wrap rounded-lg border border-slate-200 bg-slate-50 p-3 text-sm text-slate-900">
                                {item.content}
                              </div>
                              {item.detail ? (
                                <div className="mt-3 text-sm text-slate-700">{item.detail}</div>
                              ) : null}
                              {item.error_message ? (
                                <div className="mt-3 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">
                                  {item.error_message}
                                </div>
                              ) : null}
                            </div>
                          ))
                        ) : (
                          <div className="rounded-lg border border-dashed border-slate-200 p-4 text-sm text-slate-500">
                            还没有 print_logs。先在上面的文本框里打一条试试。
                          </div>
                        )}
                      </CardContent>
                    </Card>
                  </div>

                  <div className="space-y-4">
                    <Card className="border-slate-200 shadow-none">
                      <CardHeader>
                        <CardTitle className="flex items-center gap-2">
                          <ListChecks className="h-4 w-4" />
                          Printer Snapshot
                        </CardTitle>
                      </CardHeader>
                      <CardContent className="space-y-3">
                        <div className="grid gap-2 md:grid-cols-2">
                          <StatPill label="Port" value={currentPrinterStatus?.port ?? "n/a"} />
                          <StatPill label="Baud" value={currentPrinterStatus?.baud ?? "n/a"} />
                          <StatPill label="Width" value={currentPrinterStatus?.width ?? "n/a"} />
                          <StatPill
                            label="Decoded Status"
                            value={
                              currentPrinterStatus?.status_decoded
                                ? Object.keys(currentPrinterStatus.status_decoded).length
                                : 0
                            }
                          />
                        </div>
                        <pre className="overflow-x-auto rounded bg-slate-950 p-3 text-[11px] text-slate-50">
                          {pretty(currentPrinterStatus)}
                        </pre>
                      </CardContent>
                    </Card>
                  </div>
                </div>
              )}
            </CardContent>
          </Card>
        </div>

        <div className="grid h-[calc(100vh-2rem)] gap-4 overflow-hidden">
          <Card className="overflow-hidden">
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <TerminalSquare className="h-4 w-4" />
                Tool Trace
              </CardTitle>
            </CardHeader>
            <CardContent className="max-h-64 space-y-3 overflow-y-auto">
              {overview.toolCalls.length ? (
                overview.toolCalls.map((tool) => (
                  <div key={`${tool.id ?? tool.name}-${tool.created_at ?? ""}`} className="rounded-lg border border-slate-200 p-3">
                    <div className="flex items-center justify-between gap-3">
                      <div className="text-sm font-medium">{tool.name}</div>
                      <Badge variant={tool.status === "completed" ? "success" : "danger"}>
                        {tool.status}
                      </Badge>
                    </div>
                    <div className="mt-2 text-xs text-slate-500">{formatTime(tool.created_at)}</div>
                    <pre className="mt-2 overflow-x-auto rounded bg-slate-950 p-2 text-[11px] text-slate-50">
                      {pretty({ arguments: tool.arguments, result: tool.result })}
                    </pre>
                  </div>
                ))
              ) : (
                <div className="text-sm text-slate-500">数据库里还没有 tool trace。</div>
              )}
            </CardContent>
          </Card>

          <Card className="overflow-hidden">
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <ListChecks className="h-4 w-4" />
                Cron
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-4 overflow-y-auto">
              <form className="space-y-3" onSubmit={(event) => void handleCronSubmit(event)}>
                <Input
                  value={cronForm.name}
                  onChange={(event) => setCronForm((current) => ({ ...current, name: event.target.value }))}
                  placeholder="任务名称"
                />
                <select
                  value={cronForm.schedule_type}
                  onChange={(event) =>
                    setCronForm((current) => ({ ...current, schedule_type: event.target.value as CronJob["schedule_type"] }))
                  }
                  className="flex h-9 w-full rounded-md border border-slate-200 bg-white px-3 text-sm outline-none"
                >
                  <option value="interval">interval</option>
                  <option value="cron">cron</option>
                  <option value="once">once</option>
                </select>
                <Input
                  value={cronForm.schedule_expr}
                  onChange={(event) => setCronForm((current) => ({ ...current, schedule_expr: event.target.value }))}
                  placeholder="15m / */30 * * * * / 2026-04-09T18:00:00+08:00"
                />
                <Textarea
                  value={cronForm.prompt}
                  onChange={(event) => setCronForm((current) => ({ ...current, prompt: event.target.value }))}
                  placeholder="执行时发给 agent 的 prompt"
                  className="min-h-20"
                />
                <Button type="submit" className="w-full">
                  创建真实 cron job
                </Button>
              </form>

              <div className="space-y-3">
                {overview.cronJobs.map((job) => (
                  <div key={job.id} className="rounded-lg border border-slate-200 p-3">
                    <div className="flex items-start justify-between gap-3">
                      <div>
                        <div className="text-sm font-medium">{job.name}</div>
                        <div className="mt-1 text-xs text-slate-500">
                          {job.schedule_type} · {job.schedule_expr}
                        </div>
                      </div>
                      <Badge variant={job.enabled ? "success" : "warning"}>
                        {job.enabled ? "enabled" : "disabled"}
                      </Badge>
                    </div>
                    <div className="mt-2 text-sm text-slate-700">{job.prompt}</div>
                    <div className="mt-2 text-xs text-slate-500">
                      next: {formatTime(job.next_run_at)} | last: {formatTime(job.last_run_at)}
                    </div>
                    <div className="mt-3 flex flex-wrap gap-2">
                      <Button variant="outline" onClick={() => void triggerCron(job.id)}>
                        trigger
                      </Button>
                      <Button variant="outline" onClick={() => void toggleCron(job)}>
                        {job.enabled ? "disable" : "enable"}
                      </Button>
                      <Button variant="destructive" onClick={() => void deleteCron(job.id)}>
                        delete
                      </Button>
                    </div>
                  </div>
                ))}
              </div>
            </CardContent>
          </Card>

          <Card className="overflow-hidden">
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <Database className="h-4 w-4" />
                Runtime / Event Stream
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-3 overflow-y-auto">
              <pre className="overflow-x-auto rounded-lg bg-slate-950 p-3 text-[11px] text-slate-50">
                {pretty(overview.status)}
              </pre>
              <div className="max-h-56 space-y-2 overflow-y-auto">
                {events.map((event, index) => (
                  <pre key={`${event.type}-${index}`} className="overflow-x-auto rounded-lg bg-slate-50 p-2 text-[11px] text-slate-700">
                    {pretty(event)}
                  </pre>
                ))}
              </div>
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  );
}
