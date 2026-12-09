import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { api, isElectron } from '../api'
import { CARD_TEMPLATES } from '@engine/templates/cardTemplates'
import Timeline from './Timeline'
import PreviewPlayer from './PreviewPlayer'
import type { Project, Selection, EditPlan } from '../types'

type LeftTab = 'media' | 'audio' | 'text' | 'sticker' | 'fx' | 'transition' | 'filter' | 'adjust'

const TABS: { id: LeftTab; ico: string; label: string; todo?: boolean }[] = [
  { id: 'media', ico: '🎬', label: '媒體' },
  { id: 'audio', ico: '🎵', label: '音訊' },
  { id: 'text', ico: 'T', label: '文字' },
  { id: 'sticker', ico: '😀', label: '貼圖', todo: true },
  { id: 'fx', ico: '✨', label: '特效', todo: true },
  { id: 'transition', ico: '⇄', label: '轉場', todo: true },
  { id: 'filter', ico: '🎨', label: '濾鏡', todo: true },
  { id: 'adjust', ico: '⚙', label: '調整', todo: true }
]

export default function Editor({ initial, onBack }: { initial: Project; onBack: () => void }): React.JSX.Element {
  const [project, setProject] = useState<Project>(initial)
  const [plan, setPlan] = useState<EditPlan | undefined>(initial.plan)
  const [selection, setSelection] = useState<Selection>(null)
  const [leftTab, setLeftTab] = useState<LeftTab>('media')
  const [currentTime, setCurrentTime] = useState(0)
  const [playing, setPlaying] = useState(false)
  const [pxPerSec, setPxPerSec] = useState(46)
  const [dirty, setDirty] = useState(false)
  const [aiOpen, setAiOpen] = useState(!initial.plan)
  const [aiRunning, setAiRunning] = useState(false)
  const [exportOpen, setExportOpen] = useState(false)
  const [progress, setProgress] = useState<{ stage: string; pct?: number } | null>(null)
  const [error, setError] = useState<string | null>(null)

  const undoStack = useRef<EditPlan[]>([])
  const redoStack = useRef<EditPlan[]>([])

  useEffect(() => api.onAutoCutProgress(setProgress), [])

  const totalDur = useMemo(
    () => plan?.segments.reduce((a, s) => a + (s.out - s.in) / (s.speed || 1), 0) ?? 0,
    [plan]
  )

  // ── plan 修改（含復原紀錄）；只寫專案 JSON，絕不觸發渲染 ──
  const updatePlan = useCallback((fn: (p: EditPlan) => EditPlan) => {
    setPlan((prev) => {
      if (!prev) return prev
      undoStack.current.push(structuredClone(prev))
      if (undoStack.current.length > 80) undoStack.current.shift()
      redoStack.current = []
      const next = fn(structuredClone(prev))
      setDirty(true)
      return next
    })
  }, [])

  const undo = useCallback(() => {
    const prev = undoStack.current.pop()
    if (!prev) return
    setPlan((cur) => { if (cur) redoStack.current.push(structuredClone(cur)); return prev })
    setDirty(true)
  }, [])

  const redo = useCallback(() => {
    const next = redoStack.current.pop()
    if (!next) return
    setPlan((cur) => { if (cur) undoStack.current.push(structuredClone(cur)); return next })
    setDirty(true)
  }, [])

  // 自動存專案 JSON（輕量，非渲染）
  useEffect(() => {
    const h = setTimeout(() => { api.saveProject({ ...project, plan }) }, 700)
    return () => clearTimeout(h)
  }, [project, plan])

  // ── 分割（播放頭處切開影片段）──
  const splitAtPlayhead = useCallback(() => {
    if (!plan) return
    updatePlan((p) => {
      let acc = 0
      for (let i = 0; i < p.segments.length; i++) {
        const s = p.segments[i]
        const dur = (s.out - s.in) / (s.speed || 1)
        if (currentTime > acc + 0.08 && currentTime < acc + dur - 0.08) {
          const srcT = s.in + (currentTime - acc) * (s.speed || 1)
          const right = { ...structuredClone(s), id: `seg-${Date.now().toString(36)}`, in: srcT }
          s.out = srcT
          p.segments.splice(i + 1, 0, right)
          break
        }
        acc += dur
      }
      return p
    })
  }, [plan, currentTime, updatePlan])

  const deleteSelection = useCallback(() => {
    if (!selection) return
    updatePlan((p) => {
      if (selection.type === 'segment') p.segments = p.segments.filter((s) => s.id !== selection.id)
      else if (selection.type === 'subtitle') p.subtitles = p.subtitles.filter((s) => s.id !== selection.id)
      else if (selection.type === 'card') p.cards = p.cards.filter((c) => c.id !== selection.id)
      else if (selection.type === 'music') p.music = undefined
      return p
    })
    setSelection(null)
  }, [selection, updatePlan])

  // ── 鍵盤快捷鍵 ──
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement).tagName
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return
      if (e.code === 'Space') { e.preventDefault(); setPlaying((p) => !p) }
      else if (e.key === 'Backspace' || e.key === 'Delete') deleteSelection()
      else if ((e.metaKey || e.ctrlKey) && e.key === 'z' && !e.shiftKey) { e.preventDefault(); undo() }
      else if ((e.metaKey || e.ctrlKey) && ((e.key === 'z' && e.shiftKey) || e.key === 'y')) { e.preventDefault(); redo() }
      else if (e.key === 'b' || e.key === 'B') splitAtPlayhead()
      else if (e.key === 'ArrowLeft') setCurrentTime((t) => Math.max(0, t - (e.shiftKey ? 1 : 1 / 30)))
      else if (e.key === 'ArrowRight') setCurrentTime((t) => Math.min(totalDur, t + (e.shiftKey ? 1 : 1 / 30)))
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [deleteSelection, undo, redo, splitAtPlayhead, totalDur])

  // ── 素材匯入 ──
  const importFiles = useCallback(async (files: File[]) => {
    const next = { ...project, materials: [...project.materials] }
    for (const file of files) {
      const path = api.getPathForFile(file)
      if (next.materials.some((m) => m.path === path)) continue
      try {
        const info = await api.probeMaterial(path)
        next.materials.push({ path, name: file.name, ...info })
      } catch { next.materials.push({ path, name: file.name, kind: '無法讀取' }) }
    }
    setProject(next)
  }, [project])

  // 空 plan 建立（手動剪輯路線，不經 AI）
  const ensurePlan = useCallback((): void => {
    if (plan) return
    const [w, h] = project.aspect === '9:16' ? [1080, 1920] : project.aspect === '1:1' ? [1080, 1080] : [1920, 1080]
    setPlan({
      version: 2, brief: project.brief, mode: project.mode, theme: 'podcast-clean',
      output: { aspect: project.aspect, width: w, height: h, fps: 30, fit: 'pad' },
      segments: [], subtitles: [], cards: []
    })
  }, [plan, project])

  const addToTimeline = useCallback((path: string, durationSec?: number) => {
    ensurePlan()
    setDirty(true)
    setPlan((prev) => {
      if (!prev) return prev
      undoStack.current.push(structuredClone(prev))
      const next = structuredClone(prev)
      next.segments.push({
        id: `seg-${Date.now().toString(36)}`, src: path,
        in: 0, out: Math.max(0.5, durationSec ?? 5),
        transition: 'cut', speed: 1, volume: 1
      })
      return next
    })
  }, [ensurePlan])

  const setAsMusic = useCallback((path: string) => {
    ensurePlan()
    updatePlan((p) => { p.music = { src: path, volume: 0.8, duckUnderSpeech: true }; return p })
  }, [ensurePlan, updatePlan])

  const addText = useCallback((tplId?: string) => {
    ensurePlan()
    updatePlan((p) => {
      const id = `card-${Date.now().toString(36)}`
      p.cards.push({ id, start: currentTime, end: currentTime + 2, text: '新增文字', kind: 'emphasis', animation: 'pop', template: tplId })
      setTimeout(() => setSelection({ type: 'card', id }), 0)
      return p
    })
  }, [ensurePlan, updatePlan, currentTime])

  const applyTemplate = useCallback((tplId: string) => {
    if (selection?.type === 'subtitle' || selection?.type === 'card') {
      updatePlan((p) => {
        if (selection.type === 'subtitle') { const s = p.subtitles.find((x) => x.id === selection.id); if (s) s.template = tplId }
        else { const c = p.cards.find((x) => x.id === selection.id); if (c) c.template = tplId }
        return p
      })
    } else addText(tplId)
  }, [selection, updatePlan, addText])

  // ── 口述剪輯（AI 排時間軸，不渲染）──
  const runAI = useCallback(async () => {
    setError(null); setAiRunning(true); setProgress({ stage: '準備中', pct: 0 })
    try {
      await api.saveProject({ ...project, plan })
      const updated = await api.runAutoCut(project.id)
      setProject(updated)
      if (plan) undoStack.current.push(structuredClone(plan))
      setPlan(updated.plan)
      setDirty(true)
      setCurrentTime(0)
      setAiOpen(false)
    } catch (e) { setError(String(e)) } finally { setAiRunning(false) }
  }, [project, plan])

  // ── 匯出（唯一會渲染的地方）──
  const doExport = useCallback(async () => {
    if (!plan) return
    setError(null); setAiRunning(true); setProgress({ stage: '開始匯出', pct: 0 })
    try {
      const updated = await api.renderPlan(project.id, plan)
      setProject(updated)
      setDirty(false)
    } catch (e) { setError(String(e)) } finally { setAiRunning(false) }
  }, [plan, project.id])

  return (
    <div style={{ height: '100vh', display: 'flex', flexDirection: 'column', background: 'var(--bg)' }}>
      {/* 頂列 */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '7px 12px', background: 'var(--bg-2)', borderBottom: '1px solid var(--line)', flex: 'none' }}>
        <button className="ghost" onClick={async () => { await api.saveProject({ ...project, plan }); onBack() }}>←</button>
        <span style={{ fontSize: 15 }}>🧌</span>
        <input value={project.name} onChange={(e) => setProject({ ...project, name: e.target.value })}
          style={{ width: 180, background: 'transparent', border: 'none', fontWeight: 700, fontSize: 14 }} />
        <span className="chip">{project.aspect}</span>
        {dirty && <span className="chip" style={{ color: 'var(--accent)' }}>未匯出變更</span>}
        <div style={{ marginLeft: 'auto', display: 'flex', gap: 8, alignItems: 'center' }}>
          {aiRunning && progress && <span style={{ fontSize: 12, color: 'var(--accent)' }}>{progress.stage} {progress.pct != null ? `${progress.pct}%` : ''}</span>}
          <button className="accent" disabled={!plan?.segments.length || aiRunning} onClick={() => setExportOpen(true)}>⬆ 匯出</button>
        </div>
      </div>

      {/* 主區 */}
      <div style={{ flex: 1, display: 'flex', minHeight: 0 }}>
        {/* 左面板 */}
        <div style={{ width: 330, flex: 'none', borderRight: '1px solid var(--line)', background: 'var(--bg-2)', display: 'flex', flexDirection: 'column', minHeight: 0 }}>
          <div className="tabbar">
            {TABS.map((t) => (
              <div key={t.id} className={`tab ${leftTab === t.id ? 'active' : ''}`} onClick={() => setLeftTab(t.id)}>
                <span className="ico">{t.ico}</span>{t.label}
              </div>
            ))}
          </div>
          <div style={{ flex: 1, overflow: 'auto', padding: 12 }}>
            {leftTab === 'media' && (
              <MediaPanel project={project} importFiles={importFiles} addToTimeline={addToTimeline} setAsMusic={setAsMusic}
                removeMaterial={(path) => setProject({ ...project, materials: project.materials.filter((m) => m.path !== path) })} />
            )}
            {leftTab === 'audio' && (
              <AudioPanel project={project} plan={plan} setAsMusic={setAsMusic} updatePlan={updatePlan} />
            )}
            {leftTab === 'text' && (
              <div>
                <button className="accent" style={{ width: '100%', marginBottom: 12 }} onClick={() => addText()}>＋ 新增文字</button>
                <div style={{ fontSize: 12, color: 'var(--text-3)', marginBottom: 8 }}>
                  {selection?.type === 'subtitle' || selection?.type === 'card' ? '點選範本 → 套用到選取的文字' : '點選範本 → 在播放頭處新增文字'}
                </div>
                <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8 }}>
                  {CARD_TEMPLATES.map((t) => (
                    <div key={t.id} className="tpl" onClick={() => applyTemplate(t.id)} title={t.desc}>
                      <div style={{ background: t.previewBg, padding: '13px 4px', textAlign: 'center' }}>
                        <span style={{ color: t.previewColor, fontWeight: 800, fontSize: 12, textShadow: `1px 1px 0 ${t.previewBorder}` }}>字卡範例</span>
                      </div>
                      <div style={{ padding: '4px 7px', fontSize: 11 }}>{t.name} <span style={{ color: 'var(--text-3)' }}>{t.category}</span></div>
                    </div>
                  ))}
                </div>
              </div>
            )}
            {['sticker', 'fx', 'transition', 'filter', 'adjust'].includes(leftTab) && (
              <div style={{ textAlign: 'center', color: 'var(--text-3)', paddingTop: 60 }}>
                <div style={{ fontSize: 34 }}>🚧</div>
                <div style={{ marginTop: 8 }}>「{TABS.find((t) => t.id === leftTab)?.label}」規劃中</div>
                <div style={{ fontSize: 11, marginTop: 4 }}>Phase 2 加入</div>
              </div>
            )}
          </div>
        </div>

        {/* 播放器區 */}
        <div style={{ flex: 1, display: 'flex', flexDirection: 'column', minWidth: 0, position: 'relative' }}>
          <div style={{ flex: 1, minHeight: 0, padding: 14 }}>
            <PreviewPlayer plan={plan} currentTime={currentTime} playing={playing}
              onTime={setCurrentTime} onPlayEnd={() => setPlaying(false)} />
          </div>
          {/* 播放控制 */}
          <div style={{ display: 'flex', alignItems: 'center', gap: 10, padding: '6px 16px 10px', flex: 'none' }}>
            <span style={{ fontSize: 12, color: 'var(--text-2)', fontVariantNumeric: 'tabular-nums' }}>
              {fmtTime(currentTime)} <span style={{ color: 'var(--text-3)' }}>/ {fmtTime(totalDur)}</span>
            </span>
            <div style={{ flex: 1 }} />
            <button className="icon" onClick={() => setCurrentTime(0)}>⏮</button>
            <button className="icon" style={{ fontSize: 20 }} onClick={() => setPlaying((p) => !p)}>{playing ? '⏸' : '▶'}</button>
            <button className="icon" onClick={() => setCurrentTime(totalDur)}>⏭</button>
            <div style={{ flex: 1 }} />
            <span className="chip">{project.aspect}</span>
          </div>
          {error && <div style={{ position: 'absolute', top: 10, left: '50%', transform: 'translateX(-50%)', background: 'var(--bg-3)', border: '1px solid var(--danger)', color: 'var(--danger)', borderRadius: 8, padding: '6px 14px', fontSize: 12, maxWidth: '80%', zIndex: 30 }}>{error}</div>}

          {/* 智慧剪輯助理（口述剪輯）*/}
          {!aiOpen && (
            <div className="ai-bubble" onClick={() => setAiOpen(true)}>🧌 智慧剪輯助理</div>
          )}
          {aiOpen && (
            <div style={{ position: 'absolute', right: 18, bottom: 14, width: 320, background: 'var(--bg-2)', border: '1px solid var(--line)', borderRadius: 12, padding: 14, zIndex: 25, boxShadow: '0 8px 30px rgba(0,0,0,.55)' }}>
              <div style={{ display: 'flex', alignItems: 'center', marginBottom: 8 }}>
                <span style={{ fontWeight: 700 }}>🧌 智慧剪輯助理</span>
                <button className="ghost" style={{ marginLeft: 'auto', padding: '2px 8px' }} onClick={() => setAiOpen(false)}>✕</button>
              </div>
              <div style={{ fontSize: 12, color: 'var(--text-2)', marginBottom: 8 }}>口述你要的影片，AI 會把時間軸排好（不會自動匯出，你可以再編輯）</div>
              <textarea rows={4} value={project.brief} onChange={(e) => setProject({ ...project, brief: e.target.value })}
                placeholder="例：剪一支 30 秒開箱短片，開場放最有動感的畫面，字幕活潑、配輕快音樂"
                style={{ width: '100%', marginBottom: 8 }} />
              <button className="accent" style={{ width: '100%' }}
                disabled={aiRunning || !project.brief.trim() || !project.materials.some((m) => m.kind === '影片')}
                onClick={runAI}>
                {aiRunning ? `${progress?.stage ?? '執行中'}…` : plan?.segments.length ? '重新排片（覆蓋時間軸）' : '開始口述剪輯'}
              </button>
              {!isElectron && <div style={{ fontSize: 11, color: 'var(--danger)', marginTop: 6 }}>瀏覽器預覽模式無法執行 AI</div>}
            </div>
          )}
        </div>

        {/* 右側詳細資料 */}
        <div style={{ width: 264, flex: 'none', borderLeft: '1px solid var(--line)', background: 'var(--bg-2)', overflow: 'auto', padding: 14 }}>
          <Inspector plan={plan} selection={selection} project={project} updatePlan={updatePlan} clearSelection={() => setSelection(null)} />
        </div>
      </div>

      {/* 時間軸工具列 */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 4, padding: '4px 10px', borderTop: '1px solid var(--line)', background: 'var(--bg-2)', flex: 'none' }}>
        <button className="icon" title="復原 ⌘Z" onClick={undo}>↩</button>
        <button className="icon" title="重做 ⇧⌘Z" onClick={redo}>↪</button>
        <div style={{ width: 1, height: 18, background: 'var(--line)', margin: '0 4px' }} />
        <button className="icon" title="分割 B" onClick={splitAtPlayhead}>▚</button>
        <button className="icon" title="刪除 ⌫" onClick={deleteSelection}>🗑</button>
        <div style={{ flex: 1 }} />
        <span style={{ fontSize: 11, color: 'var(--text-3)' }}>空白鍵播放 · B 分割 · ⌫ 刪除 · ⌘Z 復原</span>
        <div style={{ width: 1, height: 18, background: 'var(--line)', margin: '0 6px' }} />
        🔍 <input type="range" min={12} max={140} value={pxPerSec} onChange={(e) => setPxPerSec(Number(e.target.value))} style={{ width: 110 }} />
      </div>

      {/* 時間軸 */}
      <div style={{ height: 210, flex: 'none', background: 'var(--bg)' }}>
        <Timeline plan={plan} selection={selection} onSelect={setSelection}
          currentTime={currentTime} onSeek={setCurrentTime}
          pxPerSec={pxPerSec} updatePlan={updatePlan} materials={project.materials} />
      </div>

      {/* 匯出對話框 */}
      {exportOpen && (
        <div className="modal-mask" onClick={() => !aiRunning && setExportOpen(false)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <h3 style={{ margin: '0 0 12px' }}>匯出影片</h3>
            {([['解析度', plan ? `${plan.output.width}×${plan.output.height}` : '—'], ['幀率', `${plan?.output.fps ?? 30} fps`], ['總長', fmtTime(totalDur)], ['格式', 'MP4（H.264 + AAC）']] as const).map(([k, v]) => (
              <div key={k} style={{ display: 'flex', justifyContent: 'space-between', padding: '6px 0', borderBottom: '1px solid var(--line)', fontSize: 13 }}>
                <span style={{ color: 'var(--text-2)' }}>{k}</span><span>{v}</span>
              </div>
            ))}
            {aiRunning && progress && (
              <div style={{ marginTop: 14 }}>
                <div style={{ fontSize: 12, marginBottom: 6 }}>{progress.stage} {progress.pct != null ? `${progress.pct}%` : ''}</div>
                <div style={{ height: 6, background: 'var(--bg-3)', borderRadius: 3, overflow: 'hidden' }}>
                  <div style={{ height: '100%', width: `${progress.pct ?? 0}%`, background: 'var(--accent)', transition: 'width .3s' }} />
                </div>
              </div>
            )}
            {!aiRunning && project.lastRender && !dirty && (
              <div style={{ marginTop: 12, fontSize: 12, color: 'var(--accent)' }}>
                ✓ 已匯出：{project.lastRender.videoPath.split('/').pop()}
              </div>
            )}
            <div style={{ display: 'flex', gap: 8, marginTop: 16, justifyContent: 'flex-end' }}>
              {project.lastRender && (
                <button onClick={() => api.showInFolder(project.lastRender!.videoPath)}>開啟資料夾</button>
              )}
              <button onClick={() => setExportOpen(false)} disabled={aiRunning}>關閉</button>
              <button className="accent" disabled={aiRunning || !plan?.segments.length} onClick={doExport}>
                {aiRunning ? '匯出中…' : '開始匯出'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

// ── 媒體面板 ──
function MediaPanel({ project, importFiles, addToTimeline, setAsMusic, removeMaterial }: {
  project: Project
  importFiles: (files: File[]) => void
  addToTimeline: (path: string, dur?: number) => void
  setAsMusic: (path: string) => void
  removeMaterial: (path: string) => void
}): React.JSX.Element {
  return (
    <div>
      <div
        onDragOver={(e) => e.preventDefault()}
        onDrop={(e) => { e.preventDefault(); importFiles(Array.from(e.dataTransfer.files)) }}
        style={{ border: '1px dashed var(--text-3)', borderRadius: 10, padding: '26px 12px', textAlign: 'center', color: 'var(--text-2)', marginBottom: 12, fontSize: 12 }}
      >
        <div style={{ fontSize: 20, marginBottom: 4 }}>⊕ 匯入</div>
        將影片、照片和音訊檔案拖放到這裡
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8 }}>
        {project.materials.map((m) => (
          <div key={m.path} className="asset">
            <div style={{ height: 60, display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 22, background: 'var(--bg-4)' }}>
              {m.kind === '影片' ? '🎞️' : m.kind === '音訊' ? '🎵' : '🖼️'}
            </div>
            <div style={{ padding: '4px 7px', fontSize: 11, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
              {m.name}
              <div style={{ color: 'var(--text-3)', display: 'flex', justifyContent: 'space-between' }}>
                <span>{m.durationSec ? `${m.durationSec.toFixed(0)}s` : m.kind}</span>
                <span style={{ cursor: 'pointer' }} onClick={() => removeMaterial(m.path)}>✕</span>
              </div>
            </div>
            <div className="add" title={m.kind === '音訊' ? '設為配樂' : '加入時間軸'}
              onClick={() => (m.kind === '音訊' ? setAsMusic(m.path) : addToTimeline(m.path, m.durationSec))}>＋</div>
          </div>
        ))}
      </div>
      {project.materials.length === 0 && <div style={{ fontSize: 12, color: 'var(--text-3)', textAlign: 'center' }}>還沒有素材</div>}
    </div>
  )
}

// ── 音訊面板 ──
function AudioPanel({ project, plan, setAsMusic, updatePlan }: {
  project: Project
  plan?: EditPlan
  setAsMusic: (path: string) => void
  updatePlan: (fn: (p: EditPlan) => EditPlan) => void
}): React.JSX.Element {
  const audios = project.materials.filter((m) => m.kind === '音訊')
  return (
    <div>
      <div style={{ fontWeight: 700, marginBottom: 8 }}>配樂</div>
      {audios.map((m) => (
        <div key={m.path} style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '7px 8px', borderRadius: 8, background: plan?.music?.src === m.path ? 'var(--bg-4)' : 'transparent', marginBottom: 4 }}>
          <span>🎵</span>
          <span style={{ flex: 1, fontSize: 12, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{m.name}</span>
          {plan?.music?.src === m.path
            ? <span className="chip" style={{ color: 'var(--accent)' }}>使用中</span>
            : <button style={{ padding: '3px 8px', fontSize: 11 }} onClick={() => setAsMusic(m.path)}>使用</button>}
        </div>
      ))}
      {audios.length === 0 && <div style={{ fontSize: 12, color: 'var(--text-3)' }}>先到「媒體」匯入音樂檔</div>}
      {plan?.music && (
        <div style={{ marginTop: 12, fontSize: 12 }}>
          <div style={{ marginBottom: 4 }}>音樂音量 {Math.round((plan.music.volume ?? 0.8) * 100)}%</div>
          <input type="range" min={0} max={100} value={Math.round((plan.music.volume ?? 0.8) * 100)}
            onChange={(e) => updatePlan((p) => { if (p.music) p.music.volume = Number(e.target.value) / 100; return p })}
            style={{ width: '100%' }} />
          <label style={{ display: 'flex', gap: 6, alignItems: 'center', marginTop: 8 }}>
            <input type="checkbox" checked={plan.music.duckUnderSpeech}
              onChange={(e) => updatePlan((p) => { if (p.music) p.music.duckUnderSpeech = e.target.checked; return p })} />
            有口白時自動壓低音樂（匯出時生效）
          </label>
        </div>
      )}
      <div style={{ marginTop: 16, background: 'var(--bg-3)', borderRadius: 10, padding: 10 }}>
        <div style={{ fontWeight: 700, fontSize: 12 }}>🎹 AI 生成音樂</div>
        <div style={{ fontSize: 11, color: 'var(--text-3)', marginTop: 4 }}>規劃中：本機開源模型（MusicGen）免費生成，不需雲端付費。</div>
      </div>
    </div>
  )
}

// ── 右側詳細資料 ──
function Inspector({ plan, selection, project, updatePlan, clearSelection }: {
  plan?: EditPlan
  selection: Selection
  project: Project
  updatePlan: (fn: (p: EditPlan) => EditPlan) => void
  clearSelection: () => void
}): React.JSX.Element {
  if (!plan || !selection) {
    return (
      <>
        <h3 style={{ margin: '0 0 12px', fontSize: 14 }}>詳細資料</h3>
        {([['名稱', project.name], ['長寬比例', project.aspect], ['型態', project.mode === 'short' ? '短影音' : 'YT 長影音'],
          ['素材', `${project.materials.length} 個`], ['影格率', plan ? `${plan.output.fps}.00fps` : '—'],
          ['解析度', plan ? `${plan.output.width}×${plan.output.height}` : '自動調整']] as const).map(([k, v]) => (
          <div key={k} style={{ display: 'flex', justifyContent: 'space-between', fontSize: 12, padding: '7px 0', borderBottom: '1px solid var(--line)' }}>
            <span style={{ color: 'var(--text-2)' }}>{k}</span><span>{v}</span>
          </div>
        ))}
        <div style={{ fontSize: 11, color: 'var(--text-3)', marginTop: 12 }}>點選時間軸上的片段 / 文字 / 音樂即可編輯屬性。</div>
      </>
    )
  }

  if (selection.type === 'segment') {
    const idx = plan.segments.findIndex((s) => s.id === selection.id)
    const seg = plan.segments[idx]
    if (!seg) return <></>
    const set = (fn: (s: typeof seg) => void) => updatePlan((p) => { const s = p.segments.find((x) => x.id === seg.id); if (s) fn(s as typeof seg); return p })
    return (
      <>
        <h3 style={{ margin: '0 0 4px', fontSize: 14 }}>影片片段 {idx + 1}</h3>
        <div style={{ fontSize: 11, color: 'var(--text-3)', marginBottom: 10, wordBreak: 'break-all' }}>{seg.src.split('/').pop()}</div>
        <Row label="變速">
          <select value={seg.speed ?? 1} onChange={(e) => set((s) => { s.speed = Number(e.target.value) })} style={{ width: 90 }}>
            {[0.5, 0.75, 1, 1.25, 1.5, 2].map((v) => <option key={v} value={v}>{v}x</option>)}
          </select>
        </Row>
        <Row label={`音量 ${Math.round((seg.volume ?? 1) * 100)}%`}>
          <input type="range" min={0} max={200} value={Math.round((seg.volume ?? 1) * 100)}
            onChange={(e) => set((s) => { s.volume = Number(e.target.value) / 100 })} style={{ width: 100 }} />
        </Row>
        <Row label="入點（秒）">
          <input type="number" step={0.1} value={round2(seg.in)} style={{ width: 80 }}
            onChange={(e) => set((s) => { s.in = Math.max(0, Math.min(Number(e.target.value), s.out - 0.2)) })} />
        </Row>
        <Row label="出點（秒）">
          <input type="number" step={0.1} value={round2(seg.out)} style={{ width: 80 }}
            onChange={(e) => set((s) => { s.out = Math.max(s.in + 0.2, Number(e.target.value)) })} />
        </Row>
        <div style={{ fontSize: 12, color: 'var(--text-2)', margin: '8px 0' }}>片段長度：{round2((seg.out - seg.in) / (seg.speed || 1))} 秒</div>
        {seg.reason && <div style={{ fontSize: 11, background: 'var(--bg-3)', borderRadius: 8, padding: 8, marginBottom: 8, color: 'var(--text-2)' }}>🤖 {seg.reason}</div>}
        <button style={{ color: 'var(--danger)', width: '100%' }} onClick={() => { updatePlan((p) => { p.segments = p.segments.filter((s) => s.id !== seg.id); return p }); clearSelection() }}>刪除片段</button>
      </>
    )
  }

  if (selection.type === 'subtitle' || selection.type === 'card') {
    const isSub = selection.type === 'subtitle'
    const item = isSub ? plan.subtitles.find((s) => s.id === selection.id) : plan.cards.find((c) => c.id === selection.id)
    if (!item) return <></>
    const set = (fn: (x: { text: string; start: number; end: number; template?: string }) => void) =>
      updatePlan((p) => {
        const t = isSub ? p.subtitles.find((s) => s.id === selection.id) : p.cards.find((c) => c.id === selection.id)
        if (t) fn(t)
        return p
      })
    return (
      <>
        <h3 style={{ margin: '0 0 10px', fontSize: 14 }}>{isSub ? '字幕' : '文字'}</h3>
        <textarea rows={3} value={item.text} onChange={(e) => set((x) => { x.text = e.target.value })} style={{ width: '100%', marginBottom: 10 }} />
        <Row label="開始（秒）">
          <input type="number" step={0.1} value={round2(item.start)} style={{ width: 80 }}
            onChange={(e) => set((x) => { x.start = Math.max(0, Math.min(Number(e.target.value), x.end - 0.2)) })} />
        </Row>
        <Row label="結束（秒）">
          <input type="number" step={0.1} value={round2(item.end)} style={{ width: 80 }}
            onChange={(e) => set((x) => { x.end = Math.max(x.start + 0.2, Number(e.target.value)) })} />
        </Row>
        <Row label="範本">
          <select value={item.template ?? ''} onChange={(e) => set((x) => { x.template = e.target.value || undefined })} style={{ width: 130 }}>
            <option value="">預設樣式</option>
            {CARD_TEMPLATES.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
          </select>
        </Row>
        <button style={{ color: 'var(--danger)', width: '100%', marginTop: 8 }} onClick={() => {
          updatePlan((p) => {
            if (isSub) p.subtitles = p.subtitles.filter((s) => s.id !== selection.id)
            else p.cards = p.cards.filter((c) => c.id !== selection.id)
            return p
          })
          clearSelection()
        }}>刪除</button>
      </>
    )
  }

  return (
    <>
      <h3 style={{ margin: '0 0 10px', fontSize: 14 }}>配樂</h3>
      <div style={{ fontSize: 12, wordBreak: 'break-all', color: 'var(--text-2)' }}>{plan.music?.src.split('/').pop() ?? '無'}</div>
      {plan.music?.bpm && <div style={{ fontSize: 12, marginTop: 6 }}>BPM：{Math.round(plan.music.bpm)}</div>}
      <button style={{ color: 'var(--danger)', width: '100%', marginTop: 12 }} onClick={() => { updatePlan((p) => { p.music = undefined; return p }); clearSelection() }}>移除配樂</button>
    </>
  )
}

function Row({ label, children }: { label: string; children: React.ReactNode }): React.JSX.Element {
  return (
    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', fontSize: 12, padding: '5px 0', color: 'var(--text-2)' }}>
      <span>{label}</span>{children}
    </div>
  )
}

function round2(v: number): number { return Math.round(v * 100) / 100 }

function fmtTime(sec: number): string {
  const m = Math.floor(sec / 60)
  const s = Math.floor(sec % 60)
  const f = Math.floor((sec - Math.floor(sec)) * 30)
  return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}.${String(f).padStart(2, '0')}`
}
