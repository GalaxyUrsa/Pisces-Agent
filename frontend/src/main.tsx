import { Fragment, useEffect, useLayoutEffect, useRef, useState } from 'react'
import type { FormEvent, ReactNode } from 'react'
import { createRoot } from 'react-dom/client'
import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { KnowledgePanel, type KnowledgeDoc } from './KnowledgePanel'
import './style.css'

type FileInfo = { name: string; size: number }
type Artifact = FileInfo & { artifact_id: string; kind: string }
type TableEvidence = { id: string; artifact_id: string; statement: string
  cells: { row: number; index: number; column: string; value: string }[] }
type ScopeCheck = { turn: number; run_id: string; differences: { field: string; baseline: unknown; current: unknown }[]
  unknown: string[]; guidance: string; periods: (string | null)[][] }
type Observation = { tool: string; result?: Record<string, unknown> & { artifacts?: Artifact[] } }
type PlanStep = {
  spec: { id: string; goal: string; tool: string; depends_on: string[]
    inputs: { name: string; source: string; ref: string }[]; expected: string; science_check: string }
  status: 'pending' | 'running' | 'review' | 'succeeded' | 'failed'
  run_id?: string
  artifact_ids?: string[]
  message?: string
}
type Diagnostic = {
  message: string
  code: string
  stage: string
  suggestion: string
  task_id: string
  model: string
  artifacts: { name: string; artifact_id: string }[]
  details: {
    phase?: string
    http_status?: number
    retry_count?: number
    attempts?: number
    elapsed_ms?: number
    request_id?: string
    tool?: string
    finish_reason?: string
    files?: string[]
    missing_artifacts?: Record<string, number>
  }
}
type Source = {
  title: string
  url: string
  column?: number
  chunk_id?: string
  excerpt?: string
  kind?: string
  match_reasons?: string[]
  anchors?: { page: number }[]
}
type Task = {
  id: string
  model: string
  state: {
    kind?: string
    goal: string
    status: string
    route?: { mode: 'DIRECT' | 'PLAN'; reason: string }
    standard_bindings?: { field: string; value: string | number; chunk_id: string; location: string }[]
    execution_mode?: 'DIRECT' | 'PLAN'
    plan?: { version: number; revision_reason: string; steps: PlanStep[] }
    inherited_answers?: number
    retry_of?: string
    plan_only?: boolean
    report_prompt?: boolean
    workflow_report?: boolean
    analysis_ready?: boolean
    table_evidence?: TableEvidence[]
    comparison_checks?: ScopeCheck[]
    answer?: string
    error?: string
    diagnostic?: Diagnostic
    question?: { id: string; text: string }
    answers: { question: string; answer: string }[]
    steps: { decision: { tool?: string; arguments?: { mode?: string } }; observation?: Observation }[]
    artifacts: Artifact[]
    outputs?: Required<Observation>[]
    sources?: Source[]
    uploads?: Record<string, { size: number }>
    local_files?: Record<string, { size: number }>
  }
}
type Summary = { id: string; title: string; status: string | null }
type Conversation = Summary & { tasks: Task[] }
type Menu = 'knowledge' | 'files' | 'settings' | 'add' | 'report'
type ReportMode = 'brief' | 'full'

const mobile = '(max-width: 760px)'
const models = ['DeepSeek V4.1 Flash', 'Qwen 3.5 27B', 'Qwen 3.5 35B-A3B', 'Qwen 3.8 27B'] as const
type Model = typeof models[number]
const formats = ['png', 'csv', 'json']
const uploadFormats = ['.csv', '.json', '.nc', '.nc4', '.npy', '.npz']
const mib = 1024 * 1024

function uploadIssue(files: File[]): string {
  if (files.length > 10) return '每次最多上传 10 份文件。'
  let total = 0
  let text = 0
  for (const file of files) {
    const suffix = file.name.match(/\.[^.]+$/)?.[0].toLowerCase() ?? ''
    if (!uploadFormats.includes(suffix)) return `${file.name} 的格式不受支持。请选 CSV、JSON、NC、NC4、NPY 或 NPZ。`
    if (suffix === '.csv' || suffix === '.json') text += file.size
    else if (file.size > 256 * mib) return `${file.name} 超过单份 256 MiB 上限。`
    total += file.size
  }
  if (text > 10 * mib) return 'CSV 和 JSON 文件合计不得超过 10 MiB。'
  if (total > 600 * mib) return '上传文件合计不得超过 600 MiB。'
  return ''
}
const statuses: Record<string, string> = {
  running: '执行中', waiting_input: '需要你确认', succeeded: '已完成',
  failed: '失败', blocked: '已受阻', interrupted: '已中断', cancelled: '已放弃',
}

class ApiError extends Error {
  constructor(message: string, readonly status: number) { super(message) }
}

async function api<Result>(path: string, options?: RequestInit): Promise<Result> {
  const timeout = AbortSignal.timeout(20_000)
  const signal = options?.signal ? AbortSignal.any([options.signal, timeout]) : timeout
  try {
    const response = await fetch('/v1' + path, { ...options, signal })
    if (!response.ok) {
      const error = await response.json().catch(() => ({}))
      throw new ApiError(typeof error.detail === 'string' ? error.detail : `请求失败（${response.status}）`, response.status)
    }
    return response.status === 204 ? undefined as Result : await response.json()
  } catch (error) {
    if (timeout.aborted && !options?.signal?.aborted) {
      throw new Error('工作台接口响应超时，请重试。')
    }
    throw error
  }
}

