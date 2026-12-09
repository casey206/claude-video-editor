import { useMemo, useRef, useState } from 'react'
import type { EditPlan, Selection, ProjectMaterial } from '../types'

const RULER_H = 26
const TRACK_H: Record<string, number> = { video: 52, card: 34, sub: 34, music: 34 }

type DragState =
  | { kind: 'playhead' }
  | { kind: 'move-seg'; id: string; startX: number; moved: boolean }
  | { kind: 'trim-seg'; id: string; edge: 'l' | 'r'; startX: number; origIn: number; origOut: number }
  | { kind: 'move-text'; track: 'sub' | 'card'; id: string; startX: number; origStart: number; origEnd: number }
  | { kind: 'trim-text'; track: 'sub' | 'card'; id: string; edge: 'l' | 'r'; startX: number; origStart: number; origEnd: number }

export default function Timeline({ plan, selection, onSelect, currentTime, onSeek, pxPerSec, updatePlan, materials }: {
  plan?: EditPlan
  selection: Selection
  onSelect: (s: Selection) => void
  currentTime: number
  onSeek: (t: number) => void
  pxPerSec: number
  updatePlan: (fn: (p: EditPlan) => EditPlan) => void
  materials: ProjectMaterial[]
}): React.JSX.Element {
  const scrollRef = useRef<HTMLDivElement>(null)
  const dragRef = useRef<DragState | null>(null)
  const [draft, setDraft] = useState<EditPlan | null>(null)
  const [moveOffset, setMoveOffset] = useState(0)

  const view = draft ?? plan

  const spans = useMemo(() => {
    if (!view) return []
    let acc = 0
    return view.segments.map((s) => {
      const dur = (s.out - s.in) / (s.speed || 1)
      const sp = { id: s.id, tlStart: acc, tlDur: dur }
      acc += dur
      return sp
    })
  }, [view])

  const totalDur = spans.length ? spans[spans.length - 1].tlStart + spans[spans.length - 1].tlDur : 0
  const contentW = Math.max(800, (totalDur + 4) * pxPerSec)

  if (!view) {
    return (
      <div style={{ height: '100%', display: 'flex', alignItems: 'center', justifyContent: 'center', color: 'var(--text-3)' }}>
        時間軸是空的——從「媒體」把素材加入，或用右下角智慧剪輯助理口述剪輯
      </div>
    )
  }

  const srcDur = (src: string) => materials.find((m) => m.path === src)?.durationSec

  // 磁吸：吸附播放頭與各 clip 邊界
  const snap = (t: number, threshold = 7 / pxPerSec): number => {
    const candidates = [currentTime, 0, ...spans.flatMap((s) => [s.tlStart, s.tlStart + s.tlDur]),
      ...view.subtitles.flatMap((s) => [s.start, s.end]), ...view.cards.flatMap((c) => [c.start, c.end])]
    for (const c of candidates) if (Math.abs(t - c) < threshold) return c
    return t
  }

  const xToTime = (clientX: number): number => {
    const sc = scrollRef.current!
    const rect = sc.getBoundingClientRect()
    return Math.max(0, (clientX - rect.left + sc.scrollLeft) / pxPerSec)
  }

  const beginDrag = (state: DragState, e: React.PointerEvent) => {
    e.stopPropagation()
    dragRef.current = state
    setMoveOffset(0)
    const base = structuredClone(plan!) as EditPlan

    // 拖曳期間改草稿（latestDraft），放開才 commit 成一筆復原紀錄
    let latestDraft: EditPlan | null = null
    const setAndTrack = (p: EditPlan) => { latestDraft = p; setDraft(p) }

    const onMove = (ev: PointerEvent) => {
      const d = dragRef.current
      if (!d) return
      if (d.kind === 'playhead') { onSeek(Math.min(totalDur, xToTime(ev.clientX))); return }
      if (d.kind === 'move-seg') { d.moved = d.moved || Math.abs(ev.clientX - d.startX) > 3; setMoveOffset(ev.clientX - d.startX); return }
      const dx = ev.clientX - (d as { startX: number }).startX
      const dt = dx / pxPerSec
      const next = structuredClone(base) as EditPlan
      if (d.kind === 'trim-seg') {
        const s = next.segments.find((x) => x.id === d.id)
        if (s) {
          const sd = srcDur(s.src)
          if (d.edge === 'l') s.in = Math.min(Math.max(0, d.origIn + dt * (s.speed || 1)), s.out - 0.2)
          else s.out = Math.max(s.in + 0.2, Math.min(sd ?? Infinity, d.origOut + dt * (s.speed || 1)))
        }
      } else if (d.kind === 'move-text') {
        const arr = d.track === 'sub' ? next.subtitles : next.cards
        const it = arr.find((x) => x.id === d.id)
        if (it) { const dur = d.origEnd - d.origStart; const ns = Math.max(0, snap(d.origStart + dt)); it.start = ns; it.end = ns + dur }
      } else if (d.kind === 'trim-text') {
        const arr = d.track === 'sub' ? next.subtitles : next.cards
        const it = arr.find((x) => x.id === d.id)
        if (it) {
          if (d.edge === 'l') it.start = Math.min(Math.max(0, snap(d.origStart + dt)), it.end - 0.2)
          else it.end = Math.max(it.start + 0.2, snap(d.origEnd + dt))
        }
      }
      setAndTrack(next)
    }

    const onUp = (ev: PointerEvent) => {
      window.removeEventListener('pointermove', onMove)
      window.removeEventListener('pointerup', onUp)
      const d = dragRef.current
      dragRef.current = null

      if (d?.kind === 'move-seg' && d.moved) {
        // 依放開位置重新排序影片軌
        const dropT = xToTime(ev.clientX)
        updatePlan((p) => {
          const from = p.segments.findIndex((s) => s.id === d.id)
          if (from < 0) return p
          let acc = 0
          let to = p.segments.length - 1
          for (let i = 0; i < p.segments.length; i++) {
            const dur = (p.segments[i].out - p.segments[i].in) / (p.segments[i].speed || 1)
            if (dropT < acc + dur / 2) { to = i; break }
            acc += dur
          }
          const [item] = p.segments.splice(from, 1)
          p.segments.splice(to > from ? Math.min(to, p.segments.length) : to, 0, item)
          return p
        })
      } else if (latestDraft) {
        const final = latestDraft
        updatePlan(() => final)
      }
      setDraft(null)
      setMoveOffset(0)
    }

    window.addEventListener('pointermove', onMove)
    window.addEventListener('pointerup', onUp)
  }

  const segColor = (i: number) => (i % 2 === 0 ? 'var(--clip-video)' : 'var(--clip-video-2)')

  return (
    <div style={{ height: '100%', display: 'flex' }}>
      {/* 軌道標籤欄 */}
      <div style={{ width: 30, flex: 'none', borderRight: '1px solid var(--line)' }}>
        <div style={{ height: RULER_H }} />
        {[['video', '🎞'], ['card', 'T'], ['sub', '💬'], ['music', '🎵']].map(([k, ico]) => (
          <div key={k} style={{ height: TRACK_H[k], display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 12, color: 'var(--text-3)', borderBottom: '1px solid var(--line)' }}>
            {ico}
          </div>
        ))}
      </div>

      {/* 捲動內容 */}
      <div ref={scrollRef} style={{ flex: 1, overflowX: 'auto', overflowY: 'hidden', position: 'relative' }}
        onClick={(e) => { if (e.target === e.currentTarget) onSelect(null) }}>
        <div style={{ width: contentW, position: 'relative' }}>
          {/* 時間尺 */}
          <div
            style={{ height: RULER_H, position: 'relative', borderBottom: '1px solid var(--line)', cursor: 'pointer' }}
            onPointerDown={(e) => { onSeek(Math.min(totalDur, xToTime(e.clientX))); beginDrag({ kind: 'playhead' }, e) }}
          >
            {Array.from({ length: Math.ceil(totalDur) + 4 }, (_, i) => (
              <span key={i} style={{ position: 'absolute', left: i * pxPerSec + 2, top: 5, fontSize: 10, color: 'var(--text-3)' }}>
                {fmtTick(i)}
              </span>
            ))}
          </div>

          {/* 影片軌 */}
          <div style={{ height: TRACK_H.video, position: 'relative', borderBottom: '1px solid var(--line)' }} onClick={() => onSelect(null)}>
            {view.segments.map((s, i) => {
              const sp = spans[i]
              const sel = selection?.type === 'segment' && selection.id === s.id
              const dragging = dragRef.current?.kind === 'move-seg' && dragRef.current.id === s.id
              return (
                <div
                  key={s.id}
                  className={`clip ${sel ? 'selected' : ''}`}
                  style={{
                    left: sp.tlStart * pxPerSec, width: Math.max(20, sp.tlDur * pxPerSec),
                    background: `linear-gradient(180deg, ${segColor(i)}, ${segColor(i)}dd)`,
                    transform: dragging ? `translateX(${moveOffset}px)` : undefined,
                    zIndex: dragging ? 5 : undefined
                  }}
                  onClick={(e) => e.stopPropagation()}
                  onPointerDown={(e) => { onSelect({ type: 'segment', id: s.id }); beginDrag({ kind: 'move-seg', id: s.id, startX: e.clientX, moved: false }, e) }}
                >
                  <div style={{ fontSize: 10, opacity: 0.75 }}>{(s.speed && s.speed !== 1) ? `${s.speed}x · ` : ''}{sp.tlDur.toFixed(1)}s</div>
                  {s.src.split('/').pop()}
                  {sel && <>
                    <div className="handle l" onPointerDown={(e) => beginDrag({ kind: 'trim-seg', id: s.id, edge: 'l', startX: e.clientX, origIn: s.in, origOut: s.out }, e)} />
                    <div className="handle r" onPointerDown={(e) => beginDrag({ kind: 'trim-seg', id: s.id, edge: 'r', startX: e.clientX, origIn: s.in, origOut: s.out }, e)} />
                  </>}
                </div>
              )
            })}
          </div>

          {/* 文字（字卡）軌 */}
          <TextTrack
            items={view.cards} track="card" color="var(--clip-text)" height={TRACK_H.card}
            selection={selection} onSelect={onSelect} pxPerSec={pxPerSec} beginDrag={beginDrag}
          />
          {/* 字幕軌 */}
          <TextTrack
            items={view.subtitles} track="sub" color="var(--clip-sub)" height={TRACK_H.sub}
            selection={selection} onSelect={onSelect} pxPerSec={pxPerSec} beginDrag={beginDrag}
          />

          {/* 音訊軌 */}
          <div style={{ height: TRACK_H.music, position: 'relative', borderBottom: '1px solid var(--line)' }} onClick={() => onSelect(null)}>
            {view.music && (
              <div
                className={`clip ${selection?.type === 'music' ? 'selected' : ''}`}
                style={{ left: 0, width: Math.max(20, totalDur * pxPerSec), background: 'var(--clip-audio)', cursor: 'pointer' }}
                onClick={(e) => e.stopPropagation()}
                onPointerDown={(e) => { e.stopPropagation(); onSelect({ type: 'music' }) }}
              >
                ♪ {view.music.src.split('/').pop()} {view.music.bpm ? `· ${Math.round(view.music.bpm)}BPM` : ''}
              </div>
            )}
          </div>

          {/* 播放頭 */}
          <div className="playhead" style={{ left: currentTime * pxPerSec }} />
        </div>
      </div>
    </div>
  )
}

