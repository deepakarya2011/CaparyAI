import { spawn } from 'node:child_process';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const BACKEND_DIR = path.join(ROOT, 'backend');
const FRONTEND_DIR = path.join(ROOT, 'frontend');

const pythonCmd = process.platform === 'win32' ? 'python' : 'python3';

const backend = spawn(
  pythonCmd,
  ['-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', '8000', '--reload'],
  { cwd: BACKEND_DIR, stdio: 'inherit' },
);

const frontend = spawn(
  process.platform === 'win32' ? 'npm.cmd' : 'npm',
  ['run', 'dev'],
  { cwd: FRONTEND_DIR, stdio: 'inherit', shell: true },
);

function shutdown() {
  backend.kill();
  frontend.kill();
  process.exit(0);
}

process.on('SIGINT', shutdown);
process.on('SIGTERM', shutdown);
backend.on('exit', (code) => { if (code) console.error(`[Backend] exited with code ${code}`); });
frontend.on('exit', (code) => { if (code) console.error(`[Frontend] exited with code ${code}`); });