function uploadTask(path: string, body: FormData, key: string, update: (status: string) => void) {
  return new Promise<void>((resolve, reject) => {
    const request = new XMLHttpRequest()
    let timer: ReturnType<typeof setTimeout>
    let timeoutMessage = ''
    function watch(delay: number, message: string) {
      clearTimeout(timer)
      timer = setTimeout(() => {
        timeoutMessage = message
        request.abort()
      }, delay)
    }
    const watchUpload = () => watch(45_000, '上传 45 秒没有进展，文件仍在输入栏，可以重试。')
    request.upload.onprogress = event => {
      watchUpload()
      update(event.lengthComputable
        ? `正在上传文件 ${Math.floor(100 * event.loaded / event.total)}%`
        : `已上传 ${(event.loaded / mib).toFixed(1)} MiB`)
    }
    request.upload.onload = () => {
      update('上传完成，正在校验文件并创建任务…')
      watch(90_000, '文件校验响应超时，文件仍在输入栏，可以重试。')
    }
    request.onload = () => {
      if (request.status >= 200 && request.status < 300) resolve()
      else reject(new Error(typeof request.response?.detail === 'string'
        ? request.response.detail : `提交失败（${request.status}）`))
    }
    request.onerror = () => reject(new Error('上传连接中断，文件仍在输入栏，可以重试。'))
    request.onabort = () => reject(new Error(timeoutMessage || '上传已中断。'))
    request.onloadend = () => clearTimeout(timer)
    request.open('POST', '/v1' + path)
    request.responseType = 'json'
    request.setRequestHeader('Idempotency-Key', key)
    update('正在上传文件…')
    watchUpload()
    request.send(body)
  })
}

function Icon({ name }: { name: string }) {
  return <svg className={`icon ${name === 'logo' ? 'logo' : ''}`} aria-hidden="true">
    <use href={`/pisces-icons.svg#${name === 'logo' ? name : 'i-' + name}`} />
  </svg>
}

function Message({ user = false, children }: { user?: boolean; children: ReactNode }) {
  return <div className={`message ${user ? 'user' : 'assistant'}`}>
    {!user && <div className="avatar assistant-avatar"><Icon name="logo" /></div>}
    <div className={user ? 'user-bubble' : 'assistant-body'}>{children}</div>
    {user && <div className="avatar user-avatar"><Icon name="user" /></div>}
  </div>
}

function taskArtifacts(state: Task['state']) {
  const verified = new Set(state.plan?.steps.filter(step => step.status === 'succeeded').flatMap(step => step.artifact_ids ?? []))
  const files = state.status === 'succeeded' ? state.artifacts
    : state.steps.flatMap(step => step.observation?.result?.artifacts ?? []).filter(file => verified.has(file.artifact_id))
  return [...new Map(files.map(file => [file.artifact_id, file])).values()]
}

function artifactUrl(id: string, task: Task, file: Artifact) {
  return `/v1/conversations/${id}/tasks/${task.id}/artifacts/${encodeURIComponent(file.artifact_id)}`
}

function Download({ file, url }: { file: Artifact; url: string }) {
  return <a className="download" href={url} download={file.name} aria-label={`下载 ${file.name}`}>
    <Icon name="download" />下载
  </a>
}

function AnswerSource({ source }: { source: Source }) {
  const { chunk_id: chunkId } = source
  if (!chunkId || !/^[a-f0-9]{32}$/.test(chunkId)) {
    return /^https?:\/\//i.test(source.url)
      ? <a className="source" href={source.url} target="_blank" rel="noreferrer">{source.title}</a>
      : null
  }

  const original = `/v1/knowledge/evidence/${chunkId}`
  const pages = [...new Set(source.anchors?.map(anchor => anchor.page))]
  return <details className="knowledge-source">
    <summary>{source.title}</summary>
    {source.match_reasons?.length ? <p>检索依据：{source.match_reasons.join('；')}</p> : null}
    <blockquote>{source.excerpt}</blockquote>
    <div className="knowledge-links">
      {pages.map(page => <a className="source" key={page} href={`${original}/preview?page=${page}`}
        target="_blank" rel="noreferrer">定位第 {page} 页</a>)}
      {source.kind === 'uploaded' && !pages.length && <a className="source" href={original+'/preview'+(source.column ? '?column='+source.column : '')} target="_blank" rel="noreferrer">定位原记录</a>}
      {source.kind === 'cf_entry'  && <a className="source" href={`${original}/preview`}
        target="_blank" rel="noreferrer">查看 XML 条目</a>}
      <a className="source" href={`${original}/original`}>下载原件</a>
    </div>
  </details>
}

