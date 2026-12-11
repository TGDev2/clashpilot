// npm run verify: prepare the environment, then run four lanes in parallel.
import { spawn, spawnSync } from 'node:child_process';
import { readdirSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { BACKEND, FRONTEND, PYTEST_CONFIG, ROOT, ensureEnvironment, quote, venvPython } from './lib/env.mjs';

const LANE_TIMEOUT_MS = 180_000;
// Frozen acceptance files whose committed layout breaks a lint rule: an import block sorted before
// a package it imports existed (I001), an audit probe copied verbatim with long lines (E501).
// Neither they nor the lint settings frozen with them may change, so the exceptions live here, one
// file and one rule each (`ruff check --extend-per-file-ignores`).
const FROZEN_IMPORT_LAYOUTS = [
  'tests/acceptance/test_cpsat_planner_acceptance.py:I001',
  'tests/unit/audit_c11_test.py:E501',
];
// Frozen files committed outside the ruff format, left out of `ruff format --check` one by one.
const FROZEN_FORMAT_EXCLUDES = ['tests/unit/audit_c11_test.py'];
// Frozen form tests type about 100 keys (user-event: ~25 ms a key in jsdom), so under four parallel
// lanes they overrun Vitest's 5 s default. Set here, not in vite.config.ts, which drives the frozen tests.
const FRONTEND_TEST_TIMEOUT_MS = 20_000;

function killTree(child) {
  if (process.platform === 'win32') {
    spawnSync('taskkill', ['/pid', String(child.pid), '/t', '/f'], { stdio: 'ignore' });
  } else {
    try {
      process.kill(-child.pid, 'SIGKILL');
    } catch {
      child.kill('SIGKILL');
    }
  }
}

function runLane(lane, timeoutMs) {
  return new Promise((resolveLane) => {
    const started = Date.now();
    let output = '';
    let timedOut = false;
    let settled = false;
    const child = spawn(lane.command, lane.args ?? [], {
      cwd: lane.cwd ?? ROOT,
      shell: true,
      detached: process.platform !== 'win32',
      windowsHide: true,
      stdio: ['ignore', 'pipe', 'pipe'],
    });
    const collect = (chunk) => {
      output += chunk.toString('utf8');
    };
    child.stdout.on('data', collect);
    child.stderr.on('data', collect);

    const finish = (code) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      resolveLane({ name: lane.name, code, timedOut, durationMs: Date.now() - started, output });
    };
    const timer = setTimeout(() => {
      timedOut = true;
      killTree(child);
      // Do not wait for pipes that grandchildren may still hold open.
      setTimeout(() => finish(null), 1_000);
    }, timeoutMs);
    child.on('error', () => finish(1));
    child.on('close', (code) => finish(code));
  });
}

/**
 * Run lanes ({name, command, args, cwd?}) in parallel, each limited to timeoutMs.
 * Resolves with {ok, results: [{name, code, timedOut, durationMs, output}]}.
 */
export async function runLanes(lanes, { timeoutMs }) {
  const results = await Promise.all(lanes.map((lane) => runLane(lane, timeoutMs)));
  return { ok: results.every((r) => r.code === 0 && !r.timedOut), results };
}

function projectLanes() {
  const py = quote(venvPython());
  const frozenLayouts = FROZEN_IMPORT_LAYOUTS.map((entry) => ` --extend-per-file-ignores ${entry}`).join('');
  const frozenFormats = FROZEN_FORMAT_EXCLUDES.map((entry) => ` --extend-exclude ${entry}`).join('');
  const nodeTests = readdirSync(join(ROOT, 'scripts'))
    .filter((file) => file.endsWith('.test.mjs'))
    .map((file) => `scripts/${file}`);
  return [
    { name: 'node', command: 'node', args: ['--test', ...nodeTests] },
    {
      name: 'backend-lint',
      command: [
        `${py} -m ruff check .${frozenLayouts}`,
        `${py} -m ruff format --check .${frozenFormats}`,
        `${py} -m mypy --strict src`,
      ].join(' && '),
      cwd: BACKEND,
    },
    {
      name: 'backend-test',
      command: `${py} -m pytest -c ${PYTEST_CONFIG} -q -m "not slow" -n 4 backend/tests`,
    },
    {
      name: 'frontend',
      command:
        `npm run lint && npm run typecheck && npm run test -- --testTimeout=${FRONTEND_TEST_TIMEOUT_MS} && npm run build && node ../scripts/gen-api.mjs --check`,
      cwd: FRONTEND,
    },
  ];
}

function report({ ok, results }) {
  for (const result of results) {
    if (result.code === 0 && !result.timedOut) continue;
    console.log(`\n--- ${result.name} output ---\n${result.output.trimEnd()}`);
  }
  console.log('\nverify summary');
  for (const r of results) {
    const state = r.timedOut ? 'TIMEOUT' : r.code === 0 ? 'ok' : `FAIL (exit ${r.code})`;
    console.log(`  ${r.name.padEnd(13)} ${state.padEnd(16)} ${(r.durationMs / 1000).toFixed(1)}s`);
  }
  console.log(ok ? 'verify: all lanes passed' : 'verify: FAILED');
}

async function main() {
  try {
    ensureEnvironment();
  } catch (error) {
    console.error(error instanceof Error ? error.message : error);
    process.exit(1);
  }
  // The node lane writes temporary *.test.ts files into frontend/src (frozen E01 acceptance
  // tests): the frontend lane must not scan that folder at the same time, so it runs after it.
  const lanes = projectLanes();
  const byName = (name) => lanes.find((lane) => lane.name === name);
  const [backend, chained] = await Promise.all([
    runLanes([byName('backend-lint'), byName('backend-test')], { timeoutMs: LANE_TIMEOUT_MS }),
    (async () => {
      const first = await runLanes([byName('node')], { timeoutMs: LANE_TIMEOUT_MS });
      const second = await runLanes([byName('frontend')], { timeoutMs: LANE_TIMEOUT_MS });
      return { ok: first.ok && second.ok, results: [...first.results, ...second.results] };
    })(),
  ]);
  const outcome = { ok: backend.ok && chained.ok, results: [...chained.results, ...backend.results] };
  report(outcome);
  process.exit(outcome.ok ? 0 : 1);
}

if (process.argv[1] && fileURLToPath(import.meta.url) === process.argv[1]) {
  await main();
}
