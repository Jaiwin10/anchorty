import { defineConfig } from '@playwright/test'

export default defineConfig({
  testDir: 'e2e',
  timeout: 60_000,
  workers: 2,
  use: {
    baseURL: 'http://localhost:5173',
    launchOptions: { args: ['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] },
  },
  webServer: [
    { command: 'npm run dev', url: 'http://localhost:5173', reuseExistingServer: true },
    // The real server needs Python and a build, so its tests only run when asked: REAL_SERVER=1 PYTHON=path/to/python npm run e2e
    ...(process.env.REAL_SERVER ? [{ command: `npm run build && cd .. && PYTHONPATH=src ${process.env.PYTHON ?? 'python3'} web/e2e/server.py`, url: 'http://localhost:8123/api/v1/health', reuseExistingServer: true }] : []),
  ],
})
