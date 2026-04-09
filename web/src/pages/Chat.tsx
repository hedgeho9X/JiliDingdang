import { useEffect, useRef, useState } from 'react'
import MarkdownMessage from '../components/MarkdownMessage'
import { getSessionMessages, getSessions, streamChat } from '../api'
import type { MessageRecord, SessionSummary, ToolTrace } from '../api'

const SUGGESTIONS = ['今天发生了什么？', '帮我打印一张鼓励卡片', '提醒我今晚 11 点睡觉']

function formatJson(value: unknown) {
  return JSON.stringify(value ?? {}, null, 2)
}

function formatTime(timestamp: string) {
  return new Date(timestamp).toLocaleTimeString('zh-CN', {
    hour: '2-digit',
    minute: '2-digit',
  })
}

function shortSessionTitle(session: SessionSummary) {
  return session.title.replace(/^\[cron\]\s*/i, '').slice(0, 16) || session.id.slice(0, 8)
}

function sessionPreview(session: SessionSummary) {
  const text = (session.last_message || '').replace(/\s+/g, ' ').trim()
  return text || '点开继续这一轮对话'
}

function formatSessionTime(timestamp: string) {
  return new Date(timestamp).toLocaleTimeString('zh-CN', {
    hour: '2-digit',
    minute: '2-digit',
  })
}

function isVisibleChatSession(session: SessionSummary) {
  return !session.title.startsWith('[cron]')
}

