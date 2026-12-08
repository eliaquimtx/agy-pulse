#!/usr/bin/env node
import { spawnSync } from 'node:child_process';
import { existsSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = dirname(fileURLToPath(import.meta.url));
const PLUGIN_ROOT = resolve(HERE, '..');

function resolvePython() {
  const venvPy = process.platform === 'win32'
    ? join(PLUGIN_ROOT, '.venv', 'Scripts', 'python.exe')
    : join(PLUGIN_ROOT, '.venv', 'bin', 'python');
  if (existsSync(venvPy)) {
    return { cmd: venvPy, pre: [] };
  }
  const candidates = process.platform === 'win32'
    ? [['python', []], ['py', ['-3']], ['python3', []]]
    : [['python3', []], ['python', []]];
  for (const [cmd, pre] of candidates) {
    const probe = spawnSync(cmd, [...pre, '--version'], { encoding: 'utf8', windowsHide: true });
    if (probe.status === 0 && /^Python 3\./.test((probe.stdout || probe.stderr || '').trim())) {
      return { cmd, pre };
    }
  }
  console.error('[agy-pulse] Python 3 not found in .venv or PATH.');
  process.exit(127);
}

const py = resolvePython();
const res = spawnSync(py.cmd, [...py.pre, ...process.argv.slice(2)], {
  stdio: 'inherit',
  env: { ...process.env, PYTHONIOENCODING: 'utf-8' },
  windowsHide: true,
});

if (res.error) {
  console.error(`[agy-pulse] Failed to launch Python: ${res.error.message}`);
  process.exit(1);
}
process.exit(typeof res.status === 'number' ? res.status : 1);
