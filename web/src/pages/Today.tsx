import { useEffect, useMemo, useState } from 'react'
import { getStatus } from '../api'
import type { StatusResponse } from '../api'

type FocusPageProps = {
  onNavigate: (tab: 'today' | 'chat' | 'timeline' | 'reminders') => void
  onOpenChat: (text: string) => void
}

const RECIPES = [
  { id: 'pomodoro', emoji: '🥐', label: '番茄面包', minutes: 25, note: '适合快速推进' },
  { id: 'toast', emoji: '🍞', label: '经典吐司', minutes: 60, note: '一小时稳态专注' },
  { id: 'baguette', emoji: '🥖', label: '法棍深烤', minutes: 90, note: '适合大块深度任务' },
  { id: 'marathon', emoji: '🍰', label: '全麦马拉松', minutes: 120, note: '长程冲刺' },
] as const

function formatDuration(totalSeconds: number) {
  const minutes = Math.floor(totalSeconds / 60)
  const seconds = totalSeconds % 60
  return `${String(minutes).padStart(2, '0')}:${String(seconds).padStart(2, '0')}`
}

export default function TodayPage({ onNavigate, onOpenChat }: FocusPageProps) {
  const [status, setStatus] = useState<StatusResponse | null>(null)
  const [task, setTask] = useState('')
  const [selectedRecipe, setSelectedRecipe] = useState<(typeof RECIPES)[number]>(RECIPES[0])
  const [isFocusMode, setIsFocusMode] = useState(false)
  const [remainingSeconds, setRemainingSeconds] = useState(RECIPES[0].minutes * 60)

  useEffect(() => {
    getStatus()
      .then((statusData) => {
        setStatus(statusData)
      })
      .catch(() => {})
  }, [])

  useEffect(() => {
    if (!isFocusMode) return
    const timer = window.setInterval(() => {
      setRemainingSeconds((value) => (value > 0 ? value - 1 : 0))
    }, 1000)
    return () => window.clearInterval(timer)
  }, [isFocusMode])

  const greeting = useMemo(() => {
    const hour = new Date().getHours()
    if (hour < 12) return '早上好 ☀'
    if (hour < 18) return '下午好 ☀'
    return '晚上好 ☾'
  }, [])

  const deviceStrip = [
    status?.devices.camera ? `相机 ${status.devices.camera.status}` : null,
    status?.devices.timeline ? `时间线 ${status.devices.timeline.status}` : null,
    status?.devices.printer ? `打印 ${status.devices.printer.status}` : null,
  ]
    .filter(Boolean)
    .join(' · ')

  function startFocus() {
    setRemainingSeconds(selectedRecipe.minutes * 60)
    setIsFocusMode(true)
  }

  function stopFocus() {
    setIsFocusMode(false)
    setRemainingSeconds(selectedRecipe.minutes * 60)
  }

  return (
    <div className="page-stack relative">
      <div className="deco-star top-2 right-2 text-[20px] text-[var(--accent-yellow)]">✳</div>

      <section>
        <div className="hero-greeting">{greeting}</div>
        <div className="hero-question">
          <span className="wavy-underline">今天烤点什么？</span>
        </div>
      </section>

      <section className="paper-card torn-card relative p-5">
        <div className="tape right-[18px] top-[-12px] rotate-[18deg]" />
        <label className="section-kicker">📝 今日任务</label>
        <textarea
          value={task}
          onChange={(event) => setTask(event.target.value)}
          placeholder="告诉叽里咕噜你现在要完成什么，比如：写完黑客松 demo 讲稿。"
          rows={4}
          className="paper-textarea"
        />
      </section>

      <section>
        <div className="section-head">
          <h2 className="section-title">⚡ 快速配方</h2>
        </div>
        <div className="chip-grid">
          {RECIPES.map((recipe, index) => (
            <button
              key={recipe.id}
              type="button"
              onClick={() => {
                setSelectedRecipe(recipe)
                if (!isFocusMode) {
                  setRemainingSeconds(recipe.minutes * 60)
                }
              }}
              className={`recipe-chip recipe-tilt-${(index % 4) + 1} ${selectedRecipe.id === recipe.id ? 'selected' : ''}`}
            >
              <span>{recipe.emoji}</span>
              <span>{recipe.label}</span>
              <span className="chip-meta">{recipe.minutes}min</span>
            </button>
          ))}
        </div>
      </section>

      <section className="grid gap-3">
        <button type="button" onClick={startFocus} className="bread-button">
          开 始 烘 焙 🔥
        </button>
        <button
          type="button"
          onClick={() => onOpenChat(task.trim() ? `帮我把这个任务拆成专注步骤：${task.trim()}` : '帮我安排一个专注计划。')}
          className="outline-bread-button"
        >
          交给叽里咕噜拆解
        </button>
      </section>

      <section className="paper-card relative p-5">
        <div className="section-head">
          <h2 className="section-title">设备状态</h2>
        </div>
        <p className="body-copy">{deviceStrip || '设备状态还在同步。'}</p>
        <div className="pill-row mt-3">
          <span className="paper-pill">{status?.scheduler.running ? 'Scheduler Running' : 'Scheduler Idle'}</span>
          <span className="paper-pill">5s Capture</span>
          <span className="paper-pill">Hermes {status?.runtime.provider ?? 'unknown'}</span>
        </div>
      </section>

      <section className="grid gap-3">
        <button type="button" onClick={() => onNavigate('chat')} className="paper-link-card">
          <span className="link-emoji">💬</span>
          <div>
            <p className="link-title">去聊天</p>
            <p className="link-copy">开一轮新对话，让 agent 直接帮你干活。</p>
          </div>
        </button>
        <button type="button" onClick={() => onNavigate('timeline')} className="paper-link-card">
          <span className="link-emoji">📷</span>
          <div>
            <p className="link-title">看时间线</p>
            <p className="link-copy">实时看地瓜派拍到了什么，AI 又把它整理成了什么。</p>
          </div>
        </button>
        <button type="button" onClick={() => onNavigate('reminders')} className="paper-link-card">
          <span className="link-emoji">⏰</span>
          <div>
            <p className="link-title">排定时任务</p>
            <p className="link-copy">把周期执行交给 cron，不要再混进聊天主线程。</p>
          </div>
        </button>
      </section>

      {isFocusMode && (
        <div className="focus-overlay">
          <div className="focus-badge">FOCUS MODE</div>
          <div className="deco-star right-6 top-14 text-[18px] text-[var(--accent-blue)]">✳</div>
          <div className="focus-timer">{formatDuration(remainingSeconds)}</div>
          <div className="focus-label">{selectedRecipe.label} baking in progress ~</div>

          <div className="focus-task-card torn-card">
            <div className="tape left-1/2 top-[-12px] w-[56px] -translate-x-1/2 -rotate-[6deg]" />
            <h3>📋 当前烘焙单</h3>
            <p className="focus-task-name">{task.trim() || '先进入专注，再把任务交给聊天页拆解。'}</p>
            <div className="pill-row mt-4">
              <span className="paper-pill dark">{selectedRecipe.note}</span>
              <span className="paper-pill dark">{selectedRecipe.minutes} min</span>
            </div>
          </div>

          <div className="focus-bread">🍞</div>
          <div className="focus-bread-note">your bread is baking...</div>
          <button type="button" onClick={stopFocus} className="focus-stop">
            结束专注
          </button>
        </div>
      )}
    </div>
  )
}
