import { useEffect, useMemo, useRef, useState } from 'react'
import { api } from '../api'
import { getTemplate } from '@engine/templates/cardTemplates'
import type { EditPlan } from '../types'

/**
 * 虛擬預覽播放器：不渲染檔案，直接以 <video> 依 EditPlan 串接原始素材播放，
 * 字幕/字卡用 DOM 疊加。匯出時才由 FFmpeg 算真正的成片。
 */

interface SegSpan { idx: number; tlStart: number; tlDur: number }

export default function PreviewPlayer({ plan, currentTime, playing, onTime, onPlayEnd }: {
  plan?: EditPlan
  currentTime: number
  playing: boolean
  onTime: (t: number) => void
  onPlayEnd: () => void
}): React.JSX.Element {
  const videoRef = useRef<HTMLVideoElement>(null)
  const audioRef = useRef<HTMLAudioElement>(null)
  const boxRef = useRef<HTMLDivElement>(null)
  const [boxH, setBoxH] = useState(400)
  const rafRef = useRef(0)

  const spans = useMemo<SegSpan[]>(() => {
    if (!plan) return []
    let acc = 0
    return plan.segments.map((s, idx) => {
      const dur = (s.out - s.in) / (s.speed || 1)
      const span = { idx, tlStart: acc, tlDur: dur }
      acc += dur
      return span
    })
  }, [plan])

  const totalDur = spans.length ? spans[spans.length - 1].tlStart + spans[spans.length - 1].tlDur : 0

  const activeSpan = useMemo(() => {
    if (!spans.length) return null
    return spans.find((sp) => currentTime >= sp.tlStart && currentTime < sp.tlStart + sp.tlDur) ?? spans[spans.length - 1]
  }, [spans, currentTime])

  // 量測播放器高度（字幕字級按比例）
  useEffect(() => {
    const el = boxRef.current
    if (!el) return
    const ro = new ResizeObserver(() => setBoxH(el.clientHeight))
    ro.observe(el)
    return () => ro.disconnect()
  }, [])

  // 同步 video 元素（換段 / 尋位 / 變速 / 音量）
  useEffect(() => {
    const v = videoRef.current
    if (!v || !plan || !activeSpan) return
    const seg = plan.segments[activeSpan.idx]
    if (!seg) return
    const url = api.mediaUrl(seg.src)
    if (v.dataset.src !== url) {
      v.dataset.src = url
      v.src = url
    }
    const wantVct = seg.in + (currentTime - activeSpan.tlStart) * (seg.speed || 1)
    if (Math.abs(v.currentTime - wantVct) > 0.12) v.currentTime = wantVct
    v.playbackRate = seg.speed || 1
    v.volume = Math.min(1, seg.volume ?? 1)
    if (playing) v.play().catch(() => {})
    else v.pause()
  }, [plan, activeSpan, playing]) // eslint-disable-line react-hooks/exhaustive-deps

  // 暫停狀態下拖動時間軸 → 精準 seek
  useEffect(() => {
    const v = videoRef.current
    if (!v || !plan || !activeSpan || playing) return
    const seg = plan.segments[activeSpan.idx]
    if (!seg) return
    const wantVct = seg.in + (currentTime - activeSpan.tlStart) * (seg.speed || 1)
    if (Math.abs(v.currentTime - wantVct) > 0.05) v.currentTime = wantVct
  }, [currentTime, playing]) // eslint-disable-line react-hooks/exhaustive-deps

  // 播放時鐘：以 video.currentTime 為準推進時間軸，段尾自動跳下一段
  useEffect(() => {
    if (!playing || !plan) return
    const tick = () => {
      const v = videoRef.current
      if (v && activeSpan) {
        const seg = plan.segments[activeSpan.idx]
        if (seg) {
          const t = activeSpan.tlStart + (v.currentTime - seg.in) / (seg.speed || 1)
          if (v.currentTime >= seg.out - 0.03) {
            const next = spans[activeSpan.idx + 1]
            if (next) onTime(next.tlStart + 0.001)
            else { onTime(totalDur); onPlayEnd(); return }
          } else if (t >= activeSpan.tlStart - 0.05) {
            onTime(Math.max(activeSpan.tlStart, t))
          }
        }
      }
      rafRef.current = requestAnimationFrame(tick)
    }
    rafRef.current = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(rafRef.current)
  }, [playing, plan, activeSpan, spans, totalDur]) // eslint-disable-line react-hooks/exhaustive-deps

  // 配樂同步
  useEffect(() => {
    const a = audioRef.current
    if (!a) return
    if (!plan?.music) { a.pause(); return }
    const url = api.mediaUrl(plan.music.src)
    if (a.dataset.src !== url) { a.dataset.src = url; a.src = url }
    a.volume = Math.min(1, plan.music.volume ?? 0.8)
    if (Math.abs(a.currentTime - currentTime) > 0.25) a.currentTime = currentTime
    if (playing) a.play().catch(() => {})
    else a.pause()
  }, [plan?.music, playing, currentTime])

  const aspect = plan?.output.aspect ?? '9:16'
  const ratio = aspect === '9:16' ? 9 / 16 : aspect === '1:1' ? 1 : 16 / 9

  const activeTexts = useMemo(() => {
    if (!plan) return []
    const subs = plan.subtitles.filter((s) => currentTime >= s.start && currentTime <= s.end)
      .map((s) => ({ key: s.id, text: s.text, tpl: s.template, base: s.style as string }))
    const cards = plan.cards.filter((c) => currentTime >= c.start && currentTime <= c.end)
      .map((c) => ({ key: c.id, text: c.text, tpl: c.template, base: c.kind === 'opening-title' || c.kind === 'chapter' ? 'title' : 'mega' }))
    return [...subs, ...cards]
  }, [plan, currentTime])

  return (
    <div ref={boxRef} style={{ position: 'relative', height: '100%', width: '100%', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
      <div style={{ position: 'relative', height: '100%', aspectRatio: String(ratio), maxWidth: '100%', background: '#000', borderRadius: 4, overflow: 'hidden' }}>
        <video ref={videoRef} muted={false} playsInline style={{ width: '100%', height: '100%', objectFit: 'contain' }} />
        <audio ref={audioRef} />
        {/* 字幕 / 字卡疊層 */}
        {activeTexts.map((t) => <TextOverlay key={t.key} text={t.text} tplId={t.tpl} base={t.base} boxH={boxH} />)}
        {!plan?.segments.length && (
          <div style={{ position: 'absolute', inset: 0, display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', color: 'var(--text-3)', gap: 8 }}>
            <span style={{ fontSize: 40 }}>🧌</span>
            <span>時間軸是空的：加入素材，或用右下角「智慧剪輯助理」口述剪輯</span>
          </div>
        )}
      </div>
    </div>
  )
}

/** 以 CSS 近似 ASS 範本樣式（匯出時才是真正的 libass 渲染） */
function TextOverlay({ text, tplId, base, boxH }: { text: string; tplId?: string; base: string; boxH: number }): React.JSX.Element {
  const tpl = tplId ? getTemplate(tplId) : undefined
  const fontScale = tpl?.fontScale ?? (base === 'title' || base === 'mega' ? 0.075 : 0.045)
  const alignment = tpl?.alignment ?? (base === 'title' || base === 'mega' ? 5 : 2)
  const isBox = tpl?.borderStyle === 3
  const color = tpl?.previewColor ?? (base === 'highlight' ? '#FFE500' : '#fff')
  const outlineC = tpl ? tpl.previewBorder : '#000'
  const fontSize = Math.max(10, boxH * fontScale * 0.92)

  const pos: React.CSSProperties =
    alignment === 8 ? { top: `${(tpl?.marginVScale ?? 0.05) * 100}%` }
    : alignment === 5 ? { top: '50%', transform: 'translateY(-50%)' }
    : { bottom: `${(tpl?.marginVScale ?? 0.08) * 100}%` }

  return (
    <div style={{ position: 'absolute', left: 0, right: 0, textAlign: 'center', pointerEvents: 'none', padding: '0 6%', ...pos }}>
      <span style={{
        display: 'inline-block',
        fontSize,
        fontWeight: (tpl?.bold ?? true) ? 800 : 500,
        color,
        lineHeight: 1.25,
        ...(isBox
          ? { background: tpl!.previewBg, padding: `${fontSize * 0.18}px ${fontSize * 0.4}px`, borderRadius: fontSize * 0.14 }
          : { textShadow: `2px 2px 0 ${outlineC}, -2px 2px 0 ${outlineC}, 2px -2px 0 ${outlineC}, -2px -2px 0 ${outlineC}, 0 0 ${fontSize * 0.12}px rgba(0,0,0,.6)` })
      }}>
        {text}
      </span>
    </div>
  )
}
