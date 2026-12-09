import type { Project, ProjectListItem } from './types'

/** 渲染端 API。在 Electron 內走 preload；在純瀏覽器（UI 開發預覽）退化為記憶體 mock。 */
export interface RendererApi {
  ping(): Promise<{ ok: boolean; version: string; hasGeminiKey: boolean }>
  probeMaterial(path: string): Promise<{ kind: string; durationSec?: number; width?: number; height?: number }>
  getPathForFile(file: File): string
  listProjects(): Promise<ProjectListItem[]>
  createProject(name: string, aspect: string, mode: string): Promise<Project>
  loadProject(id: string): Promise<Project>
  saveProject(project: Project): Promise<void>
  deleteProject(id: string): Promise<void>
  runAutoCut(projectId: string): Promise<Project>
  renderPlan(projectId: string, plan: unknown): Promise<Project>
  onAutoCutProgress(cb: (p: { stage: string; pct?: number }) => void): () => void
  showInFolder(path: string): Promise<void>
  mediaUrl(path: string): string
}

function makeMock(): RendererApi {
  const store = new Map<string, Project>()
  const demo: Project = {
    id: 'demo',
    name: '0705 開箱示範',
    createdAt: new Date().toISOString(),
    updatedAt: new Date().toISOString(),
    aspect: '9:16',
    mode: 'short',
    brief: '剪一支 20 秒動感開箱',
    materials: [
      { path: '/demo/a.mp4', name: '產品特寫.mp4', kind: '影片', durationSec: 24, width: 1920, height: 1080 },
      { path: '/demo/b.mp4', name: '開箱過程.mp4', kind: '影片', durationSec: 63, width: 1920, height: 1080 },
      { path: '/demo/bgm.mp3', name: '輕快音樂.mp3', kind: '音訊', durationSec: 120 }
    ],
    plan: {
      version: 2,
      brief: '剪一支 20 秒動感開箱',
      mode: 'short',
      theme: 'podcast-clean',
      output: { aspect: '9:16', width: 1080, height: 1920, fps: 30, fit: 'pad' },
      music: { src: '/demo/bgm.mp3', volume: 0.8, duckUnderSpeech: true },
      segments: [
        { id: 'seg-001', src: '/demo/a.mp4', in: 2, out: 4.2, transition: 'cut', speed: 1, volume: 1 },
        { id: 'seg-002', src: '/demo/b.mp4', in: 10, out: 13, transition: 'cut', speed: 1, volume: 1 },
        { id: 'seg-003', src: '/demo/a.mp4', in: 8, out: 10.5, transition: 'cut', speed: 1, volume: 1 },
        { id: 'seg-004', src: '/demo/b.mp4', in: 30, out: 34, transition: 'cut', speed: 1, volume: 1 }
      ],
      subtitles: [
        { id: 'sub-001', start: 0.3, end: 1.8, text: '今天開箱這個！', style: 'title' },
        { id: 'sub-002', start: 2.2, end: 4.5, text: '質感直接拉滿', style: 'normal', template: 'variety-yellow' },
        { id: 'sub-003', start: 5, end: 7, text: '重點是這個價格', style: 'highlight', template: 'price-tag' }
      ],
      cards: [{ id: 'card-001', start: 0, end: 1.2, text: '怪獸開箱', kind: 'opening-title', animation: 'pop', template: 'monster-green' }],
      cover: { sourceTime: 2.5, title: '這個開箱太狂', aspects: ['9:16', '1:1'] }
    }
  }
  store.set(demo.id, demo)
  return {
    async ping() { return { ok: true, version: 'browser-mock', hasGeminiKey: false } },
    async probeMaterial() { return { kind: '影片', durationSec: 10, width: 1920, height: 1080 } },
    getPathForFile: (f) => `/mock/${f.name}`,
    async listProjects() {
      return [...store.values()].map((p) => ({
        id: p.id, name: p.name, updatedAt: p.updatedAt, hasRender: false,
        durationSec: p.plan?.segments.reduce((a, s) => a + (s.out - s.in), 0)
      }))
    },
    async createProject(name, aspect, mode) {
      const p: Project = { id: `m${Date.now()}`, name: name || '未命名', createdAt: new Date().toISOString(), updatedAt: new Date().toISOString(), aspect: aspect as never, mode: mode as never, brief: '', materials: [] }
      store.set(p.id, p)
      return p
    },
    async loadProject(id) { return store.get(id)! },
    async saveProject(p) { store.set(p.id, p) },
    async deleteProject(id) { store.delete(id) },
    async runAutoCut() { throw new Error('瀏覽器預覽模式無法執行 AI 剪輯') },
    async renderPlan() { throw new Error('瀏覽器預覽模式無法渲染') },
    onAutoCutProgress() { return () => {} },
    async showInFolder() {},
    mediaUrl: () => ''
  }
}

export const api: RendererApi =
  (window as unknown as { api?: RendererApi }).api ?? makeMock()

export const isElectron = Boolean((window as unknown as { api?: RendererApi }).api)
