import { useEffect, useState } from 'react'
import { api } from '../api'
import type { Project, ProjectListItem, Aspect, Mode } from '../types'

export default function Home({ onOpen }: { onOpen: (p: Project) => void }): React.JSX.Element {
  const [projects, setProjects] = useState<ProjectListItem[]>([])
  const [creating, setCreating] = useState(false)
  const [newName, setNewName] = useState('')
  const [newAspect, setNewAspect] = useState<Aspect>('9:16')
  const [newMode, setNewMode] = useState<Mode>('short')

  const refresh = () => api.listProjects().then(setProjects)
  useEffect(() => { refresh() }, [])

  const create = async () => {
    const p = await api.createProject(newName, newAspect, newMode)
    setCreating(false)
    setNewName('')
    onOpen(p)
  }

  const remove = async (id: string, name: string) => {
    if (confirm(`確定刪除專案「${name}」？成品檔也會一併刪除。`)) {
      await api.deleteProject(id)
      refresh()
    }
  }

  return (
    <div style={{ height: '100vh', display: 'flex' }}>
      {/* 左側欄 */}
      <div style={{ width: 200, flex: 'none', background: 'var(--bg-2)', borderRight: '1px solid var(--line)', padding: 14, display: 'flex', flexDirection: 'column' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '4px 6px 16px' }}>
          <span style={{ fontSize: 22 }}>🧌</span>
          <div>
            <div style={{ fontWeight: 800, fontSize: 14 }}>怪獸剪輯所</div>
            <div style={{ fontSize: 10, color: 'var(--text-3)', letterSpacing: '0.08em' }}>MONSTERCUT</div>
          </div>
        </div>
        <div style={{ fontSize: 11, color: 'var(--text-3)', padding: '0 6px 6px' }}>影片編輯</div>
        {[['✂️', '首頁', true], ['📁', '我的專案', false], ['☁️', '空間', false]].map(([ico, label, active]) => (
          <div key={label as string} style={{
            display: 'flex', alignItems: 'center', gap: 10, padding: '9px 10px', borderRadius: 8, cursor: 'pointer',
            background: active ? 'var(--bg-4)' : 'transparent', color: active ? 'var(--text)' : 'var(--text-2)', fontWeight: active ? 700 : 400
          }}>
            <span>{ico as string}</span>{label as string}
          </div>
        ))}
        <div style={{ marginTop: 'auto', fontSize: 11, color: 'var(--text-3)', padding: 6 }}>
          地端運行 · 免付費<br />Gemini 免費額度驅動
        </div>
      </div>

      {/* 主區 */}
      <div style={{ flex: 1, overflow: 'auto', padding: '26px 32px' }}>
        {/* 建立專案橫幅（剪映青色漸層）*/}
        <div
          onClick={() => setCreating(true)}
          style={{
            borderRadius: 14, padding: '38px 0', textAlign: 'center', cursor: 'pointer',
            background: 'linear-gradient(120deg, #0e5e6e 0%, #00b4c8 55%, #7fe0d8 100%)',
            fontWeight: 800, fontSize: 19, color: '#fff', marginBottom: 16
          }}
        >
          ＋ 建立專案
        </div>

        {creating && (
          <div style={{ background: 'var(--bg-2)', border: '1px solid var(--line)', borderRadius: 12, padding: 16, marginBottom: 16, display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap' }}>
            <input autoFocus placeholder="專案名稱（可留空自動命名）" value={newName} onChange={(e) => setNewName(e.target.value)} style={{ flex: 1, minWidth: 180 }} />
            <select value={newAspect} onChange={(e) => setNewAspect(e.target.value as Aspect)}>
              <option value="9:16">9:16 直式</option>
              <option value="1:1">1:1 方形</option>
              <option value="16:9">16:9 橫式</option>
            </select>
            <select value={newMode} onChange={(e) => setNewMode(e.target.value as Mode)}>
              <option value="short">短影音</option>
              <option value="long">YT 長影音</option>
            </select>
            <button className="accent" onClick={create}>建立</button>
            <button onClick={() => setCreating(false)}>取消</button>
          </div>
        )}

        {/* 工具列 */}
        <div style={{ display: 'flex', gap: 10, marginBottom: 26, flexWrap: 'wrap' }}>
          {[
            ['🎬', '口述剪輯', 'AI', '用一句話讓 AI 排時間軸'],
            ['🃏', '字卡範本', 'AI', '16 款樣式'],
            ['🎵', 'AI 音樂', '', '規劃中：本機生成'],
            ['✂️', '長片剪短片', '', '規劃中']
          ].map(([ico, name, badge, desc]) => (
            <div key={name} style={{ background: 'var(--bg-2)', border: '1px solid var(--line)', borderRadius: 10, padding: '10px 14px', minWidth: 148 }}>
              <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
                <span style={{ fontSize: 17 }}>{ico}</span>
                {badge && <span className="chip" style={{ background: 'var(--accent)', color: '#04211e' }}>{badge}</span>}
              </div>
              <div style={{ fontWeight: 700, marginTop: 6 }}>{name}</div>
              <div style={{ fontSize: 11, color: 'var(--text-3)' }}>{desc}</div>
            </div>
          ))}
        </div>

        {/* 專案牆 */}
        <div style={{ display: 'flex', alignItems: 'center', marginBottom: 12 }}>
          <h3 style={{ margin: 0, fontSize: 15 }}>專案</h3>
          <span style={{ marginLeft: 'auto', fontSize: 12, color: 'var(--text-3)' }}>{projects.length} 個</span>
        </div>
        {projects.length === 0 && <div style={{ color: 'var(--text-3)' }}>還沒有專案，按上方「建立專案」開始。</div>}
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(180px, 1fr))', gap: 14 }}>
          {projects.map((p) => (
            <div key={p.id} style={{ borderRadius: 10, overflow: 'hidden', background: 'var(--bg-2)', border: '1px solid var(--line)' }}>
              <div
                onClick={async () => onOpen(await api.loadProject(p.id))}
                style={{
                  height: 108, cursor: 'pointer',
                  background: p.thumbPath ? `url(${api.mediaUrl(p.thumbPath)}) center/cover` : 'var(--bg-3)',
                  display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 30
                }}
              >
                {!p.thumbPath && '🎞️'}
              </div>
              <div style={{ padding: '8px 10px' }}>
                <div style={{ fontWeight: 700, fontSize: 13, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{p.name}</div>
                <div style={{ fontSize: 11, color: 'var(--text-3)', display: 'flex', justifyContent: 'space-between', marginTop: 3 }}>
                  <span>{p.durationSec != null ? fmtDur(p.durationSec) : '--:--'}{p.sizeBytes != null ? ` | ${(p.sizeBytes / 1024 / 1024).toFixed(1)}M` : ''}</span>
                  <span onClick={() => remove(p.id, p.name)} style={{ cursor: 'pointer', color: 'var(--text-3)' }}
                    onMouseEnter={(e) => (e.currentTarget.style.color = 'var(--danger)')}
                    onMouseLeave={(e) => (e.currentTarget.style.color = 'var(--text-3)')}>🗑</span>
                </div>
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}

function fmtDur(sec: number): string {
  const m = Math.floor(sec / 60)
  const s = Math.round(sec % 60)
  return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`
}
