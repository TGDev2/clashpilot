// Acceptance test of T04: audit probes renamed after what they check, formatted like the rest of the
// project and freed from their `verify.mjs` exceptions; the Node version announced is the one verified.
// Each test reads the repository as it is (tracked files, committed sources): nothing is run twice.
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { existsSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import test from 'node:test';
import { BACKEND, ROOT, venvPython } from './lib/env.mjs';

const THIS_FILE = 'scripts/housekeeping.acceptance.test.mjs';

// old path -> { renamed path, test functions, parametrize decorators, `assert` statements }.
// The functions, decorators and statement counts are those of the probes before the rename.
const PROBES = [
  {
    old: 'backend/tests/unit/audit_c03_test.py',
    path: 'backend/tests/unit/test_strict_avoidable_idle_gap.py',
    tests: ['test_no_builder_waits_while_a_task_could_start'],
    parametrize: ['@pytest.mark.parametrize("engine", ["baseline", "rollout", "auto"])', '@pytest.mark.parametrize("seed", [1, 2])'],
    asserts: 2,
  },
  {
    old: 'backend/tests/unit/audit_c03_guards_test.py',
    path: 'backend/tests/unit/test_strict_rollout_guards.py',
    tests: [
      'test_fixed_strict_rollout_plan_is_valid_within_max_rollouts',
      'test_strict_rollout_with_a_small_budget_is_valid_within_it',
      'test_the_fix_leaves_progress_plans_unchanged',
      'test_the_fix_keeps_objective_config_and_strategies',
    ],
    parametrize: [
      '@pytest.mark.parametrize("seed", [1, 2])',
      '@pytest.mark.parametrize("budget", [10, 3])',
      '@pytest.mark.parametrize("engine", ["rollout", "auto"])',
    ],
    asserts: 12,
  },
  {
    old: 'backend/tests/unit/audit_c11_test.py',
    path: 'backend/tests/unit/test_concurrent_plan_writes.py',
    tests: [
      'test_two_concurrent_task_started_are_not_both_recorded',
      'test_plan_computed_before_an_event_does_not_become_the_latest_after_it',
    ],
    parametrize: [],
    asserts: 12,
  },
  {
    old: 'backend/tests/acceptance/audit_c04_test.py',
    path: 'backend/tests/acceptance/test_running_boost_plan_acceptance.py',
    tests: ['test_an_active_boost_changes_the_plan_or_is_flagged_in_it'],
    parametrize: [],
    asserts: 3,
  },
];

function read(path) {
  return readFileSync(join(ROOT, path), 'utf8');
}

function testFunctions(source) {
  return [...source.matchAll(/^(?:async\s+)?def (test_\w+)\(/gm)].map((match) => match[1]);
}

function parametrizeLines(source) {
  return [...new Set(source.split(/\r?\n/).map((line) => line.trim()).filter((line) => line.startsWith('@pytest.mark.parametrize(')))];
}

function assertCount(source) {
  return (source.match(/^\s*assert\b/gm) ?? []).length;
}

function ruff(args) {
  return spawnSync(venvPython(), ['-m', 'ruff', ...args], { cwd: BACKEND, encoding: 'utf8' });
}

function trackedFiles() {
  const listed = spawnSync('git', ['ls-files', 'scripts', 'backend'], { cwd: ROOT, encoding: 'utf8' });
  assert.equal(listed.status, 0, listed.stderr);
  return listed.stdout.split(/\r?\n/).filter(Boolean);
}

test('each audit probe is replaced by a file named after what it checks', () => {
  for (const probe of PROBES) {
    assert.equal(existsSync(join(ROOT, probe.old)), false, `${probe.old} must be renamed`);
    assert.equal(existsSync(join(ROOT, probe.path)), true, `${probe.path} is missing`);
  }
});

test('each renamed probe keeps its test functions, parametrizations and assertions', () => {
  for (const probe of PROBES) {
    assert.equal(existsSync(join(ROOT, probe.path)), true, `${probe.path} is missing`);
    const source = read(probe.path);
    assert.deepEqual(testFunctions(source), probe.tests, `${probe.path}: test functions`);
    assert.deepEqual(parametrizeLines(source).sort(), [...probe.parametrize].sort(), `${probe.path}: parametrize`);
    assert.equal(assertCount(source), probe.asserts, `${probe.path}: assert statements`);
  }
  assert.deepEqual(
    PROBES.map((probe) => testFunctions(read(probe.path)).length),
    [1, 4, 2, 1],
  );
});

test('verify.mjs keeps one import-layout exception and no format exclusion', () => {
  const source = read('scripts/verify.mjs');
  const layouts = /const FROZEN_IMPORT_LAYOUTS = \[([^\]]*)\]/.exec(source);
  assert.ok(layouts, 'FROZEN_IMPORT_LAYOUTS is no longer declared as a list');
  assert.deepEqual([...layouts[1].matchAll(/'([^']*)'/g)].map((m) => m[1]), [
    'tests/acceptance/test_cpsat_planner_acceptance.py:I001',
  ]);
  const excludes = /const FROZEN_FORMAT_EXCLUDES = \[([^\]]*)\]/.exec(source);
  if (excludes) {
    assert.deepEqual([...excludes[1].matchAll(/['"]([^'"]*)['"]/g)].map((m) => m[1]), []);
  }
});

