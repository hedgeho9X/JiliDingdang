import { useEffect, useRef, useState } from 'react'
import { getTimelineFeed } from '../api'
import type { TimelineCapturePreview, TimelineFeedResponse } from '../api'

const CATEGORY_LABEL: Record<string, string> = {
  work: '工作',
  focus: '专注',
  break: '休息',
  system: '系统',
}

function formatTime(timestamp: string) {
  return new Date(timestamp).toLocaleTimeString('zh-CN', {
    hour: '2-digit',
    minute: '2-digit',
  })
}

function formatSince(timestamp?: string | null) {
  if (!timestamp) return '等待中'
  const diff = Date.now() - new Date(timestamp).getTime()
  if (diff < 10000) return '刚刚'
  if (diff < 60000) return `${Math.max(1, Math.round(diff / 1000))} 秒前`
  if (diff < 3600000) return `${Math.max(1, Math.round(diff / 60000))} 分钟前`
  return formatTime(timestamp)
}

function liveSocketUrl() {
  const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
  return `${protocol}//${window.location.host}/ws/events`
}

export default function TimelinePage() {
  const [feed, setFeed] = useState<TimelineFeedResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [connected, setConnected] = useState(false)
  const [expandedEntryId, setExpandedEntryId] = useState<number | null>(null)
  const refreshTimer = useRef<number | null>(null)

  useEffect(() => {
    void loadFeed(true)

    const socket = new WebSocket(liveSocketUrl())
    socket.onopen = () => setConnected(true)
    socket.onclose = () => setConnected(false)
    socket.onerror = () => setConnected(false)
    socket.onmessage = (event) => {
      try {
        const payload = JSON.parse(event.data)
        const eventType = String(payload.type ?? '')
        if (!eventType.startsWith('timeline.')) return
        if (refreshTimer.current) {
          window.clearTimeout(refreshTimer.current)
        }
        refreshTimer.current = window.setTimeout(() => {
          void loadFeed(false)
        }, 400)
      } catch {}
    }

    return () => {
      socket.close()
      if (refreshTimer.current) {
        window.clearTimeout(refreshTimer.current)
      }
    }
  }, [])

  async function loadFeed(showLoading: boolean) {
    if (showLoading) setLoading(true)
    try {
      const data = await getTimelineFeed()
      setFeed(data)
    } catch {}
    if (showLoading) setLoading(false)
  }

  const entries = feed?.entries ?? []

  return (
    <div className="page-stack">
      <section className="paper-card relative p-5">
        <div className="tape left-[24px] top-[-12px] -rotate-[8deg]" />
        <div className="section-head">
          <div>
            <h2 className="section-title">实时时间线</h2>
            <p className="section-subtitle">5s capture · direct AI parsing · live feed</p>
          </div>
          <span className={`live-pill ${connected ? 'online' : ''}`}>{connected ? 'LIVE' : 'OFFLINE'}</span>
        </div>
        <p className="body-copy">
          时间线是独立流水线，不混进聊天上下文。这里直接看拍照节点、AI observations 和最终整理出来的活动条目。
        </p>
        <div className="pill-row mt-4">
          <span className="paper-pill">最近拍照 {formatSince(feed?.status.last_capture_at)}</span>
          <span className="paper-pill">entries {feed?.counts.entries ?? 0}</span>
          <span className="paper-pill">captures {feed?.counts.captures ?? 0}</span>
        </div>
      </section>

      {loading && <div className="empty-paper compact">时间线正在整理中...</div>}

      {!loading && entries.length === 0 && (
        <div className="empty-paper">
          <div className="empty-icon">📷</div>
          <p className="empty-title">还没有形成时间线条目</p>
          <p className="empty-copy">先让设备拍几轮，再等 AI 做 observation 和 recompute。</p>
        </div>
      )}

      <section className="timeline-feed">
        {entries.map((item) => {
          const expanded = expandedEntryId === item.entry.id
          return (
            <article key={item.entry.id} className="timeline-node">
              <div className="timeline-time">{formatTime(item.entry.start_at)}</div>
              <div className="timeline-dot" />
              <button
                type="button"
                onClick={() => setExpandedEntryId(expanded ? null : item.entry.id)}
                className="timeline-card"
              >
                <div className="timeline-card-top">
                  <span className="paper-pill">{CATEGORY_LABEL[item.entry.category] ?? item.entry.category}</span>
                  <span className="timeline-range">
                    {formatTime(item.entry.start_at)} - {formatTime(item.entry.end_at)}
                  </span>
                  <span className="timeline-toggle">{expanded ? '收起' : '展开'}</span>
                </div>
                <h3 className="timeline-title">{item.entry.title}</h3>
                <p className={`timeline-summary ${expanded ? '' : 'clamp-2'}`}>{item.entry.summary}</p>

                <div className="pill-row mt-3">
                  <span className="paper-pill">{item.captures.length} 张图片</span>
                  <span className="paper-pill">{item.observations.length} 条 observation</span>
                </div>

                {item.captures.length > 0 && (
                  <div className="timeline-captures">
                    {item.captures.slice(0, expanded ? item.captures.length : 4).map((capture) => (
                      <CaptureCard key={capture.id} capture={capture} compact />
                    ))}
                  </div>
                )}

                {expanded && item.observations.length > 0 && (
                  <div className="observation-list">
                    {item.observations.map((observation) => (
                      <div key={observation.id} className="observation-note">
                        <p className="observation-time">
                          {formatTime(observation.start_at)} - {formatTime(observation.end_at)}
                        </p>
                        <p className="observation-summary">{observation.summary}</p>
                        <p className="observation-detail">{observation.detail}</p>
                      </div>
                    ))}
                  </div>
                )}
              </button>
            </article>
          )
        })}
      </section>
    </div>
  )
}

function CaptureCard({ capture, compact = false }: { capture: TimelineCapturePreview; compact?: boolean }) {
  const [broken, setBroken] = useState(false)
  if (broken) return null
  return (
    <div className={`capture-card ${compact ? 'compact' : ''}`}>
      <img
        src={capture.image_url}
        alt={`capture-${capture.id}`}
        className="capture-image"
        loading="lazy"
        onError={() => setBroken(true)}
      />
      <div className="capture-meta">
        <span>{formatTime(capture.captured_at)}</span>
        <span>{capture.source_type}</span>
      </div>
    </div>
  )
}
