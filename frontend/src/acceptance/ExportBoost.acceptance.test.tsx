/**
 * Acceptance tests for audit finding C04, UI side (frozen with the exam commit): "Que faire
 * maintenant ?" warns that a boost was running when the village was exported.
 *
 * Contract: when `GET /api/villages/{id}/plans/latest` answers `warnings` holding
 * `export_boost_active`, `/maintenant` shows an element of role `alert` with the text
 * `fr.now.boostActive`; without that code, no alert carries it. Other alerts may be on the page, so
 * the alert is found by its text, read on `textContent` with white space collapsed.
 */
import { render, screen, waitFor } from "@testing-library/react";
import { App } from "../App";
import { fr } from "../i18n/fr";

// ---------------------------------------------------------------------------------- fetch stub

type Call = { method: string; path: string };

const router = vi.hoisted(() => ({
  dispatch: (_input: unknown, _init?: unknown): Promise<Response> =>
    Promise.reject(new Error("fetch is not stubbed")),
}));
vi.hoisted(() => {
  globalThis.fetch = ((input: unknown, init?: unknown) =>
    router.dispatch(input, init)) as typeof fetch;
});

let calls: Call[] = [];

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

function installFetch(answers: Record<string, unknown>): void {
  calls = [];
  router.dispatch = async (input, init) => {
    const request =
      input instanceof Request
        ? input
        : new Request(new URL(String(input), window.location.href), init as RequestInit);
    const call = { method: request.method.toUpperCase(), path: new URL(request.url).pathname };
    calls.push(call);
    const body = call.method === "GET" ? answers[call.path] : undefined;
    return body === undefined
      ? json(404, { detail: { code: "not_found", message: "Introuvable." } })
      : json(200, body);
  };
  vi.stubGlobal("fetch", (input: unknown, init?: unknown) => router.dispatch(input, init));
}

// -------------------------------------------------------------------------------------- fixtures

const TAG = "WQ8PL2V";
const VILLAGE = `/api/villages/${TAG}`;
const LATEST = `${VILLAGE}/plans/latest`;

const HOUR = 3_600;
const DAY = 86_400;
const NOW = Math.floor(Date.now() / 1000 / 60) * 60;
const ZONE = "America/Sao_Paulo";
const PACK = { pack_id: "pack-brume", game_version: "7.2-test", fictional: false };
const HEURISTIC = { kind: "heuristic", objective: 10, bound: null, gap_abs: null, scope: "" };
const TOWER = "Tour des lucioles";

const START = {
  task_id: "9400017:1:2",
  name: TOWER,
  action: "start",
  at: NOW + 3 * HOUR,
  end: NOW + 9 * HOUR,
  lane: "builder",
  lane_slot: 1,
  cost: null,
  why: { reasons: [{ code: "best_ratio", message: "Meilleur rapport.", value: null }] },
  advantages: [],
  drawbacks: [],
  reliability: { level: "high", factors: [] },
  counterfactual: null,
  float_s: null,
  critical: null,
  date_gain_s: null,
  overdue_since: null,
};

/** An alert the page already shows today: the builders standing idle. */
const BUILDERS_STOPPED = {
  code: "lane_stopped",
  lane: "builder",
  planned_start: null,
  delay_s: null,
};

function world(warnings: string[], criticalAlerts: unknown[] = []): Record<string, unknown> {
  return {
    [`${VILLAGE}/recommendations/now`]: {
      plan_id: 21,
      now: NOW,
      timezone: ZONE,
      fictional: false,
      pack: PACK,
      proof: HEURISTIC,
      actions: [START],
      critical_alerts: criticalAlerts,
      farm_targets: null,
    },
    [LATEST]: {
      plan_id: 21,
      now: NOW,
      timezone: ZONE,
      horizon_days: 90,
      horizon_end: NOW + 90 * DAY,
      engine: "auto",
      profile: "fast",
      reproducible: false,
      input_hash: "e".repeat(64),
      score: 8.25,
      proof: HEURISTIC,
      pack: PACK,
      assignments: [],
      excluded: [],
      warnings,
      stale: false,
      strategy: null,
      composition: [],
      goal: null,
      war_windows: [],
      critical_path: false,
      town_hall_skip_lanes: [],
      composition_first: false,
      farm_mode: "tracked",
    },
    [`${VILLAGE}/preferences`]: {},
  };
}

// ----------------------------------------------------------------------------------- helpers

function collapse(text: string): string {
  return text.replace(/\s+/g, " ").trim();
}

/** The elements of role `alert` whose text holds `text`. */
function alertsSaying(text: string): HTMLElement[] {
  return screen
    .queryAllByRole("alert")
    .filter((alert) => collapse(alert.textContent ?? "").includes(collapse(text)));
}

function boostText(): string {
  const text = (fr.now as Record<string, unknown>).boostActive;
  expect(text, "fr.now.boostActive is missing from i18n/fr.ts").toBeTypeOf("string");
  expect(collapse(String(text)), "fr.now.boostActive is empty").not.toBe("");
  return String(text);
}

async function openNow(): Promise<void> {
  localStorage.setItem("clashpilot.village", TAG);
  window.history.pushState({}, "", "/maintenant");
  render(<App />);
  await waitFor(() => expect(screen.getByRole("heading", { name: TOWER })).toBeTruthy());
  await waitFor(() => expect(calls.map((c) => c.path)).toContain(LATEST));
  // Lets the latest plan answer and the page render it.
  await new Promise((done) => setTimeout(done, 80));
}

beforeEach(() => {
  localStorage.clear();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

// ----------------------------------------------------------------------------------------- tests

describe("Que faire maintenant ?: a boost was running at the export", () => {
  it("finds an alert by its text (witness on the idle builders alert)", async () => {
    installFetch(world([], [BUILDERS_STOPPED]));
    await openNow();

    expect(alertsSaying(fr.now.stopped("Les ouvriers", true))).toHaveLength(1);
  });

  it("shows an alert when the latest plan warns export_boost_active", async () => {
    const text = boostText();
    installFetch(world(["no_farm_rate", "export_boost_active"]));
    await openNow();

    await waitFor(() => expect(alertsSaying(text)).not.toHaveLength(0));
  });

  it("shows it next to the other alerts of the page", async () => {
    const text = boostText();
    installFetch(world(["export_boost_active"], [BUILDERS_STOPPED]));
    await openNow();

    await waitFor(() => expect(alertsSaying(text)).not.toHaveLength(0));
    expect(alertsSaying(fr.now.stopped("Les ouvriers", true))).toHaveLength(1);
  });

  it.each([
    ["no warning", []],
    ["other warnings only", ["no_farm_rate", "war_detection_unavailable"]],
  ])("shows no such alert with %s", async (_name, warnings) => {
    const text = boostText();
    installFetch(world(warnings, [BUILDERS_STOPPED]));
    await openNow();

    expect(alertsSaying(text)).toHaveLength(0);
  });
});
