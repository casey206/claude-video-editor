import { contextBridge, ipcRenderer, webUtils } from 'electron'

// 資安：這裡是渲染端唯一能觸及主程序的介面。
// 絕不暴露 process.env / GEMINI_API_KEY 或任意 IPC 通道。
const api = {
  ping: (): Promise<{ ok: boolean; version: string; hasGeminiKey: boolean }> =>
    ipcRenderer.invoke('app:ping'),
  probeMaterial: (filePath: string) => ipcRenderer.invoke('material:probe', filePath),
  getPathForFile: (file: File): string => webUtils.getPathForFile(file),

  // 專案
  listProjects: () => ipcRenderer.invoke('project:list'),
  createProject: (name: string, aspect: string, mode: string) =>
    ipcRenderer.invoke('project:create', name, aspect, mode),
  loadProject: (id: string) => ipcRenderer.invoke('project:load', id),
  saveProject: (project: unknown) => ipcRenderer.invoke('project:save', project),
  deleteProject: (id: string) => ipcRenderer.invoke('project:delete', id),

  // 字卡範本
  listTemplates: () => ipcRenderer.invoke('templates:list'),

  // AI 剪輯與渲染
  runAutoCut: (projectId: string) => ipcRenderer.invoke('autocut:run', projectId),
  renderPlan: (projectId: string, plan: unknown) => ipcRenderer.invoke('render:plan', projectId, plan),
  onAutoCutProgress: (cb: (p: { stage: string; pct?: number }) => void): (() => void) => {
    const listener = (_e: unknown, p: { stage: string; pct?: number }) => cb(p)
    ipcRenderer.on('autocut:progress', listener as never)
    return () => ipcRenderer.removeListener('autocut:progress', listener as never)
  },

  showInFolder: (path: string) => ipcRenderer.invoke('shell:showInFolder', path),
  // 本機媒體 → 可播放 URL
  mediaUrl: (path: string): string => `acs://media/${encodeURIComponent(path)}`
}

contextBridge.exposeInMainWorld('api', api)

export type Api = typeof api