function AnswerMarkdown({ text, evidence = [] }: { text: string; evidence?: TableEvidence[] }) {
  return <div className="markdown-answer">
    <Markdown skipHtml remarkPlugins={[remarkGfm]}
      urlTransform={url => /^(?:https?:\/\/|#)/i.test(url) ? url : ''}
      components={{
        a: ({ href, children }) => href?.startsWith('#evidence-')
          ? evidence.some(item => href === '#evidence-' + item.id)
            ? <a href={href} onClick={event => {
              const target = document.getElementById(href.slice(1))
              if (target instanceof HTMLDetailsElement) {
                event.preventDefault()
                target.open = true
                target.scrollIntoView({ block: 'center' })
                target.querySelector('summary')?.focus()
              }
            }}>{children}</a> : <span>{children}</span>
          : href
          ? <a href={href} target={href.startsWith('#') ? undefined : '_blank'} rel="noreferrer">{children}</a>
          : <span>{children}</span>,
        img: ({ src, alt }) => src
          ? <a href={src} target="_blank" rel="noreferrer">{alt || '查看图片'}</a>
          : <span>{alt}</span>,
        table: ({ children }) => <div className="markdown-table" tabIndex={0} role="region" aria-label="表格">
          <table>{children}</table>
        </div>,
      }}
    >{text}</Markdown>
  </div>
}

function TaskDiagnostic({ diagnostic, notice, onContinue }: {
  diagnostic: Diagnostic; notice: boolean; onContinue?: () => void
}) {
  const { details, stage, code } = diagnostic
  const stages: Record<string, string> = {
    model_request: '请求模型', model_response: '读取模型输出', model_action: '校验模型动作',
    tool: '执行工具', delivery: '校验交付', report: '生成报告', runtime: '执行任务', task: '任务',
  }
  const phases: Record<string, string> = {
    connect: '建立连接', write_request: '发送请求', wait_headers: '等待响应',
    read_body: '读取响应正文', decode_response: '解析响应', http_response: '服务返回状态',
  }
  const fields = [
    ['错误码', code], ['模型', diagnostic.model], ['工具', details.tool],
    ['文件', details.files?.join('、')], ['请求阶段', details.phase && phases[details.phase]],
    ['HTTP 状态', details.http_status], ['请求 ID', details.request_id], ['完成状态', details.finish_reason],
    ['尝试次数', details.attempts], ['请求重试次数', details.retry_count],
    ['本次请求耗时', details.elapsed_ms === undefined ? undefined : `${details.elapsed_ms} ms`],
    ['任务编号', diagnostic.task_id],
  ]
  const missing = Object.entries(details.missing_artifacts ?? {}).map(([kind, count]) =>
    `${kind === 'data' ? '数据表' : kind.toUpperCase()} × ${count}`).join('、')
  return <div className={notice ? 'diagnostic diagnostic-notice' : 'diagnostic'} role={notice ? 'status' : 'alert'}>
    <p><strong>{notice ? '报告已通过自动整理生成' : stages[stage] ?? '任务'}。</strong>{diagnostic.message}</p>
    {missing && <p>仍缺少 {missing}。</p>}
    {diagnostic.artifacts.length > 0 && <p>已保存的产物 {diagnostic.artifacts.map(file => file.name).join('、')}。</p>}
    {!notice && !onContinue && <p>{diagnostic.suggestion}</p>}
    <details>
      <summary>技术详情</summary>
      <dl>{fields.filter(([, value]) => value !== undefined && value !== '').map(([label, value]) =>
        <Fragment key={label}><dt>{label}</dt><dd>{value}</dd></Fragment>
      )}</dl>
    </details>
    {onContinue && <button className="continue-task" type="button" onClick={onContinue}>重试这一步</button>}
  </div>
}

function TaskMessages({ task, id, onContinue, onRecompute, onAbandon, onReport }: {
  task: Task; id: string; onContinue?: () => void; onRecompute?: () => void; onAbandon?: () => void; onReport?: () => void
}) {
  const { state } = task
  const stepFiles = new Map(state.steps.flatMap(step =>
    (step.observation?.result?.artifacts ?? []).map(file => [file.artifact_id, file] as const)))
  const action = state.steps.at(-1)?.decision
  const customAnalysis = state.steps.some(step => step.observation?.result?.custom_analysis === true)
  const progress = action?.tool === 'analyze_ocean_grid'
    ? action.arguments?.mode === 'inspect' ? '正在核对文件、变量和坐标' : '正在计算并核对网格结果'
    : action?.tool === 'run_python' ? '正在运行计算' : '正在处理分析步骤'
  const stepStatus = { pending: '待执行', running: '执行中', review: '待核验', succeeded: '已核验', failed: '需修订' }
  const outputs = (!state.answer || !state.steps.length) ? state.outputs?.flatMap(({ tool, result }, index) => {
    const value = (tool === 'run_python' || tool === 'analyze_ocean_grid') ? String(result.stdout ?? '')
      : tool === 'read_note' ? String(result.text ?? '')
      : tool === 'count_chars' ? `字符数：${result.count}`
      : JSON.stringify(result, null, 2)
    if (!value.trim()) return []
    return [tool === 'count_chars'
      ? <div className="plain-answer" key={index}>{value}</div>
      : <pre className="tool-output" key={index}>{value}</pre>]
  }) : undefined
  return <>
    {!state.retry_of && <Message user>{state.goal}</Message>}
    {state.answers.slice(state.inherited_answers ?? 0).map(({ question, answer }, index) => <Fragment key={index}>
      <Message><AnswerMarkdown text={question} /></Message>
      <Message user>{answer}</Message>
    </Fragment>)}
    <Message>
      {state.retry_of && <small>从上次中断处继续</small>}
      {state.status !== 'succeeded' && <div className="status">{state.status === 'running'
        ? state.plan?.steps.find(step => step.status === 'running')?.spec.goal
          ?? (state.kind === 'report' ? '正在整理报告' : state.steps.length ? progress : '正在理解请求')
        : statuses[state.status] ?? state.status}</div>}
      {state.answer && <AnswerMarkdown text={state.answer} evidence={state.table_evidence} />}
      {customAnalysis && <p className="source">自定义分析 · 可在运行记录中复核脚本、输入和产物</p>}
      {Boolean(state.standard_bindings?.length) && <details className="knowledge-source">
        <summary>已采用的规范参数</summary>
        <ul>{state.standard_bindings?.map(binding => <li key={binding.field}>
          {binding.field} = {binding.value}{' '}
          <a href={`/v1/knowledge/evidence/${binding.chunk_id}/preview`} target="_blank" rel="noreferrer">{binding.location}</a>
        </li>)}</ul>
      </details>}
      {state.execution_mode === 'PLAN' && <details className="analysis-plan" open={state.plan_only || undefined}>
        <summary>分析计划{(state.plan?.version ?? 0) > 1 ? ` · 第 ${state.plan?.version} 版` : ''}</summary>
        {state.plan?.revision_reason && <p>{state.plan.revision_reason}</p>}
        {state.plan?.steps.length ? <ol>
          {state.plan.steps.map(step => <li key={step.spec.id}>
            <details>
              <summary><span>{step.spec.goal}</span><span className="plan-step-status">{stepStatus[step.status]}</span></summary>
              <p>{step.spec.tool} · {step.spec.expected}</p>
              {step.spec.inputs.length > 0 && <p>输入 {step.spec.inputs.map(item => item.name).join('、')}</p>}
              {step.spec.depends_on.length > 0 && <p>依赖 {step.spec.depends_on.map(dep =>
                state.plan?.steps.find(entry => entry.spec.id === dep)?.spec.goal ?? dep).join('、')}</p>}
              {step.spec.science_check && <p>核验条件 {step.spec.science_check}</p>}
              {step.message && <p>{step.message}</p>}
              {step.status === 'succeeded' && step.artifact_ids?.map(ref => {
                const file = stepFiles.get(ref)
                return file && <a key={ref} className="source" href={artifactUrl(id, task, file)} download={file.name}>{file.name}</a>
              })}
            </details>
          </li>)}
        </ol> : state.status === 'running' && <p>正在制定执行步骤…</p>}
        {state.analysis_ready && state.status === 'running' && <p>正在生成结论报告…</p>}
      </details>}
      {state.status === 'waiting_input' && state.question && <AnswerMarkdown text={state.question.text} />}
      {onAbandon && <button className="continue-task" type="button" onClick={onAbandon}>放弃补参</button>}
      {state.diagnostic && state.plan?.steps.find(step => step.status === 'failed') && <p>未完成的步骤：{state.plan.steps.find(step => step.status === 'failed')?.spec.goal}</p>}
      {state.diagnostic
        ? <TaskDiagnostic diagnostic={state.diagnostic} notice={state.status === 'succeeded'} onContinue={onContinue} />
        : state.error && <div className="error" role="alert">{state.error}</div>}

      {state.comparison_checks?.map(check => <details className="knowledge-source" key={check.run_id}>
        <summary>与第 {check.turn} 轮的口径核对</summary>
        <p>{check.periods.map(period => period.map(t => t || '未知').join(' 至 ')).join(' 对比 ')}</p>
        {check.differences.map(d => <p key={d.field}>{d.field}：{JSON.stringify(d.baseline)} → {JSON.stringify(d.current)}</p>)}
        {check.unknown.length > 0 && <p>待核实：{check.unknown.join('、')}</p>}
        <p>{check.guidance}</p>
      </details>)}
      {state.table_evidence?.map(item => {
        const file = state.artifacts.find(f => f.artifact_id === item.artifact_id)
        return file && <details key={item.id} id={'evidence-' + item.id} className="chat-evidence">
          <summary>{item.statement}</summary>
          <ul>{item.cells.map((cell, i) => <li key={i}>数据行 {cell.row} · 第 {cell.index} 列 {cell.column} · <strong>{cell.value}</strong></li>)}</ul>
          <a className="source" href={artifactUrl(id, task, file)} download={file.name}>下载原表 · {file.name}</a>
        </details>
      })}
      {!state.answer && outputs}
      {state.sources?.map(source => <AnswerSource key={source.chunk_id ?? source.url} source={source} />)}
      {taskArtifacts(state).map(file => {
        const url = artifactUrl(id, task, file)
        return <figure key={file.artifact_id} className="result-card">
          {file.kind === 'png' && <img src={url} alt={file.name} />}
          <figcaption className="file-row">
            <Icon name={file.kind === 'png' ? 'image' : 'file'} />
            <span className="filename" title={file.name}>{file.name}</span>
            {file.kind === 'html' && <a className="source" href={url} target="_blank" rel="noreferrer">预览 HTML</a>}
            <Download file={file} url={url} />
          </figcaption>
        </figure>
      })}
      {onReport && <button data-menu type="button" className="continue-task" onClick={onReport}>生成结论报告</button>}
      <details className="run">
        <summary>运行记录</summary>
        {state.route && <p>{state.route.mode} · {state.route.reason}</p>}
        {state.steps.length ? <pre>{JSON.stringify(state.steps, null, 2)}</pre>
          : state.answer && outputs?.length ? outputs : !state.route && <p>暂无记录</p>}
      </details>
      {onRecompute && <button className="continue-task" type="button" onClick={onRecompute}>更正此分析</button>}
    </Message>
  </>
}

function displaySize(size: number) {
  if (size < 1024) return `${size} B`
  if (size < 1024 ** 2) return `${(size / 1024).toFixed(1)} KB`
  return `${(size / 1024 ** 2).toFixed(1)} MB`
}

function FilePanel({ conversation, close }: { conversation: Conversation | null; close: () => void }) {
  const tasks = conversation?.tasks ?? []
  const inputs = new Map<string, FileInfo & { origin: string }>()
  for (const { state } of tasks) {
    for (const [origin, files] of [['上传', state.uploads], ['本地', state.local_files]] as const) {
      for (const [name, file] of Object.entries(files ?? {})) {
        inputs.set(JSON.stringify([origin, name, file.size]), { name, size: file.size, origin })
      }
    }
  }
  const artifacts = tasks.flatMap(task => taskArtifacts(task.state).map(file => ({ file, task })))
  return <section id="file-panel" className="panel file-panel" aria-label="会话文件" data-menu>
    <div className="panel-heading"><strong>会话文件</strong>
      <button className="icon-btn" type="button" aria-label="关闭文件" onClick={close}><Icon name="close" /></button>
    </div>
    <h2>输入数据</h2>
    {inputs.size ? [...inputs].map(([key, file]) => <div className="file-entry" key={key}>
      <Icon name="file" /><span className="filename" title={file.name}>{file.name}</span>
      <small>{file.origin} · {displaySize(file.size)}</small>
    </div>) : <p>暂无输入数据</p>}
    <h2>生成产物</h2>
    {conversation && artifacts.length ? artifacts.map(({ file, task }) =>
      <div className="file-entry" key={`${task.id}:${file.artifact_id}`}>
        <Icon name={file.kind === 'png' ? 'image' : 'file'} />
        <span className="filename" title={file.name}>{file.name}</span>
        <Download file={file} url={artifactUrl(conversation.id, task, file)} />
      </div>) : <p>暂无生成产物</p>}
  </section>
}

function RenameDialog({ title, onSave, onClose }: {
  title: string
  onSave: (title: string) => Promise<void>
  onClose: () => void
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  const input = useRef<HTMLInputElement>(null)
  const [draft, setDraft] = useState(title)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const next = draft.trim()

  useEffect(() => {
    const element = dialog.current!
    element.showModal()
    input.current?.select()
    return () => element.close()
  }, [])

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!next || saving) return
    if (next === title) {
      onClose()
      return
    }
    setSaving(true)
    setError('')
    try {
      await onSave(next)
      onClose()
    } catch (error) {
      setError((error as Error).message)
      setSaving(false)
    }
  }

  return <dialog ref={dialog} className="rename-dialog" aria-labelledby="rename-heading"
    onCancel={event => { event.preventDefault(); if (!saving) onClose() }}>
    <form onSubmit={save}>
      <h2 id="rename-heading">重命名对话</h2>
      <label htmlFor="conversation-title">对话名称</label>
      <input id="conversation-title" ref={input} value={draft} maxLength={120} required disabled={saving}
        onChange={event => { setDraft(event.target.value); setError('') }}
        onKeyDown={event => {
          if (event.key === 'Enter' && event.nativeEvent.isComposing) event.preventDefault()
        }} />
      {error && <p className="error" role="alert">{error}</p>}
      <div className="rename-actions">
        <button type="button" disabled={saving} onClick={onClose}>取消</button>
        <button className="rename-save" type="submit" disabled={!next || saving}>{saving ? '保存中…' : '保存'}</button>
      </div>
    </form>
  </dialog>
}

function App() {
  const [id, setId] = useState(() => new URLSearchParams(location.search).get('conversation'))
  const selectedId = useRef(id)
  const [history, setHistory] = useState<Summary[]>([])
  const [renaming, setRenaming] = useState<Summary | null>(null)
  const [conversation, setConversation] = useState<Conversation | null>(null)
  const [collapsed, setCollapsed] = useState(() => matchMedia(mobile).matches)
  const [menu, setMenu] = useState<Menu | null>(null)
  const [model, setModel] = useState<Model>(() => {
    const savedModel = localStorage.getItem('pisces-model')
    return models.find(option => option === savedModel) ?? models[0]
  })
  const [knowledgeDoc, selectKnowledgeDoc] = useState<KnowledgeDoc | null>(null)
  const [goal, setGoal] = useState('')
  const [files, setFiles] = useState<File[]>([])
  const [selectedFormats, setSelectedFormats] = useState<string[]>([])
  const [reportSources, setReportSources] = useState<string[]>([])
  const [reportMode, setReportMode] = useState<ReportMode | null>(null)
  const [supersedes, setSupersedes] = useState<Task | null>(null)
  const [readError, setReadError] = useState('')
  const [submitError, setSubmitError] = useState('')
  const [submissionStatus, setSubmissionStatus] = useState('')
  const [busy, setBusy] = useState(false)
  const [revision, setRevision] = useState(0)
  const submission = useRef<string | null>(null)
  const pendingAnswer = useRef<{ task: string; question: string } | null>(null)
  const submitting = useRef(false)
  const prompt = useRef<HTMLTextAreaElement>(null)
  const modelPicker = useRef<HTMLButtonElement>(null)
  const fileInput = useRef<HTMLInputElement>(null)
  const scrollArea = useRef<HTMLElement>(null)
  const scrollToLatest = useRef(true)
  const active = conversation?.tasks.at(-1)
  const waiting = active?.state.status === 'waiting_input'
  const canAttach = !waiting || (active?.state.kind !== 'report' && !active?.state.analysis_ready)
  const running = active?.state.status === 'running'
  const loading = Boolean(id && !conversation)
  const title = conversation?.title ?? (id ? '对话' : '新建对话')
  const evidenceTasks = (conversation?.tasks ?? []).filter(task => task.state.status === 'succeeded'
    && task.state.kind !== 'report' && (task.state.artifacts.length > 0
      || task.state.outputs?.some(output => output.tool === 'analyze_ocean_grid')))
  const latestEvidence = evidenceTasks.at(-1)

  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    let timer: ReturnType<typeof setTimeout>
    const isCurrent = () => !signal.aborted && selectedId.current === id
    async function refresh() {
      try {
        const [summaries, detail] = await Promise.allSettled([
          api<Summary[]>('/conversations', { signal }),
          id ? api<Conversation>(`/conversations/${id}`, { signal }) : null,
        ])
        if (!isCurrent()) return
        if (summaries.status === 'fulfilled') setHistory(summaries.value)
        if (detail.status === 'fulfilled') setConversation(detail.value)
        else if (detail.reason instanceof ApiError && detail.reason.status === 404) {
          setConversation(null)
          setConversationId(null)
          return
        }
        const failure = detail.status === 'rejected' ? detail.reason
          : summaries.status === 'rejected' ? summaries.reason : null
        setReadError(failure ? (failure as Error).message : '')
      } finally {
        if (isCurrent()) timer = setTimeout(refresh, 2000)
      }
    }
    void refresh()
    return () => { controller.abort(); clearTimeout(timer) }
  }, [id, revision])

  useEffect(() => {
    const closeOutside = (event: PointerEvent) => {
      if (!(event.target instanceof Element && event.target.closest('[data-menu]'))) setMenu(null)
    }
    const escape = (event: KeyboardEvent) => { if (event.key === 'Escape') setMenu(null) }
    const breakpoint = matchMedia(mobile)
    const resize = () => { setCollapsed(breakpoint.matches); setMenu(null) }
    document.addEventListener('pointerdown', closeOutside)
    document.addEventListener('keydown', escape)
    breakpoint.addEventListener('change', resize)
    return () => {
      document.removeEventListener('pointerdown', closeOutside)
      document.removeEventListener('keydown', escape)
      breakpoint.removeEventListener('change', resize)
    }
  }, [])

  useLayoutEffect(() => {
    if (!scrollArea.current || !scrollToLatest.current || loading) return
    scrollArea.current.scrollTop = scrollArea.current.scrollHeight
  }, [conversation, loading])

  useLayoutEffect(() => {
    if (!prompt.current) return
    prompt.current.style.height = 'auto'
    prompt.current.style.height = `${Math.min(prompt.current.scrollHeight, 140)}px`
  }, [goal])

  function setConversationId(value: string | null) {
    selectedId.current = value
    setId(value)
    const url = new URL(location.href)
    if (value) url.searchParams.set('conversation', value)
    else url.searchParams.delete('conversation')
    window.history.replaceState(null, '', url)
  }

  function select(value: string | null) {
    setMenu(null)
    if (matchMedia(mobile).matches) setCollapsed(true)
    if (value && value === id) return
    scrollToLatest.current = true
    setConversation(null)
    setGoal('')
    setFiles([])
    setSelectedFormats([])
    setSupersedes(null)
    setSubmitError('')
    setReadError('')
    submission.current = null
    pendingAnswer.current = null
    setConversationId(value)
    if (!value) prompt.current?.focus()
  }

  function changeFiles(next: File[]) {
    submission.current = null
    setFiles(next)
  }

  async function deleteConversation(item: Summary) {
    if (busy || !window.confirm(`删除「${item.title}」及其会话记录？此操作无法撤销。`)) return
    setBusy(true)
    setSubmitError('')
    try {
      await api<void>(`/conversations/${item.id}`, { method: 'DELETE' })
      setHistory(previous => previous.filter(entry => entry.id !== item.id))
      if (selectedId.current === item.id) select(null)
      setRevision(previous => previous + 1)
    } catch (error) {
      setSubmitError((error as Error).message)
    } finally {
      setBusy(false)
    }
  }

  async function renameConversation(item: Summary, name: string) {
    const updated = await api<Pick<Summary, 'id' | 'title'>>(`/conversations/${item.id}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ title: name }),
    })
    setHistory(previous => previous.map(entry => entry.id === updated.id ? { ...entry, title: updated.title } : entry))
    setConversation(previous => previous?.id === updated.id ? { ...previous, title: updated.title } : previous)
    setRevision(previous => previous + 1)
  }

  function toggleFormat(format: string) {
    submission.current = null
    setSelectedFormats(previous => previous.includes(format)
      ? previous.filter(item => item !== format) : [...previous, format])
  }

  async function continueFailedTask(task: Task) {
    if (!id || submitting.current) return
    submitting.current = true
    setBusy(true)
    setSubmitError('')
    try {
      await api(`/conversations/${id}/tasks/${task.id}/retry`, { method: 'POST' })
      scrollToLatest.current = true
      setRevision(previous => previous + 1)
    } catch (error) {
      setSubmitError((error as Error).message)
    } finally {
      submitting.current = false
      setBusy(false)
    }
  }

  function openReport(source: Task) {
    setReportSources([source.id])
    setReportMode(null)
    setMenu('report')
  }

  async function abandonQuestion(task: Task) {
    if (!id || busy) return
    setBusy(true)
    setSubmitError('')
    try {
      await api(`/conversations/${id}/tasks/${task.id}/abandon`, { method: 'POST' })
      setGoal('')
      setFiles([])
      submission.current = null
      pendingAnswer.current = null
      setRevision(previous => previous + 1)
    } catch (error) {
      setSubmitError((error as Error).message)
    } finally {
      setBusy(false)
    }
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!goal.trim() || submitting.current || running || loading) return
    submitting.current = true
    setBusy(true)
    setMenu(null)
    setSubmitError('')
    setSubmissionStatus('正在提交任务…')
    try {
      let conversationId = id
      if (!conversationId) {
        conversationId = (await api<{ id: string }>('/conversations', { method: 'POST' })).id
        setConversationId(conversationId)
      }
      const path = `/conversations/${conversationId}/tasks`
      if (!pendingAnswer.current && waiting && active?.state.question) {
        pendingAnswer.current = { task: active.id, question: active.state.question.id }
      }
      if (pendingAnswer.current) {
        const clarification = pendingAnswer.current
        if (files.length && canAttach) {
          const body = new FormData()
          body.append('question_id', clarification.question)
          body.append('answer', goal)
          files.forEach(file => body.append('files', file))
          submission.current ??= crypto.randomUUID()
          await uploadTask(`${path}/${clarification.task}/answers/uploads`, body, submission.current, setSubmissionStatus)
        } else {
          await api(`${path}/${clarification.task}/answers`, {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ question_id: clarification.question, answer: goal }),
          })
        }
      } else {
        const body = new FormData()
        body.append('goal', goal)
        if (knowledgeDoc) body.append('document_id', knowledgeDoc.id)
        body.append('model', model)
        body.append('formats', JSON.stringify(selectedFormats))
        if (supersedes) body.append('supersedes_task_id', supersedes.id)
        files.forEach(file => body.append('files', file))
        submission.current ??= crypto.randomUUID()
        if (files.length) await uploadTask(path, body, submission.current, setSubmissionStatus)
        else await api(path, { method: 'POST', headers: { 'Idempotency-Key': submission.current }, body })
      }
      submission.current = null
      pendingAnswer.current = null
      setGoal('')
      setFiles([])
      setSelectedFormats([])
      setSupersedes(null)
      scrollToLatest.current = true
      setRevision(previous => previous + 1)
    } catch (error) {
      setSubmitError((error as Error).message)
    } finally {
      submitting.current = false
      setBusy(false)
      setSubmissionStatus('')
    }
  }

  const reportRequest = useRef<{ signature: string; key: string } | null>(null)
  async function generateReport() {
    if (!id || running || waiting || submitting.current || !reportSources.length || !reportMode) return
    submitting.current = true
    setBusy(true)
    setSubmitError('')
    try {
      const body = JSON.stringify({ model, source_task_ids: [...reportSources].sort(), report_mode: reportMode })
      const signature = id + body
      if (reportRequest.current?.signature !== signature) {
        reportRequest.current = { signature, key: crypto.randomUUID() }
      }
      await api(`/conversations/${id}/reports`, {
        method: 'POST', headers: { 'Content-Type': 'application/json', 'Idempotency-Key': reportRequest.current.key },
        body,
      })
      reportRequest.current = null
      setMenu(null)
      scrollToLatest.current = true
      setRevision(previous => previous + 1)
    } catch (error) {
      setSubmitError((error as Error).message)
    } finally {
      submitting.current = false
      setBusy(false)
    }
  }

  function toggleMenu(value: Menu) {
    setMenu(previous => previous === value ? null : value)
  }

  return <div className={`app ${collapsed ? 'collapsed' : ''}`}>
    {!collapsed && <button className="sidebar-shade" type="button" aria-label="收起侧栏" onClick={() => { setCollapsed(true); setMenu(null) }} />}
    {!collapsed && <aside className="sidebar" aria-label="会话侧栏">
      <div className="brand-row">
        <button className="icon-btn" type="button" aria-label="收起侧栏" onClick={() => { setCollapsed(true); setMenu(null) }}><Icon name="collapse" /></button>
        <button className="new-chat" type="button" disabled={busy} onClick={() => select(null)}><Icon name="plus" />新建对话</button>
      </div>
      <h2 className="section-label">最近会话</h2>
      <nav className="history" aria-label="最近会话">
        {history.filter(item => item.status || item.id === id).map(item =>
          <div className={`history-row ${id === item.id ? 'active' : ''}`} key={item.id}>
            <button className="history-item" type="button" disabled={busy}
              aria-current={id === item.id ? 'page' : undefined} title={item.title} onClick={() => select(item.id)}>
              <Icon name="chat" /><span>{item.title}</span>
            </button>
            <button className="history-rename" type="button" disabled={busy}
              aria-label={`重命名：${item.title}`} title="重命名对话"
              onClick={() => setRenaming(item)}><Icon name="edit" /></button>
            <button className="history-delete" type="button" disabled={busy || item.status === 'running'}
              aria-label={`删除会话：${item.title}`} title={item.status === 'running' ? '任务运行中，暂不可删除' : '删除会话'}
              onClick={() => deleteConversation(item)}><Icon name="trash" /></button>
          </div>)}
      </nav>
      <svg className="waves" viewBox="0 0 330 230" preserveAspectRatio="none" aria-hidden="true">
        <path d="M0 48C60 22 107 97 170 66S264-1 330 25V230H0Z" fill="#b8dcf4" opacity=".65" />
        <path d="M0 98C63 70 111 120 181 89S273 42 330 54V230H0Z" fill="#a4d0ed" opacity=".55" />
      </svg>
      <div className="sidebar-bottom" data-menu>
        <button ref={modelPicker} className="settings-btn" type="button" aria-expanded={menu === 'settings'} onClick={() => toggleMenu('settings')}>
          <Icon name="settings" />模型选择<span className="selected-model" title={model}>{model}</span><Icon name="chevron" />
        </button>
        {menu === 'settings' && <div className="panel settings-panel" role="group" aria-label="新任务模型">
          <div className="model-options">
            {models.map(option => <button className="model-option" key={option} type="button"
              aria-pressed={model === option} disabled={busy} onClick={() => {
                if (option !== model) {
                  submission.current = null
                  setModel(option)
                  localStorage.setItem('pisces-model', option)
                }
                setMenu(null)
                modelPicker.current?.focus()
              }}>
              {option}{model === option && <Icon name="check" />}
            </button>)}
          </div>
          {waiting && active && <small>当前补参沿用 {active.model}</small>}
        </div>}
      </div>
    </aside>}

    <main className="workspace">
      <header className="header">
        {collapsed && <button className="icon-btn" type="button" aria-label="展开侧栏" onClick={() => setCollapsed(false)}><Icon name="sidebar" /></button>}
        <h1 title={title}>{title}</h1>
        {conversation && <button className="icon-btn" type="button" disabled={busy} aria-label="重命名当前对话"
          title="重命名对话" onClick={() => setRenaming(conversation)}><Icon name="edit" /></button>}
        <button className="files-btn" data-menu type="button" aria-expanded={menu === 'knowledge'} onClick={() => toggleMenu('knowledge')}>{knowledgeDoc ? '只查 '+knowledgeDoc.name : '知识库'}</button>
        {latestEvidence && <button className="files-btn" type="button" data-menu disabled={busy || running || waiting}
          aria-expanded={menu === 'report'} aria-controls="report-options" onClick={() => {
            if (menu === 'report') setMenu(null)
            else openReport(latestEvidence)
          }}>生成结论报告<Icon name="chevron" /></button>}
        <button className="files-btn" type="button" data-menu aria-expanded={menu === 'files'} onClick={() => toggleMenu('files')}>
          <Icon name="file" />文件<Icon name="chevron" />
        </button>
      </header>
      {menu === 'knowledge' && <KnowledgePanel selected={knowledgeDoc} select={selectKnowledgeDoc} />}
      {menu === 'files' && <FilePanel conversation={conversation} close={() => setMenu(null)} />}
      {menu === 'report' && <form id="report-options" className="panel file-panel report-sources" aria-label="结论报告选项"
        data-menu onSubmit={event => { event.preventDefault(); void generateReport() }}>
        <fieldset disabled={busy || running || waiting}>
          <legend>报告模式</legend>
          <label><input name="report-mode" type="radio" checked={reportMode === 'brief'}
            onChange={() => setReportMode('brief')} />短摘要</label>
          <label><input name="report-mode" type="radio" checked={reportMode === 'full'}
            onChange={() => setReportMode('full')} />完整分析</label>
        </fieldset>
        <fieldset disabled={busy || running || waiting}>
          <legend>分析来源</legend>
          {evidenceTasks.map(task => <label key={task.id}>
            <input type="checkbox" checked={reportSources.includes(task.id)}
              disabled={reportSources.length >= 12 && !reportSources.includes(task.id)}
              onChange={event => {
                const checked = event.currentTarget.checked
                setReportSources(previous => checked ? [...previous, task.id] : previous.filter(id => id !== task.id))
              }} />{task.state.goal}
          </label>)}
        </fieldset>
        <button className="continue-task" type="submit" disabled={busy || running || waiting || !reportSources.length || !reportMode}>
          按所选分析出报
        </button>
      </form>}
      <section className="scroll-area" ref={scrollArea} aria-label="对话内容"
        onScroll={event => {
          const { scrollHeight, scrollTop, clientHeight } = event.currentTarget
          scrollToLatest.current = scrollHeight - scrollTop - clientHeight < 48
        }}>
        <div className="conversation" key={id ?? 'new'}>
          {loading && !readError && <div className="empty-state" role="status">正在加载对话…</div>}
          {!loading && !conversation?.tasks.length && <div className="empty-state">
            <Icon name="logo" /><h2>开始探索海洋数据</h2><p>上传数据，或告诉我你想分析什么。</p>
          </div>}
          {conversation?.tasks.map(task => <TaskMessages task={task} id={conversation.id} key={task.id}
            onReport={!busy && !running && !waiting && latestEvidence && (evidenceTasks.includes(task) || task.state.report_prompt)
              ? () => openReport(task.state.report_prompt ? latestEvidence : task) : undefined}
            onContinue={task.state.kind !== 'report' && task.id === active?.id && !busy && !loading &&
              ['failed', 'blocked', 'interrupted'].includes(task.state.status) ? () => continueFailedTask(task) : undefined}
            onAbandon={task.id === active?.id && waiting && !busy ? () => abandonQuestion(task) : undefined}
            onRecompute={!busy && !running && !waiting && evidenceTasks.includes(task) ? () => {
              setSupersedes(task)
              if (!goal.trim()) setGoal(task.state.goal)
              submission.current = null
              prompt.current?.focus()
            } : undefined} />)}
        </div>
      </section>
      <div className="composer-region">
        <div className="composer-wrap">
          {(readError || submitError) && <div className="error composer-error" role="alert">{submitError || readError}</div>}
          {submissionStatus && <div className="status composer-status" role="status">{submissionStatus}</div>}
          {(supersedes || files.length > 0 || selectedFormats.length > 0) && <div className="attachments">
            {supersedes && <button className="chip" type="button" disabled={busy || running}
              onClick={() => { setSupersedes(null); submission.current = null }}>
              <span>更正：{supersedes.state.goal}</span><Icon name="close" />
            </button>}
            {files.map(file => <button className="chip" type="button" disabled={busy || running} key={file.name}
              onClick={() => changeFiles(files.filter(item => item !== file))} aria-label={`移除 ${file.name}`}>
              <span>{file.name}</span><Icon name="close" />
            </button>)}
            {selectedFormats.map(format => <button className="chip" type="button" disabled={busy || running} key={format}
              onClick={() => toggleFormat(format)} aria-label={`移除 ${format.toUpperCase()}`}>
              输出：{format.toUpperCase()}<Icon name="close" />
            </button>)}
          </div>}
          <form className="composer" onSubmit={submit}>
            <button className="icon-btn add-btn" type="button" aria-label="添加数据或指定格式" data-menu
              aria-expanded={menu === 'add'} disabled={busy || running || !canAttach || loading} onClick={() => toggleMenu('add')}>
              <Icon name="plus" />
            </button>
            <textarea ref={prompt} rows={1} value={goal} maxLength={1500} disabled={busy || running || loading}
              aria-label={waiting ? '回复补充问题' : '分析目标'} placeholder={waiting ? '回复补充问题…' : running ? '任务执行中…' : id ? '继续提问…' : '输入分析目标…'}
              onChange={event => { submission.current = null; pendingAnswer.current = null; setGoal(event.currentTarget.value) }}
              onKeyDown={event => {
                if (event.key !== 'Enter' || event.shiftKey || event.nativeEvent.isComposing || event.keyCode === 229) return
                event.preventDefault()
                event.currentTarget.form?.requestSubmit()
              }} />
            <button className="icon-btn send-btn" type="submit" aria-label="发送" disabled={busy || running || loading || !goal.trim()}>
              <Icon name="send" />
            </button>
          </form>
          {menu === 'add' && <div className="panel add-panel" data-menu>
            <button className="upload" type="button" onClick={() => fileInput.current?.click()}><Icon name="upload" />上传数据</button>
            {!waiting && <><small>指定输出格式</small>
            <div className="format-row">{formats.map(format => <button type="button" key={format}
              aria-pressed={selectedFormats.includes(format)} onClick={() => toggleFormat(format)}>{format.toUpperCase()}</button>)}</div></>}
          </div>}
          <input ref={fileInput} type="file" accept={uploadFormats.join(',')} multiple hidden onChange={event => {
            const input = event.currentTarget
            const next = new Map(files.map(file => [file.name, file]))
            for (const file of Array.from(input.files ?? [])) next.set(file.name, file)
            const selected = [...next.values()]
            const issue = uploadIssue(selected)
            setSubmitError(issue)
            if (!issue) changeFiles(selected)
            input.value = ''
            setMenu(null)
            prompt.current?.focus()
          }} />
        </div>
      </div>
    </main>
    {renaming && <RenameDialog title={renaming.title} onClose={() => setRenaming(null)}
      onSave={name => renameConversation(renaming, name)} />}
  </div>
}

createRoot(document.getElementById('root')!).render(<App />)