test('no tracked file under scripts/ or backend/ keeps an audit_c name or reference', () => {
  const offenders = [];
  for (const file of trackedFiles()) {
    if (file === THIS_FILE) continue;
    if (file.includes('audit_c')) {
      offenders.push(`${file} (path)`);
      continue;
    }
    if (!existsSync(join(ROOT, file))) continue;
    if (read(file).includes('audit_c')) offenders.push(file);
  }
  assert.deepEqual(offenders, []);
});

test('ruff finds a clean file clean (the lint runner works)', () => {
  const witness = 'tests/unit/test_plan_write_race.py';
  assert.equal(existsSync(join(BACKEND, witness)), true);
  for (const args of [['check', witness], ['format', '--check', witness]]) {
    const run = ruff(args);
    assert.equal(run.status, 0, `ruff ${args.join(' ')} on ${witness}:\n${run.stdout}${run.stderr}`);
  }
});

test('ruff check and ruff format --check pass on the renamed probes without any exception', () => {
  const files = PROBES.map((probe) => probe.path.replace(/^backend\//, ''));
  for (const file of files) {
    assert.equal(existsSync(join(BACKEND, file)), true, `${file} is missing`);
  }
  for (const args of [['check', ...files], ['format', '--check', ...files]]) {
    const run = ruff(args);
    assert.equal(run.status, 0, `ruff ${args[0]}:\n${run.stdout}${run.stderr}`);
  }
});

test('package.json announces the Node version that is verified', () => {
  assert.equal(JSON.parse(read('package.json')).engines.node, '>=22.14.0');
});

test('the README prerequisites announce Node.js 22.14 and leave the Node 24 migration as separate work', () => {
  const readme = read('README.md');
  assert.ok(!readme.includes('Node.js 24 ou plus récent'), 'the README still asks for Node.js 24 or newer');
  const section = /^## Prérequis\s*$([\s\S]*?)(?=^## |(?![\s\S]))/m.exec(readme);
  assert.ok(section, 'the README has no "Prérequis" section');
  const text = section[1];
  assert.match(text, /Node\.js 22\.14/);
  assert.match(text, /vérifi/i, 'Node.js 22.14 must be presented as the verified version');
  assert.match(text, /Node(?:\.js)? 24/, 'the Node 24 migration is not mentioned');
  assert.match(text, /séparé/i, 'the Node 24 migration must be said to be separate work');
  assert.match(text, /non (?:fait|réalisé)|pas (?:encore )?(?:fait|réalisé)|reste à faire|à faire/i, 'the Node 24 migration must be said not to be done');
});
