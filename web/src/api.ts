const BASE = ''

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${BASE}${path}`, {
    headers: {
      'Content-Type': 'application/json',
      ...(init?.headers ?? {}),
    },
    ...init,
  })

  if (!response.ok) {
    const text = await response.text()
    throw new Error(text || response.statusText)
  }

  return response.json() as Promise<T>
}

export interface DashboardItem {
  type: string
  title: string
  summary: string
  created_at: string
}

export interface DashboardResponse {
  today: string
  counts: {
    messages: number
    tool_calls: number
    job_runs: number
  }
  recent_activity: DashboardItem[]
  timeline: DashboardItem[]
}

export interface ObservationRecord {
  id: number
  batch_id: number
  start_at: string
  end_at: string
  summary: string
  detail: string
  confidence?: number | null
  raw_json?: Record<string, unknown>
  created_at: string
}

export interface TimelineEntryRecord {
  id: number
  start_at: string
  end_at: string
  title: string
  summary: string
  category: string
  confidence?: number | null
  source_window_start_at: string
  source_window_end_at: string
  is_deleted: boolean
  superseded_by_run_id?: number | null
  created_at: string
}

export interface TimelineCapturePreview {
  id: number
  captured_at: string
  image_url: string
  source_type: string
  width?: number | null
  height?: number | null
  source_meta: Record<string, unknown>
}

export interface TimelineFeedEntry {
  entry: TimelineEntryRecord
  observations: ObservationRecord[]
  captures: TimelineCapturePreview[]
}

export interface TimelineFeedResponse {
  date: string
  counts: {
    entries?: number
    observations?: number
    batches?: number
    captures?: number
  }
  entries: TimelineFeedEntry[]
  recent_captures: TimelineCapturePreview[]
  status: {
    running: boolean
    configured: boolean
    provider?: string | null
    observation_model?: string | null
    text_model?: string | null
    last_capture_at?: string | null
    last_batch_at?: string | null
    last_analysis_at?: string | null
    last_recompute_at?: string | null
    last_error?: string | null
    counts: Record<string, number>
  }
}

export interface StatusResponse {
  runtime: {
    mode: string
    provider: string
    cwd: string
    shell_timeout_seconds: number
    hermes_configured: boolean
    hermes_model: string
    hermes_provider: string
    hermes_base_url: string
    hermes_api_mode: string
    reason: string
  }
  scheduler: {
    running: boolean
    poll_seconds: number
    job_count: number
  }
  storage: {
    path: string
    sessions: number
    messages: number
    tool_calls: number
    runtime_messages: number
  }
  devices: {
    printer: {
      wired: boolean
      status: string
      detail: string
      backend: string
      print_log_count: number
      ready?: boolean | null
      port?: string | null
    }
    camera: {
      wired: boolean
      status: string
      detail: string
      enabled?: boolean
      running?: boolean
      ready?: boolean
      device_index?: number
      device_path?: string
      last_error?: string | null
    }
    timeline: {
      status: string
      configured: boolean
      last_capture_at?: string | null
      last_analysis_at?: string | null
      last_recompute_at?: string | null
      counts: Record<string, number>
    }
  }
}

export interface ToolTrace {
  id?: number
  name: string
  arguments: Record<string, unknown>
  status: 'running' | 'completed' | 'failed'
  result: Record<string, unknown>
  created_at?: string
  finished_at?: string
}

export interface ToolStreamEvent {
  phase: 'start' | 'complete'
  tool_call_id?: string
  name: string
  arguments: Record<string, unknown>
  result?: Record<string, unknown>
  status?: 'running' | 'completed' | 'failed'
  created_at?: string
  finished_at?: string
}

export interface SessionSummary {
  id: string
  title: string
  created_at: string
  updated_at: string
  message_count: number
  last_message?: string | null
}

export interface MessageRecord {
  id: number
  session_id: string
  role: 'user' | 'assistant'
  content: string
  created_at: string
  tool_calls: ToolTrace[]
}

export interface SessionMessagesResponse {
  session: SessionSummary
  messages: MessageRecord[]
}

export interface ChatResponse {
  session_id: string
  user_message_id: number
  assistant_message_id: number
  assistant_message: string
  tool_calls: ToolTrace[]
}

export interface ChatStreamSessionPayload {
  session_id: string
  user_message_id: number
}

export interface ChatStreamDonePayload {
  session_id: string
  user_message_id: number
  assistant_message_id: number
  assistant_message: string
  tool_calls: ToolTrace[]
  runtime?: Record<string, unknown>
}

export interface CronJobRecord {
  id: number
  name: string
  schedule_type: 'once' | 'interval' | 'cron'
  schedule_expr: string
  prompt: string
  enabled: boolean
  next_run_at?: string | null
  last_run_at?: string | null
  created_at: string
  updated_at: string
}

export interface CronJobCreateInput {
  name: string
  schedule_type: 'once' | 'interval' | 'cron'
  schedule_expr: string
  prompt: string
  enabled?: boolean
}

export interface CronJobUpdateInput {
  enabled?: boolean
  name?: string
  schedule_type?: 'once' | 'interval' | 'cron'
  schedule_expr?: string
  prompt?: string
}

export interface CronRunRecord {
  id: number
  job_id: number
  job_name: string
  trigger_source: string
  status: string
  output: string
  created_at: string
  session_id?: string | null
  user_message_id?: number | null
  assistant_message_id?: number | null
}

export interface CronRunDetail {
  run: CronRunRecord
  assistant_messages: MessageRecord[]
}

export interface StreamChatHandlers {
  onSession?: (payload: ChatStreamSessionPayload) => void
  onDelta?: (delta: string) => void
  onTool?: (payload: ToolStreamEvent) => void
  onDone?: (payload: ChatStreamDonePayload) => void
  onError?: (message: string) => void
}

export function getStatus() {
  return request<StatusResponse>('/api/status')
}

export function getDashboard() {
  return request<DashboardResponse>('/api/dashboard/today')
}

export function getSessions() {
  return request<SessionSummary[]>('/api/sessions')
}

export function getSessionMessages(sessionId: string) {
  return request<SessionMessagesResponse>(`/api/sessions/${sessionId}/messages`)
}

export function sendChat(message: string, sessionId?: string) {
  return request<ChatResponse>('/api/chat', {
    method: 'POST',
    body: JSON.stringify({ message, session_id: sessionId }),
  })
}

export async function streamChat(message: string, sessionId: string | undefined, handlers: StreamChatHandlers) {
  const response = await fetch(`${BASE}/api/chat/stream`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
    },
    body: JSON.stringify({ message, session_id: sessionId }),
  })

  if (!response.ok) {
    const text = await response.text()
    throw new Error(text || response.statusText)
  }

  if (!response.body) {
    throw new Error('Stream body unavailable')
  }

  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''

  function flushEvent(block: string) {
    const lines = block.split('\n').filter(Boolean)
    let event = 'message'
    const dataLines: string[] = []
    for (const line of lines) {
      if (line.startsWith('event:')) {
        event = line.slice(6).trim()
      } else if (line.startsWith('data:')) {
        dataLines.push(line.slice(5).trim())
      }
    }
    if (dataLines.length === 0) return
    const payload = JSON.parse(dataLines.join('\n'))
    if (event === 'session') handlers.onSession?.(payload as ChatStreamSessionPayload)
    if (event === 'delta') handlers.onDelta?.(String(payload.text ?? ''))
    if (event === 'tool') handlers.onTool?.(payload as ToolStreamEvent)
    if (event === 'done') handlers.onDone?.(payload as ChatStreamDonePayload)
    if (event === 'error') handlers.onError?.(String(payload.message ?? '流式传输失败'))
  }

  while (true) {
    const { done, value } = await reader.read()
    buffer += decoder.decode(value ?? new Uint8Array(), { stream: !done })

    let boundary = buffer.indexOf('\n\n')
    while (boundary >= 0) {
      const chunk = buffer.slice(0, boundary)
      buffer = buffer.slice(boundary + 2)
      flushEvent(chunk)
      boundary = buffer.indexOf('\n\n')
    }

    if (done) {
      if (buffer.trim()) {
        flushEvent(buffer)
      }
      break
    }
  }
}

export function getTimelineFeed(date?: string) {
  const query = date ? `?date=${encodeURIComponent(date)}` : ''
  return request<TimelineFeedResponse>(`/api/timeline/feed${query}`)
}

export function getCronJobs() {
  return request<CronJobRecord[]>('/api/cron/jobs')
}

export function createCronJob(data: CronJobCreateInput) {
  return request<CronJobRecord>('/api/cron/jobs', {
    method: 'POST',
    body: JSON.stringify(data),
  })
}

export function updateCronJob(id: number, data: CronJobUpdateInput) {
  return request<CronJobRecord>(`/api/cron/jobs/${id}`, {
    method: 'PUT',
    body: JSON.stringify(data),
  })
}

export async function deleteCronJob(id: number) {
  await request<{ deleted: boolean }>(`/api/cron/jobs/${id}`, {
    method: 'DELETE',
  })
}

export function triggerCronJob(id: number) {
  return request<Record<string, unknown>>(`/api/cron/jobs/${id}/trigger`, {
    method: 'POST',
  })
}

export function getCronRuns(jobId?: number, limit = 30) {
  const params = new URLSearchParams()
  params.set('limit', String(limit))
  if (jobId != null) params.set('job_id', String(jobId))
  return request<CronRunRecord[]>(`/api/cron/runs?${params.toString()}`)
}

export function getCronRunDetail(runId: number) {
  return request<CronRunDetail>(`/api/cron/runs/${runId}`)
}