function TextTrack({ items, track, color, height, selection, onSelect, pxPerSec, beginDrag }: {
  items: { id: string; start: number; end: number; text: string }[]
  track: 'sub' | 'card'
  color: string
  height: number
  selection: Selection
  onSelect: (s: Selection) => void
  pxPerSec: number
  beginDrag: (d: DragState, e: React.PointerEvent) => void
}): React.JSX.Element {
  const selType = track === 'sub' ? 'subtitle' : 'card'
  return (
    <div style={{ height, position: 'relative', borderBottom: '1px solid var(--line)' }} onClick={() => onSelect(null)}>
      {items.map((it) => {
        const sel = selection?.type === selType && selection.id === it.id
        return (
          <div
            key={it.id}
            className={`clip ${sel ? 'selected' : ''}`}
            style={{ left: it.start * pxPerSec, width: Math.max(20, (it.end - it.start) * pxPerSec), background: color }}
            onClick={(e) => e.stopPropagation()}
            onPointerDown={(e) => {
              onSelect({ type: selType, id: it.id } as Selection)
              beginDrag({ kind: 'move-text', track, id: it.id, startX: e.clientX, origStart: it.start, origEnd: it.end }, e)
            }}
          >
            {track === 'card' ? 'T ' : ''}{it.text}
            {sel && <>
              <div className="handle l" onPointerDown={(e) => beginDrag({ kind: 'trim-text', track, id: it.id, edge: 'l', startX: e.clientX, origStart: it.start, origEnd: it.end }, e)} />
              <div className="handle r" onPointerDown={(e) => beginDrag({ kind: 'trim-text', track, id: it.id, edge: 'r', startX: e.clientX, origStart: it.start, origEnd: it.end }, e)} />
            </>}
          </div>
        )
      })}
    </div>
  )
}

function fmtTick(sec: number): string {
  const m = Math.floor(sec / 60)
  const s = sec % 60
  return m > 0 ? `${m}:${String(s).padStart(2, '0')}` : `${s}s`
}
