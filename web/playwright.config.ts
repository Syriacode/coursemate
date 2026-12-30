import { defineConfig, devices } from '@playwright/test'

const python = process.platform === 'win32' ? 'py' : 'python'

export default defineConfig({
  testDir: './e2e',
  use: { baseURL: 'http://localhost:8124', trace: 'retain-on-failure' },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
  webServer: {
    command: `${python} -m tests.demo_server --login --port 8124`,
    cwd: '..', // the repo folder
    url: 'http://127.0.0.1:8124/api/health', // the test starts when this answers
    reuseExistingServer: false,
  },
})
