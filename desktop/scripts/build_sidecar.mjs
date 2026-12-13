import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const script = fileURLToPath(new URL('./build_sidecar.py', import.meta.url));
const configuredPython = process.env.C2A_PYTHON;
const candidates = configuredPython
  ? [[configuredPython, []]]
  : process.platform === 'win32'
    ? [['py', ['-3']], ['python', []]]
    : [['python3', []], ['python', []]];

let lastError = '';
for (const [executable, prefix] of candidates) {
  const probe = spawnSync(executable, [...prefix, '--version'], { encoding: 'utf8' });
  if (probe.error || probe.status !== 0) {
    lastError = probe.error?.message || probe.stderr || `${executable} exited ${probe.status}`;
    continue;
  }
  const result = spawnSync(executable, [...prefix, script, ...process.argv.slice(2)], { stdio: 'inherit' });
  if (result.error) {
    console.error(result.error.message);
    process.exit(1);
  }
  process.exit(result.status ?? 1);
}

console.error(`Python 3 was not found; install Python 3.11 or newer. ${lastError}`);
process.exit(1);
