import { useEffect, useState } from 'react'
import MarkdownMessage from '../components/MarkdownMessage'
import {
  createCronJob,
  deleteCronJob,
  getCronJobs,
  getCronRunDetail,
  getCronRuns,
  triggerCronJob,
  updateCronJob,
} from '../api'
import type { CronJobCreateInput, CronJobRecord, CronRunDetail, CronRunRecord, ToolTrace } from '../api'

type ReminderTab = 'jobs' | 'runs'
type DailyReminderForm = {
  time: string
  prompt: string
}

function formatNext(ts?: string | null) {
  if (!ts) return '未知'
  const date = new Date(ts)
  const diff = date.getTime() - Date.now()
  if (diff < 0) return '刚刚执行'
  if (diff < 60000) return `${Math.max(1, Math.round(diff / 1000))} 秒后`
  if (diff < 3600000) return `${Math.max(1, Math.round(diff / 60000))} 分钟后`
  return date.toLocaleString('zh-CN', { month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit' })
}

function formatJson(value: unknown) {
  return JSON.stringify(value ?? {}, null, 2)
}

function cronToDailyLabel(job: CronJobRecord) {
  if (job.schedule_type === 'cron') {
    const match = job.schedule_expr.match(/^(\d{1,2})\s+(\d{1,2})\s+\*\s+\*\s+\*$/)
    if (match) {
      const minute = Number(match[1])
      const hour = Number(match[2])
      return `每天 ${String(hour).padStart(2, '0')}:${String(minute).padStart(2, '0')}`
    }
  }
  return `${job.schedule_type} · ${job.schedule_expr}`
}

export default function RemindersPage() {
  const [activeTab, setActiveTab] = useState<ReminderTab>('jobs')
  const [jobs, setJobs] = useState<CronJobRecord[]>([])
  const [runs, setRuns] = useState<CronRunRecord[]>([])
  const [runDetails, setRunDetails] = useState<Record<number, CronRunDetail>>({})
  const [expandedRunId, setExpandedRunId] = useState<number | null>(null)
  const [loading, setLoading] = useState(true)
  const [showCreate, setShowCreate] = useState(false)
  const [saving, setSaving] = useState(false)
  const [form, setForm] = useState<DailyReminderForm>({
    time: '09:00',
    prompt: '',
  })

  useEffect(() => {
    void loadAll()
  }, [])

  async function loadAll() {
    setLoading(true)
    try {
      const [jobsData, runsData] = await Promise.all([getCronJobs(), getCronRuns(undefined, 40)])
      setJobs(jobsData)
      setRuns(runsData)
    } catch {}
    setLoading(false)
  }

  async function handleToggle(job: CronJobRecord) {
    try {
      await updateCronJob(job.id, { enabled: !job.enabled })
      await loadAll()
    } catch {}
  }

  async function handleDelete(id: number) {
    try {
      await deleteCronJob(id)
      await loadAll()
    } catch {}
  }

  async function handleTrigger(id: number) {
    try {
      await triggerCronJob(id)
      await loadAll()
      setActiveTab('runs')
    } catch {}
  }

  async function handleCreate() {
    if (!form.time || !form.prompt.trim()) return
    setSaving(true)
    try {
      const [hourText, minuteText] = form.time.split(':')
      const hour = Number(hourText)
      const minute = Number(minuteText)
      const prompt = form.prompt.trim()
      const payload: CronJobCreateInput = {
        name: `每日 ${form.time}`,
        schedule_type: 'cron',
        schedule_expr: `${minute} ${hour} * * *`,
        prompt,
        enabled: true,
      }
      await createCronJob(payload)
      setShowCreate(false)
      setForm({
        time: '09:00',
        prompt: '',
      })
      await loadAll()
    } catch {}
    setSaving(false)
  }

  async function toggleRun(runId: number) {
    if (expandedRunId === runId) {
      setExpandedRunId(null)
      return
    }
    setExpandedRunId(runId)
    if (!runDetails[runId]) {
      try {
        const detail = await getCronRunDetail(runId)
        setRunDetails((prev) => ({ ...prev, [runId]: detail }))
      } catch {}
    }
  }

  const enabledJobs = jobs.filter((job) => job.enabled)

  return (
    <div className="page-stack">
      <section className="paper-card relative p-5">
        <div className="tape right-[18px] top-[-12px] rotate-[14deg]" />
        <div className="section-head">
          <div>
            <h2 className="section-title">定时任务烘焙台</h2>
            <p className="section-subtitle">jobs on the left, run history on the right</p>
          </div>
          <button type="button" onClick={() => setShowCreate(true)} className="small-bread-button">
            + 新建
          </button>
        </div>
        <p className="body-copy">左边管理已有 cron 任务，右边看每次执行的详细记录，而且只保留助手回复，不把 cron 对话塞回聊天主页面。</p>
      </section>

      <section className="paper-tabs">
        <button type="button" onClick={() => setActiveTab('jobs')} className={activeTab === 'jobs' ? 'active' : ''}>
          已有任务
        </button>
        <button type="button" onClick={() => setActiveTab('runs')} className={activeTab === 'runs' ? 'active' : ''}>
          执行记录
        </button>
      </section>

      <section className="stats-row">
        <article className="mini-stat blue">
          <div className="stat-val">{enabledJobs.length}</div>
          <div className="stat-lbl">启用中</div>
        </article>
        <article className="mini-stat yellow">
          <div className="stat-val">{jobs.length - enabledJobs.length}</div>
          <div className="stat-lbl">暂停中</div>
        </article>
        <article className="mini-stat ink">
          <div className="stat-val">{runs.length}</div>
          <div className="stat-lbl">执行记录</div>
        </article>
      </section>

      {loading && <div className="empty-paper compact">正在同步任务与执行记录...</div>}

      {!loading && activeTab === 'jobs' && (
        <section className="grid gap-3">
          {jobs.length === 0 && (
            <div className="empty-paper">
              <div className="empty-icon">⏰</div>
              <p className="empty-title">还没有定时任务</p>
              <p className="empty-copy">先建一个 cron 任务，让叽里咕噜按时出手。</p>
            </div>
          )}

          {jobs.map((job, index) => (
            <article key={job.id} className={`job-card rotate-card-${(index % 4) + 1}`}>
              <div className="job-card-top">
                <div>
                  <p className="job-name">{job.name}</p>
                  <p className="job-meta">
                    {cronToDailyLabel(job)}
                  </p>
                </div>
                <button type="button" onClick={() => handleToggle(job)} className={`switch-pill ${job.enabled ? '' : 'off'}`}>
                  {job.enabled ? 'ON' : 'OFF'}
                </button>
              </div>
              <p className="job-prompt">{job.prompt}</p>
              <div className="pill-row mt-3">
                <span className="paper-pill">下次 {formatNext(job.next_run_at)}</span>
                {job.last_run_at && <span className="paper-pill">上次 {formatNext(job.last_run_at)}</span>}
              </div>
              <div className="job-actions">
                <button type="button" onClick={() => handleTrigger(job.id)} className="outline-mini-button">
                  立即执行
                </button>
                <button type="button" onClick={() => handleDelete(job.id)} className="outline-mini-button danger">
                  删除
                </button>
              </div>
            </article>
          ))}
        </section>
      )}

      {!loading && activeTab === 'runs' && (
        <section className="grid gap-3">
          {runs.length === 0 && (
            <div className="empty-paper">
              <div className="empty-icon">🧾</div>
              <p className="empty-title">还没有执行记录</p>
              <p className="empty-copy">手动触发一次，或者等调度器跑起来后，这里会开始积累 run history。</p>
            </div>
          )}

          {runs.map((run, index) => {
            const expanded = expandedRunId === run.id
            const detail = runDetails[run.id]
            return (
              <article key={run.id} className={`paper-card p-4 rotate-card-${(index % 4) + 1}`}>
                <button type="button" onClick={() => void toggleRun(run.id)} className="run-head">
                  <div>
                    <p className="job-name">{run.job_name}</p>
                    <p className="job-meta">
                      {run.trigger_source} · {formatNext(run.created_at)}
                    </p>
                  </div>
                  <span className="tool-toggle">{expanded ? '收起' : '展开'}</span>
                </button>
                <p className="job-prompt mt-3">{run.output}</p>

                {expanded && (
                  <div className="run-detail">
                    {!detail && <div className="empty-paper compact">正在读取本次执行详情...</div>}
                    {detail?.assistant_messages.length === 0 && <div className="empty-paper compact">本次 run 还没有助手回复。</div>}
                    {detail?.assistant_messages.map((message) => (
                      <div key={message.id} className="run-message">
                        <div className="assistant-bubble">
                          <MarkdownMessage content={message.content} />
                        </div>
                        {message.tool_calls.length > 0 && (
                          <div className="tool-stack mt-2">
                            {message.tool_calls.map((tool, toolIndex) => (
                              <article key={`${message.id}-${toolIndex}`} className="tool-card">
                                <div className="tool-card-head static">
                                  <div>
                                    <p className="tool-name">{tool.name}</p>
                                    <p className="tool-status">{tool.status}</p>
                                  </div>
                                </div>
                                <ToolTraceDetail tool={tool} />
                              </article>
                            ))}
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </article>
            )
          })}
        </section>
      )}

      {showCreate && (
        <div className="sheet-backdrop">
          <button type="button" className="sheet-dismiss" onClick={() => setShowCreate(false)} aria-label="关闭创建面板" />
          <section className="sheet-panel">
            <div className="section-head">
              <div>
                <h3 className="section-title">新建定时任务</h3>
                <p className="section-subtitle">每天几点，做什么</p>
              </div>
              <button type="button" onClick={() => setShowCreate(false)} className="sheet-close">
                关闭
              </button>
            </div>

            <div className="grid gap-3 mt-4">
              <label>
                <span className="field-label">每天时间</span>
                <input
                  type="time"
                  value={form.time}
                  onChange={(event) => setForm((current) => ({ ...current, time: event.target.value }))}
                  className="field-input"
                />
              </label>
              <label>
                <span className="field-label">要做什么</span>
                <textarea
                  value={form.prompt}
                  onChange={(event) => setForm((current) => ({ ...current, prompt: event.target.value }))}
                  className="field-input min-h-[110px] resize-none"
                  placeholder="例：晚上 22:30 提醒我准备睡觉，并打印一句晚安。"
                />
              </label>
            </div>

            <div className="paper-card p-4 mt-4">
              <p className="field-label">将创建为</p>
              <p className="job-name">每天 {form.time}</p>
              <p className="job-prompt">{form.prompt.trim() || '这里会显示每天定时执行的动作。'}</p>
            </div>

            <button
              type="button"
              onClick={() => void handleCreate()}
              disabled={saving || !form.time || !form.prompt.trim()}
              className="bread-button mt-5"
            >
              {saving ? '创建中...' : '创建任务'}
            </button>
          </section>
        </div>
      )}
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
