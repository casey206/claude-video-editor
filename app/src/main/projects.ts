import { app } from 'electron'
import { join } from 'path'
import { mkdir, readdir, readFile, writeFile, rm, stat } from 'fs/promises'
import { runFfmpeg } from '@engine/index/tools'
import type { EditPlan } from '@engine/plan/schema'

/** 專案檔（編輯檔）結構：素材留在原位置（同剪映），專案夾只存 JSON + 縮圖 + 成品 */
export interface ProjectMaterial {
  path: string
  name: string
  kind: string
  durationSec?: number
  width?: number
  height?: number
}

export interface Project {
  id: string
  name: string
  createdAt: string
  updatedAt: string
  aspect: '9:16' | '1:1' | '16:9'
  mode: 'short' | 'long'
  brief: string
  materials: ProjectMaterial[]
  plan?: EditPlan
  lastRender?: { videoPath: string; covers: { aspect: string; path: string }[]; at: string }
}

export interface ProjectListItem {
  id: string
  name: string
  updatedAt: string
  durationSec?: number
  sizeBytes?: number
  thumbPath?: string
  hasRender: boolean
}

function projectsRoot(): string {
  return join(app.getPath('userData'), 'projects')
}

export function projectDir(id: string): string {
  return join(projectsRoot(), id)
}

export async function listProjects(): Promise<ProjectListItem[]> {
  const root = projectsRoot()
  await mkdir(root, { recursive: true })
  const ids = await readdir(root)
  const items: ProjectListItem[] = []
  for (const id of ids) {
    try {
      const p = await loadProject(id)
      const thumb = join(projectDir(id), 'thumb.png')
      const hasThumb = await stat(thumb).then(() => true).catch(() => false)
      let sizeBytes: number | undefined
      let durationSec: number | undefined
      if (p.lastRender) {
        sizeBytes = await stat(p.lastRender.videoPath).then((s) => s.size).catch(() => undefined)
      }
      if (p.plan) durationSec = p.plan.segments.reduce((acc, s) => acc + (s.out - s.in), 0)
      items.push({
        id: p.id,
        name: p.name,
        updatedAt: p.updatedAt,
        durationSec,
        sizeBytes,
        thumbPath: hasThumb ? thumb : undefined,
        hasRender: Boolean(p.lastRender)
      })
    } catch {
      // 損壞的專案夾直接略過
    }
  }
  return items.sort((a, b) => b.updatedAt.localeCompare(a.updatedAt))
}

export async function createProject(name: string, aspect: Project['aspect'], mode: Project['mode']): Promise<Project> {
  const id = `p${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`
  const now = new Date().toISOString()
  const project: Project = {
    id,
    name: name.trim() || defaultName(),
    createdAt: now,
    updatedAt: now,
    aspect,
    mode,
    brief: '',
    materials: []
  }
  await mkdir(projectDir(id), { recursive: true })
  await saveProject(project)
  return project
}

export async function loadProject(id: string): Promise<Project> {
  const raw = await readFile(join(projectDir(id), 'project.json'), 'utf-8')
  return JSON.parse(raw) as Project
}

export async function saveProject(project: Project): Promise<void> {
  project.updatedAt = new Date().toISOString()
  await mkdir(projectDir(project.id), { recursive: true })
  await writeFile(join(projectDir(project.id), 'project.json'), JSON.stringify(project, null, 2), 'utf-8')
}

export async function deleteProject(id: string): Promise<void> {
  await rm(projectDir(id), { recursive: true, force: true })
}

/** 從指定影片抽一幀當專案縮圖。 */
export async function makeThumbnail(id: string, videoPath: string, atSec = 0.5): Promise<string> {
  const out = join(projectDir(id), 'thumb.png')
  await runFfmpeg(['-ss', String(atSec), '-i', videoPath, '-vf', 'scale=480:-2', '-frames:v', '1', out])
  return out
}

function defaultName(): string {
  const d = new Date()
  return `${String(d.getMonth() + 1).padStart(2, '0')}${String(d.getDate()).padStart(2, '0')}`
}
