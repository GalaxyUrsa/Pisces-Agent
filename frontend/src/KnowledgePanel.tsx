import { useEffect, useState } from 'react'

export type KnowledgeDoc = { id: string; version: string; name: string; status: string
  meta: { records: number; pages?: number; encoding?: string; gaps: string[]; sample?: string[] } }

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch('/v1/knowledge/documents' + path, init)
  if (!response.ok) throw Error((await response.json()).detail || '知识库请求失败')
  return response.json()
}

export function KnowledgePanel({ selected, select }: { selected: KnowledgeDoc | null; select: (doc: KnowledgeDoc | null) => void }) {
  const [docs, setDocs] = useState<KnowledgeDoc[]>([])
  const [file, setFile] = useState<File | null>(null)
  const [target, setTarget] = useState('')
  const [encoding, setEncoding] = useState('')
  const [product, setProduct] = useState('')
  const [header, setHeader] = useState(1)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [sample, setSample] = useState('')
  useEffect(() => {
    let alive = true
    const refresh = () => request<KnowledgeDoc[]>('').then(rows => { if (alive) setDocs(rows) })
      .catch(e => { if (alive) setError(e.message) })
    void refresh()
    const interval = setInterval(refresh, 4000)
    return () => { alive = false; clearInterval(interval) }
  }, [])
  useEffect(() => {
    let alive = true
    setSample('')
    if (file && /\.(txt|csv|json)$/i.test(file.name)) void file.slice(0, 2500).arrayBuffer().then(bytes => {
      let text: string
      try { text = new TextDecoder(encoding || 'utf-8', { fatal: !encoding }).decode(bytes, {stream:true}) }
      catch { text = new TextDecoder('gb18030').decode(bytes) }
      if (alive) setSample(text.slice(0, 550))
    })
    return () => { alive = false }
  }, [file, encoding])
  async function ingest() {
    if (!file || busy) return
    setError(''); setBusy(true)
    try {
      const form = new FormData()
      form.append('file', file)
      if (target) form.append('document_id', target)
      if (encoding) form.append('encoding', encoding === 'utf-8' ? 'utf-8-sig' : encoding)
      form.append('header', String(header))
      if (product.trim()) form.append('product',product.trim())
      const doc = await request<KnowledgeDoc>('', { method:'POST', body:form })
      setDocs(await request<KnowledgeDoc[]>('')); select(doc); setTarget(''); setProduct(''); setFile(null)
    } catch (e) { setError(String(e)) } finally { setBusy(false) }
  }
  return <section data-menu className="panel file-panel knowledge-panel" aria-label="共享知识库">
    <h2>共享知识库</h2>
    <label onDragOver={e => e.preventDefault()} onDrop={e => { e.preventDefault(); setFile(e.dataTransfer.files[0] || null) }}>
      拖入或选择文档（PDF、DOCX、JSON、CSV、TXT，最多 25 MB）
      <input type="file" accept=".pdf,.docx,.json,.csv,.txt" onChange={e => setFile(e.target.files?.[0] || null)} />
    </label>
    {file && <fieldset disabled={busy}><legend>{file.name}</legend>
      <label>导入方式<select value={target} onChange={e => setTarget(e.target.value)}>
        <option value="">新文档</option>{docs.map(d => <option key={d.id} value={d.id}>作为 {d.name} 的新版</option>)}</select></label>
      <label>产品名或 ID（选填）<input value={product} maxLength={120} onChange={e => setProduct(e.target.value)} /></label>
      {/\.(txt|csv|json)$/i.test(file.name) && <label>编码<select value={encoding} onChange={e => setEncoding(e.target.value)}>
        <option value="">自动识别</option>{['utf-8','gb18030','utf-16'].map(e => <option key={e}>{e}</option>)}</select></label>}
      {/\.csv$/i.test(file.name) && <label>表头记录号（0 表示无表头）<input type="number" min="0" value={header}
        onChange={e => setHeader(Number(e.target.value))} /></label>}
      {sample && <pre>{sample}</pre>}
      <button type="button" onClick={ingest}>{busy ? '正在解析并建立索引…' : '加入知识库'}</button>
    </fieldset>}
    <label>问答范围<select value={selected?.id || ''} onChange={e => select(docs.find(d => d.id === e.target.value) || null)}>
      <option value="">全部资料</option>{docs.map(d => <option key={d.id} value={d.id}>{d.name} · {d.version.slice(0,6)}</option>)}</select></label>
    {docs.map(d => <details key={d.id}><summary>{d.name} · {d.status}</summary>
      <p>{d.meta.pages ? d.meta.pages+' 页 · ' : ''}{d.meta.records} 条记录 {d.meta.encoding}</p>
      {d.meta.gaps.map(g => <p key={g}>{g}</p>)}
      {d.status !== '语义检索就绪' && <button onClick={() => request('/'+d.id+'/retry',{method:'POST'}).catch(e=>setError(e.message))}>续建语义索引</button>}
    </details>)}
    {error && <p role="alert">{error}</p>}
  </section>
}
