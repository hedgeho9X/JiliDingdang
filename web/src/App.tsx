import { useEffect, useMemo, useState } from 'react'
import ChatPage from './pages/Chat'
import RemindersPage from './pages/Reminders'
import TimelinePage from './pages/Timeline'
import TodayPage from './pages/Today'

type TabId = 'today' | 'chat' | 'timeline' | 'reminders'

const TABS: Array<{ id: TabId; label: string; icon: string }> = [
  { id: 'today', label: '专注', icon: '🍞' },
  { id: 'chat', label: '聊天', icon: '💬' },
  { id: 'timeline', label: '时间线', icon: '📷' },
  { id: 'reminders', label: '计划', icon: '⏰' },
]

const TAB_META: Record<TabId, { eyebrow: string; title: string }> = {
  today: { eyebrow: "TODAY'S BREAD", title: '专注烘焙' },
  chat: { eyebrow: 'BAKERY CHAT', title: '面包店对话' },
  timeline: { eyebrow: 'LIVE TIMELINE', title: '地瓜派时间线' },
  reminders: { eyebrow: 'CRON PLANS', title: '定时任务' },
}

function formatPhoneClock(value: Date) {
  return value.toLocaleTimeString('zh-CN', {
    hour: '2-digit',
    minute: '2-digit',
  })
}

export default function App() {
  const [currentTab, setCurrentTab] = useState<TabId>('today')
  const [chatPreset, setChatPreset] = useState('')
  const [clock, setClock] = useState(() => new Date())

  useEffect(() => {
    const timer = window.setInterval(() => setClock(new Date()), 30000)
    return () => window.clearInterval(timer)
  }, [])

  const page = useMemo(() => {
    switch (currentTab) {
      case 'chat':
        return <ChatPage presetInput={chatPreset} />
      case 'timeline':
        return <TimelinePage />
      case 'reminders':
        return <RemindersPage />
      case 'today':
      default:
        return (
          <TodayPage
            onNavigate={setCurrentTab}
            onOpenChat={(text) => {
              setChatPreset(text)
              setCurrentTab('chat')
            }}
          />
        )
    }
  }, [chatPreset, currentTab])

  const meta = TAB_META[currentTab]

  return (
    <div className="app-frame text-[var(--ink-strong)]">
      <div className="pointer-events-none mx-auto mb-3 hidden max-w-[430px] items-center justify-between text-[11px] text-[var(--ink-soft)] sm:flex">
        <span className="proto-label">Interactive Prototype</span>
        <span className="proto-label">叽里咕噜 · Bread Brain</span>
      </div>

      <main className="phone-shell mx-auto flex w-full max-w-[430px] flex-col overflow-hidden">
        <header className="status-strip">
          <span className="status-time">{formatPhoneClock(clock)}</span>
          <div className="status-pills">
            <span>LAN</span>
            <span>PWA</span>
          </div>
        </header>

        <section className="shell-header">
          <p className="sticker">{meta.eyebrow}</p>
          <div className="flex items-start justify-between gap-4">
            <div>
              <h1 className="shell-title">{meta.title}</h1>
            </div>
            <div className="shell-star">✳</div>
          </div>
        </section>

        <div className="content-area">{page}</div>

        <nav className="bottom-nav">
          {TABS.map((tab) => {
            const active = currentTab === tab.id
            return (
              <button
                key={tab.id}
                type="button"
                onClick={() => setCurrentTab(tab.id)}
                className={`nav-btn ${active ? 'active' : ''}`}
              >
                <span className="nav-icon" aria-hidden="true">
                  {tab.icon}
                </span>
                <span className="nav-label">{tab.label}</span>
                <span className="nav-dot" />
              </button>
            )
          })}
        </nav>
      </main>
    </div>
  )
}