export default function ChatPage({ presetInput = '' }: { presetInput?: string }) {
  const [sessions, setSessions] = useState<SessionSummary[]>([])
  const [currentSession, setCurrentSession] = useState<string | undefined>()
  const [messages, setMessages] = useState<MessageRecord[]>([])
  const [input, setInput] = useState('')
  const [sending, setSending] = useState(false)
  const [expandedTools, setExpandedTools] = useState<Set<string>>(new Set())
  const bottomRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    refreshSessions()
  }, [])

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, sending])

  useEffect(() => {
    if (presetInput) {
      setInput(presetInput)
    }
  }, [presetInput])

  async function refreshSessions(preferredSessionId?: string) {
    try {
      const data = (await getSessions()).filter(isVisibleChatSession)
      setSessions(data)
      const targetSession = preferredSessionId ?? currentSession
      if (targetSession && data.some((item) => item.id === targetSession)) {
        return
      }
      if (!targetSession && data.length > 0) {
        void loadSession(data[0].id)
      }
    } catch {}
  }

  async function loadSession(id: string) {
    setCurrentSession(id)
    try {
      const data = await getSessionMessages(id)
      setMessages(data.messages ?? [])
    } catch {}
  }

  async function handleSend() {
    if (!input.trim() || sending) return
    const text = input.trim()
    const userTempId = Date.now()
    const assistantTempId = userTempId + 1
    let streamedContent = ''
    let streamedSessionId = currentSession

    setInput('')
    setSending(true)
    setMessages((prev) => [
      ...prev,
      {
        id: userTempId,
        session_id: currentSession ?? 'draft',
        role: 'user',
        content: text,
        created_at: new Date().toISOString(),
        tool_calls: [],
      },
      {
        id: assistantTempId,
        session_id: currentSession ?? 'draft',
        role: 'assistant',
        content: '',
        created_at: new Date().toISOString(),
        tool_calls: [],
      },
    ])

    try {
      await streamChat(text, currentSession, {
        onSession(payload) {
          streamedSessionId = payload.session_id
          setCurrentSession(payload.session_id)
        },
        onDelta(delta) {
          streamedContent += delta
          setMessages((prev) =>
            prev.map((message) =>
              message.id === assistantTempId
                ? {
                    ...message,
                    session_id: streamedSessionId ?? message.session_id,
                    content: streamedContent,
                  }
                : message,
            ),
          )
        },
        onTool(event) {
          setMessages((prev) =>
            prev.map((message) => {
              if (message.id !== assistantTempId) return message
              const currentTools = [...message.tool_calls]
              const toolKey = event.tool_call_id ?? `${event.name}:${currentTools.length}`
              const existingIndex = currentTools.findIndex(
                (tool, index) => `${tool.id ?? tool.name}:${index}` === toolKey || tool.name === event.name,
              )
              if (event.phase === 'start') {
                if (existingIndex >= 0) return message
                currentTools.push({
                  id: undefined,
                  name: event.name,
                  arguments: event.arguments ?? {},
                  result: {},
                  status: 'running',
                  created_at: event.created_at,
                })
              } else if (existingIndex >= 0) {
                currentTools[existingIndex] = {
                  ...currentTools[existingIndex],
                  arguments: event.arguments ?? currentTools[existingIndex].arguments,
                  result: event.result ?? currentTools[existingIndex].result,
                  status: event.status ?? 'completed',
                  finished_at: event.finished_at,
                }
              } else {
                currentTools.push({
                  id: undefined,
                  name: event.name,
                  arguments: event.arguments ?? {},
                  result: event.result ?? {},
                  status: event.status ?? 'completed',
                  created_at: event.created_at,
                  finished_at: event.finished_at,
                })
              }
              return {
                ...message,
                tool_calls: currentTools,
              }
            }),
          )
        },
        onDone(payload) {
          streamedSessionId = payload.session_id
          setCurrentSession(payload.session_id)
          setMessages((prev) =>
            prev.map((message) =>
              message.id === assistantTempId
                ? {
                    ...message,
                    id: payload.assistant_message_id,
                    session_id: payload.session_id,
                    content: payload.assistant_message,
                    tool_calls: payload.tool_calls,
                    created_at: new Date().toISOString(),
                  }
                : message.id === userTempId
                  ? {
                      ...message,
                      id: payload.user_message_id,
                      session_id: payload.session_id,
                    }
                  : message,
            ),
          )
        },
        onError(message) {
          setMessages((prev) =>
            prev.map((item) =>
              item.id === assistantTempId
                ? {
                    ...item,
                    content: item.content || message,
                  }
                : item,
            ),
          )
        },
      })
      await refreshSessions(streamedSessionId)
    } catch (error) {
      setMessages((prev) =>
        prev.map((message) =>
          message.id === assistantTempId
            ? {
                ...message,
                content: error instanceof Error ? error.message : '聊天失败，请稍后再试。',
              }
            : message,
        ),
      )
    } finally {
      setSending(false)
    }
  }

  function toggleTool(key: string) {
    setExpandedTools((prev) => {
      const next = new Set(prev)
      if (next.has(key)) {
        next.delete(key)
      } else {
        next.add(key)
      }
      return next
    })
  }

  return (
    <div className="page-stack page-stack-chat pb-0">
      <section className="paper-card relative p-5">
        <div className="tape left-[18px] top-[-10px] -rotate-[10deg]" />
        <div className="section-head">
          <h2 className="section-title">面包店聊天</h2>
          <p className="section-subtitle">streaming replies, no cron noise</p>
        </div>
        <p className="body-copy">
          这里只有真实聊天会话。cron 自动执行的会话不会混进来，tool 调用也能直接展开看输入输出。
        </p>
      </section>

      <section className="session-rail">
        <button
          type="button"
          onClick={() => {
            setCurrentSession(undefined)
            setMessages([])
          }}
          className={`session-card new-session-card ${!currentSession ? 'active' : ''}`}
        >
          <span className="session-card-kicker">Fresh Start</span>
          <span className="session-card-title">新对话</span>
          <span className="session-card-copy">开一轮新的面包店聊天</span>
        </button>
        {sessions.map((session) => (
          <button
            key={session.id}
            type="button"
            onClick={() => loadSession(session.id)}
            className={`session-card ${currentSession === session.id ? 'active yellow' : ''}`}
          >
            <span className="session-card-kicker">{formatSessionTime(session.updated_at)}</span>
            <span className="session-card-title">{shortSessionTitle(session)}</span>
            <span className="session-card-copy">{sessionPreview(session)}</span>
          </button>
        ))}
      </section>

      <section className="chat-board">
        {messages.length === 0 && (
          <div className="empty-paper">
            <div className="empty-icon">🍞</div>
            <p className="empty-title">还没有开始聊天</p>
            <p className="empty-copy">你可以问今天发生了什么，或者让它去打印、提醒、读设备状态。</p>
          </div>
        )}

        {messages.map((message) => (
          <div key={`${message.role}-${message.id}`} className={`chat-row ${message.role === 'user' ? 'user' : 'assistant'}`}>
            {message.role === 'assistant' && (
              <div className="chat-meta left">
                bread bot · {formatTime(message.created_at)}
              </div>
            )}

            <article className={message.role === 'user' ? 'user-bubble' : 'assistant-bubble'}>
              {message.role === 'assistant' ? (
                <MarkdownMessage content={message.content || (message.tool_calls.length > 0 ? '正在调用工具...' : sending ? '正在出炉...' : '')} />
              ) : (
                <div className="markdown-body">{message.content}</div>
              )}
            </article>

            {message.role === 'assistant' && message.tool_calls.length > 0 && (
              <div className="tool-stack">
                {message.tool_calls.map((tool, index) => {
                  const toolKey = `${message.id}:${index}`
                  const expanded = expandedTools.has(toolKey)
                  return (
                    <article key={toolKey} className="tool-card">
                      <button type="button" onClick={() => toggleTool(toolKey)} className="tool-card-head">
                        <div>
                          <p className="tool-name">{tool.name}</p>
                                    <p className="tool-status">{tool.status === 'running' ? 'running' : tool.status}</p>
                        </div>
                        <span className="tool-toggle">{expanded ? '收起' : '展开'}</span>
                      </button>
                      <p className="tool-summary">
                        输入 {Object.keys(tool.arguments ?? {}).length} 项，输出 {Object.keys(tool.result ?? {}).length} 项
                      </p>
                      {expanded && <ToolTraceDetail tool={tool} />}
                    </article>
                  )
                })}
              </div>
            )}

            {message.role === 'user' && <div className="chat-meta right">{formatTime(message.created_at)}</div>}
          </div>
        ))}

        {messages.length === 0 && (
          <div className="chip-grid mt-2">
            {SUGGESTIONS.map((suggestion, index) => (
              <button
                key={suggestion}
                type="button"
                onClick={() => setInput(suggestion)}
                className={`recipe-chip recipe-tilt-${(index % 4) + 1}`}
              >
                {suggestion}
              </button>
            ))}
          </div>
        )}

        <div ref={bottomRef} />
      </section>

      <section className="chat-input-dock">
        <div className="chat-input-shell">
          <textarea
            value={input}
            onChange={(event) => setInput(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === 'Enter' && !event.shiftKey) {
                event.preventDefault()
                void handleSend()
              }
            }}
            placeholder="跟叽里咕噜说点什么..."
            rows={1}
            className="chat-textarea"
          />
          <button type="button" onClick={() => void handleSend()} disabled={!input.trim() || sending} className="send-button">
            发送
          </button>
        </div>
      </section>
    </div>
  )
}

function ToolTraceDetail({ tool }: { tool: ToolTrace }) {
  return (
    <div className="tool-detail-grid">
      <div>
        <p className="tool-detail-label">arguments</p>
        <pre className="tool-json">{formatJson(tool.arguments)}</pre>
      </div>
      <div>
        <p className="tool-detail-label">result</p>
        <pre className="tool-json">{formatJson(tool.result)}</pre>
      </div>
    </div>
  )
}
