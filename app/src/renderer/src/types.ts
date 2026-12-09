import type { EditPlan } from '@engine/plan/schema'

export type Aspect = '9:16' | '1:1' | '16:9'
export type Mode = 'short' | 'long'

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
  aspect: Aspect
  mode: Mode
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

export type { EditPlan }
export type Selection =
  | { type: 'segment'; id: string }
  | { type: 'subtitle'; id: string }
  | { type: 'card'; id: string }
  | { type: 'music' }
  | null
