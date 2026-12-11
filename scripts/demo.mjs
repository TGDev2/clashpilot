// npm run demo: the application on a fictional village, for visual proofs (SPEC 4.7).
//   node scripts/demo.mjs [--port N] [--fail-manual] [--no-build] [--dry-run] [--help]
// Order: environment; `vite build` unless --no-build; then uvicorn of the backend virtual
// environment on e2e/demo_app.py, on a new data folder under data/demo/ of the repository.
// Nothing is ever deleted: each launch leaves its folder in place (empty data/demo/ by hand).
import { spawn, spawnSync } from 'node:child_process';
import { mkdirSync, mkdtempSync } from 'node:fs';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';
import { FRONTEND, ROOT, ensureEnvironment, venvPython } from './lib/env.mjs';

const HOST = '127.0.0.1';
const DEFAULT_PORT = 8770;
const PREFIX = 'run-';

const HELP = `usage: node scripts/demo.mjs [options]
  --port N        port of the server (default ${DEFAULT_PORT})
  --fail-manual   the read of the manual input answers a 500
  --no-build      do not run vite build first
  --dry-run       print {host, port, data_dir, fail_manual} as JSON and exit
  --help          this text`;

/** Create a new, empty data folder under `root` (made if needed) and return its path. */
export function createDemoDataDir(root) {
  mkdirSync(root, { recursive: true });
  return mkdtempSync(join(root, PREFIX));
}

function parse(argv) {
  const options = { port: DEFAULT_PORT, failManual: false, build: true, dryRun: false, help: false };
  for (let i = 0; i < argv.length; i += 1) {
    const arg = argv[i];
    if (arg === '--port') options.port = Number(argv[++i]);
    else if (arg === '--fail-manual') options.failManual = true;
    else if (arg === '--no-build') options.build = false;
    else if (arg === '--dry-run') options.dryRun = true;
    else if (arg === '--help' || arg === '-h') options.help = true;
    else throw new Error(`unknown option ${arg}`);
  }
  if (!Number.isInteger(options.port) || options.port < 1 || options.port > 65535) {
    throw new Error('--port needs a port number');
  }
  return options;
}

function main() {
  let options;
  try {
    options = parse(process.argv.slice(2));
  } catch (error) {
    console.error(`${error.message}\n${HELP}`);
    process.exit(2);
  }
  if (options.help) {
    console.log(HELP);
    return;
  }
  const demoRoot = join(ROOT, 'data', 'demo');
  if (options.dryRun) {
    const suffix = Math.random().toString(36).slice(2, 8).padEnd(6, '0');
    const data_dir = join(demoRoot, `${PREFIX}${suffix}`);
    console.log(JSON.stringify({ host: HOST, port: options.port, data_dir, fail_manual: options.failManual }));
    return;
  }

  try {
    ensureEnvironment();
  } catch (error) {
    console.error(error instanceof Error ? error.message : error);
    process.exit(1);
  }
  if (options.build) {
    const build = spawnSync('npm run build', { cwd: FRONTEND, stdio: 'inherit', shell: true });
    if (build.status !== 0) process.exit(build.status ?? 1);
  }

  const dataDir = createDemoDataDir(demoRoot);
  console.log(`[demo] data folder ${dataDir} (left in place; remove it by hand, server stopped)`);
  const env = {
    ...process.env,
    CLASHPILOT_DATA_DIR: dataDir,
    CLASHPILOT_SOLVER_MAX_TIME_S: '5',
    CLASHPILOT_COC_TOKEN: '',
    CLASHPILOT_HOST: HOST,
    CLASHPILOT_PORT: String(options.port),
  };
  if (options.failManual) env.CLASHPILOT_DEMO_FAIL_MANUAL = '1';
  else delete env.CLASHPILOT_DEMO_FAIL_MANUAL;

  const child = spawn(
    venvPython(),
    ['-m', 'uvicorn', 'demo_app:create_app', '--factory', '--app-dir', 'e2e', '--host', HOST, '--port', String(options.port)],
    { cwd: ROOT, stdio: 'inherit', env },
  );
  const stop = () => {
    if (process.platform === 'win32') spawnSync('taskkill', ['/pid', String(child.pid), '/t', '/f'], { stdio: 'ignore' });
    else child.kill('SIGTERM');
  };
  child.on('exit', (code) => process.exit(code ?? 0));
  for (const signal of ['SIGINT', 'SIGTERM']) {
    process.on(signal, () => {
      stop();
      process.exit(0);
    });
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) main();
