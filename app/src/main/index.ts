import { app, BrowserWindow, shell, protocol, net } from 'electron'
import { join } from 'path'
import { pathToFileURL } from 'url'
import { config as loadEnv } from 'dotenv'
import { registerIpcHandlers } from './ipc'

// 資安：.env 只在主程序載入；GEMINI_API_KEY 永遠不進入渲染端（preload 沒有暴露任何讀取管道）
loadEnv({ path: join(app.getAppPath(), '.env') })

// 自訂媒體協定：讓編輯器 <video>/<img> 能安全載入本機素材與成片
// （渲染端在 dev 是 http://localhost，直接用 file:// 會被擋）
protocol.registerSchemesAsPrivileged([
  { scheme: 'acs', privileges: { stream: true, supportFetchAPI: true, bypassCSP: false } }
])

function createWindow(): void {
  const win = new BrowserWindow({
    width: 1520,
    height: 940,
    minWidth: 1200,
    minHeight: 760,
    title: '怪獸剪輯所 MonsterCut',
    backgroundColor: '#F2EBDC',
    webPreferences: {
      preload: join(__dirname, '../preload/index.js'),
      sandbox: false
    }
  })

  win.webContents.setWindowOpenHandler((details) => {
    shell.openExternal(details.url)
    return { action: 'deny' }
  })

  if (process.env['ELECTRON_RENDERER_URL']) {
    win.loadURL(process.env['ELECTRON_RENDERER_URL'])
  } else {
    win.loadFile(join(__dirname, '../renderer/index.html'))
  }
}

app.whenReady().then(() => {
  // acs://media/<encodeURIComponent(絕對路徑)>
  protocol.handle('acs', (request) => {
    const url = new URL(request.url)
    const filePath = decodeURIComponent(url.pathname.replace(/^\//, ''))
    return net.fetch(pathToFileURL('/' + filePath).toString())
  })

  registerIpcHandlers()
  createWindow()

  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) createWindow()
  })
})

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') app.quit()
})
