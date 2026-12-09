import { ipcMain, shell, app } from 'electron'
import { join } from 'path'
import { mkdir } from 'fs/promises'
import { probeFile } from '@engine/index/probe'
import { autoCut, type AutoCutInput } from '@engine/pipeline'
import { renderPlan } from '@engine/render/ffmpeg'
import { makeCovers } from '@engine/cover/cover'
import { CARD_TEMPLATES } from '@engine/templates/cardTemplates'
import { EditPlanSchema, type EditPlan } from '@engine/plan/schema'
import {
  listProjects, createProject, loadProject, saveProject, deleteProject,
  makeThumbnail, projectDir, type Project
} from './projects'

export function registerIpcHandlers(): void {
  ipcMain.handle('app:ping', async () => {
    return { ok: true, version: app.getVersion(), hasGeminiKey: Boolean(process.env.GEMINI_API_KEY) }
  })

  // ── 素材 ──
  ipcMain.handle('material:probe', async (_e, filePath: string) => probeFile(filePath))

  // ── 專案（首頁專案牆 + 編輯檔）──
  ipcMain.handle('project:list', async () => listProjects())
  ipcMain.handle('project:create', async (_e, name: string, aspect: Project['aspect'], mode: Project['mode']) =>
    createProject(name, aspect, mode))
  ipcMain.handle('project:load', async (_e, id: string) => loadProject(id))
  ipcMain.handle('project:save', async (_e, project: Project) => saveProject(project))
  ipcMain.handle('project:delete', async (_e, id: string) => deleteProject(id))

  // ── 字卡範本庫 ──
  ipcMain.handle('templates:list', async () => CARD_TEMPLATES)

  // ── AI 一鍵剪片（在專案內執行，結果寫回專案）──
  ipcMain.handle('autocut:run', async (event, projectId: string) => {
    const project = await loadProject(projectId)
    const outDir = join(projectDir(projectId), 'renders')
    await mkdir(outDir, { recursive: true })

    const input: AutoCutInput = {
      brief: project.brief,
      mode: project.mode,
      aspect: project.aspect,
      videoPaths: project.materials.filter((m) => m.kind === '影片').map((m) => m.path),
      imagePaths: project.materials.filter((m) => m.kind === '圖片').map((m) => m.path),
      musicPaths: project.materials.filter((m) => m.kind === '音訊').map((m) => m.path),
      outVideoPath: join(outDir, `render-${Date.now()}.mp4`),
      outCoverDir: outDir,
      onProgress: (stage, pct) => {
        if (!event.sender.isDestroyed()) event.sender.send('autocut:progress', { stage, pct })
      }
    }

    // 口述剪輯：只做分析 + AI 排片進時間軸，不渲染（使用者在編輯器即時預覽、手動匯出）
    const result = await autoCut({ ...input, planOnly: true })
    project.plan = result.plan
    await saveProject(project)
    // 縮圖：取第一段素材的入點畫面
    const first = result.plan.segments[0]
    if (first) await makeThumbnail(projectId, first.src, first.in + 0.1).catch(() => {})
    return project
  })

  // ── 依（使用者編輯後的）EditPlan 重新渲染 ──
  ipcMain.handle('render:plan', async (event, projectId: string, planRaw: unknown) => {
    const plan: EditPlan = EditPlanSchema.parse(planRaw)
    const project = await loadProject(projectId)
    const outDir = join(projectDir(projectId), 'renders')
    await mkdir(outDir, { recursive: true })
    const outPath = join(outDir, `render-${Date.now()}.mp4`)

    await renderPlan(plan, {
      outPath,
      onProgress: (stage, pct) => {
        if (!event.sender.isDestroyed()) event.sender.send('autocut:progress', { stage, pct })
      }
    })
    const covers = await makeCovers(outPath, plan, outDir).catch(() => [])

    project.plan = plan
    project.lastRender = { videoPath: outPath, covers, at: new Date().toISOString() }
    await saveProject(project)
    await makeThumbnail(projectId, outPath).catch(() => {})
    return project
  })

  ipcMain.handle('shell:showInFolder', async (_e, path: string) => {
    shell.showItemInFolder(path)
  })
}
