// node scripts/bench.mjs <command> [options]: the planning bench (backend/planbench, SPEC 4.6),
// run by the Python of backend/.venv with backend/ as working folder. Relative paths are read
// from the folder the command was launched in. Commands: generate, run, local, maintainability,
// summary, compare, report, experiments; `node scripts/bench.mjs <command> --help` lists the options.
import { spawnSync } from 'node:child_process';
import { BACKEND, ensureEnvironment, venvPython } from './lib/env.mjs';

try {
  ensureEnvironment();
} catch (error) {
  console.error(error instanceof Error ? error.message : error);
  process.exit(1);
}

const result = spawnSync(venvPython(), ['-m', 'planbench', ...process.argv.slice(2)], {
  stdio: 'inherit',
  cwd: BACKEND,
  env: { ...process.env, BENCH_CALLER_CWD: process.cwd(), PYTHONIOENCODING: 'utf-8' },
});
if (result.error) console.error(result.error.message);
process.exit(result.status ?? 1);
