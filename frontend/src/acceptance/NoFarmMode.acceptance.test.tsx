/**
 * T06 acceptance tests: no farm mode any more in the interface (frozen with the exam commit).
 *
 * Guarantee: the Réglages have no « Ressources » section any more; the page « Que faire
 * maintenant ? » shows neither « Ressources à farmer » nor « Coût : »; the manual input no longer
 * shows the notice of the « je farme ce qu'il faut » mode; the Stratégie page saves the preferences
 * without `farm_mode`.
 *
 * Readings fixed here:
 *
 * - The stubbed server still answers as an older one would: a stored preferences document holding
 *   `farm_mode` "on_demand", and a `recommendations/now` answer whose actions carry a `cost` and
 *   which carries `farm_targets`. The interface shows none of it, whatever the answer holds: no
 *   section headed « Ressources », no checkbox « Je farme ce qu'il faut… », no text « Ressources à
 *   farmer », « À farmer avant » nor « Coût : », no notice « Mode « je farme ce qu'il faut » : rien
 *   à saisir ici ».
 * - Each absence is read once the page shows something that exists today: the sections Connexions,
 *   Guerres and Notifications of `/reglages`, the action cards of `/maintenant` (an `article` headed
 *   by the action's name), the builder count field of the manual input (`#saisie` of `/importer`).
 * - « saves the preferences without `farm_mode` »: « Calculer mon plan » of `/strategie` still sends
 *   `PUT .../preferences` with the page's choices (the stored strategy among them), and that body
 *   holds no `farm_mode` key, even when the stored document held one.
 * - Texts are read on `textContent` with white space collapsed; an apostrophe may be typographic.
 */
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "../App";

// ---------------------------------------------------------------------------------- fetch stub

type Call = { method: string; path: string; search: string; body: string };
type Reply = { status?: number; body?: unknown };
type Handler = (call: Call) => Reply | undefined;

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
  return new Response(JSON.stringify(body ?? null), {
    status,
    headers: { "content-type": "application/json" },
  });
}

function installFetch(handler: Handler): void {
  calls = [];
  router.dispatch = async (input, init) => {
    const request =
      input instanceof Request
        ? input
        : new Request(new URL(String(input), window.location.href), init as RequestInit);
    const url = new URL(request.url);
    const call: Call = {
      method: request.method.toUpperCase(),
      path: url.pathname,
      search: url.search,
      body: await request.clone().text(),
    };
    calls.push(call);
    const reply = handler(call);
    if (reply === undefined) {
      return json(404, { detail: { code: "not_found", message: "Introuvable." } });
    }
    return json(reply.status ?? 200, reply.body);
  };
  vi.stubGlobal("fetch", (input: unknown, init?: unknown) => router.dispatch(input, init));
}

// -------------------------------------------------------------------------------------- fixtures

const TAG = "QV2L8RJ";
const VILLAGE = `/api/villages/${TAG}`;
const PREFS = `${VILLAGE}/preferences`;
const PLANS = `${VILLAGE}/plans`;
const LATEST = `${VILLAGE}/plans/latest`;
const NOW_ACTIONS = `${VILLAGE}/recommendations/now`;
const MANUAL = `${VILLAGE}/manual`;

const NOW = Math.floor(Date.now() / 1000);
const DAY = 86_400;
const HOUR = 3_600;
const ZONE = "Asia/Tokyo";

/** A preferences document stored before this task: it still names a farm mode. */
const OLD_PREFS = { farm_mode: "on_demand", strategy: "defense" };

const PACK = { pack_id: "pack-alpha", game_version: "7.1-test", fictional: false };
const HEURISTIC = { kind: "heuristic", objective: 10, bound: null, gap_abs: null, scope: "" };
const PROFILE = {
  tz: ZONE,
  weekly: [],
  exceptions: [],
  policy: { mode: "strict", tolerance_minutes: 0, max_logins_per_day: null },
};

const STRATEGIES = {
  strategies: [
    { key: "balanced", label: "Équilibrée", weights: {} },
    { key: "defense", label: "Défense", weights: {} },
  ],
};

function planOut(base: "home" | "builder") {
  return {
    plan_id: base === "home" ? 14 : 15,
    now: NOW,
    timezone: ZONE,
    horizon_days: 90,
    horizon_end: NOW + 90 * DAY,
    engine: "auto",
    profile: "fast",
    reproducible: false,
    input_hash: "f".repeat(64),
    score: 9.5,
    proof: HEURISTIC,
    pack: PACK,
    assignments: [],
    excluded: [],
    warnings: [],
    stale: false,
    strategy: null,
    composition: [],
    goal: null,
    war_windows: [],
    critical_path: false,
    town_hall_skip_lanes: [],
    composition_first: false,
  };
}

const CANNON = { task_id: "9300004:0:3", name: "Canon de foire", at: NOW - 600 };
const MIST = { task_id: "9300009:0:2", name: "Tour à brume", at: NOW + 2 * HOUR };
const CANNON_COST = { gold: 2_200_000, elixir: 50_000 };
const MIST_COST = { gold: 500_000, elixir: 450_000 };

function action(
  task: { task_id: string; name: string; at: number },
  kind: "start" | "overdue",
  cost: Record<string, number>,
) {
  return {
    task_id: task.task_id,
    name: task.name,
    action: kind,
    at: kind === "overdue" ? NOW : task.at,
    end: task.at + 5 * HOUR,
    lane: "builder",
    lane_slot: 0,
    why: { reasons: [{ code: "best_ratio", message: "Meilleur rapport.", value: null }] },
    advantages: [],
    drawbacks: [],
    reliability: { level: "high", factors: [] },
    counterfactual: null,
    float_s: null,
    critical: null,
    date_gain_s: null,
    cost,
    overdue_since: kind === "overdue" ? task.at : null,
  };
}

const WAIT = {
  task_id: null,
  name: "Attendre la prochaine fenêtre",
  action: "wait",
  at: NOW,
  end: null,
  lane: null,
  lane_slot: null,
  why: { reasons: [{ code: "asleep", message: "Tu dors.", value: null }] },
  advantages: [],
  drawbacks: [],
  reliability: { level: "high", factors: [] },
  counterfactual: null,
  float_s: null,
  critical: null,
  date_gain_s: null,
  cost: null,
  overdue_since: null,
};

/** `recommendations/now` as an older server answers it: costs on the actions, farm targets. */
const RECOMMENDATIONS = {
  plan_id: 14,
  now: NOW,
  timezone: ZONE,
  fictional: false,
  pack: PACK,
  proof: HEURISTIC,
  actions: [action(CANNON, "overdue", CANNON_COST), WAIT, action(MIST, "start", MIST_COST)],
  critical_alerts: [],
  farm_targets: {
    session_end: NOW + 3 * HOUR,
    totals: { gold: 2_700_000, elixir: 500_000 },
    payments: [
      { task_id: CANNON.task_id, name: CANNON.name, at: CANNON.at, cost: CANNON_COST },
      { task_id: MIST.task_id, name: MIST.name, at: MIST.at, cost: MIST_COST },
    ],
  },
};

const PROVENANCE = { value: 1, status: "confirmed", source: "export", as_of: NOW };

const STATE = {
  village_id: TAG,
  snapshot_id: 1,
  tag: `#${TAG}`,
  exported_at: NOW - DAY,
  format_version: "2026-11",
  items: [],
  running: [],
  unknown_ids: [],
  unknown_sections: [],
  warnings: [],
  builders: PROVENANCE,
  builder_base_builders: PROVENANCE,
};

/** `GET .../manual` as the API answers it until the manual input loses its other keys (T09). */
const MANUAL_DOC = {
  village_id: TAG,
  resources: {},
  builders_total: 5,
  builder_base_builders: 2,
  magic_items: {},
  gold_pass: null,
  farm_rate: {},
  storage_override: {},
  events: [],
  source: "manual",
  updated_at: NOW - DAY,
};

function parsed(call: Call): Record<string, unknown> {
  return (call.body === "" ? {} : JSON.parse(call.body)) as Record<string, unknown>;
}

function baseOfQuery(call: Call): string {
  return new URLSearchParams(call.search).get("base") ?? "home";
}

/** The stub server: `prefs` is the stored document of each base, replaced by each PUT. */
function world(prefs: Record<string, unknown>): Handler {
  const stored: Record<string, Record<string, unknown>> = {
    home: { ...prefs },
    builder: { ...prefs },
  };
  return (call) => {
    if (call.path === PREFS) {
      const base = baseOfQuery(call);
      if (call.method === "PUT") {
        stored[base] = parsed(call);
      }
      return { body: stored[base] ?? {} };
    }
    if (call.method === "PUT" && call.path === MANUAL) {
      return { body: { ...MANUAL_DOC, ...parsed(call), updated_at: NOW } };
    }
    if (call.method === "PUT" && call.path === `${VILLAGE}/schedule`) {
      return { body: parsed(call) };
    }
    if (call.method === "POST" && call.path === PLANS) {
      return { status: 201, body: planOut(parsed(call).base === "builder" ? "builder" : "home") };
    }
    if (call.method !== "GET") {
      return undefined;
    }
    switch (call.path) {
      case NOW_ACTIONS:
        return { body: RECOMMENDATIONS };
      case LATEST:
        return { body: planOut(baseOfQuery(call) === "builder" ? "builder" : "home") };
      case MANUAL:
        return { body: MANUAL_DOC };
      case `${VILLAGE}/state`:
        return { body: STATE };
      case `${VILLAGE}/schedule`:
        return { body: PROFILE };
      case "/api/meta/strategies":
        return { body: STRATEGIES };
      case "/api/gamedata/packs":
        return { body: [] };
      default:
        return undefined;
    }
  };
}

// ----------------------------------------------------------------------------------- helpers

const FARM_BOX = /je farme ce qu['’]il faut/i;
const NOTHING_TO_TYPE = /Mode\s*«\s*je farme ce qu['’]il faut\s*»/i;
const FARM_TITLE = /Ressources\s*à\s*farmer/i;
const FARM_BEFORE = /farmer\s*avant/i;
const COST = /Coût\s*:/;
const COMPUTE = "Calculer mon plan";

function open(route: string): void {
  localStorage.setItem("clashpilot.village", TAG);
  window.history.pushState({}, "", route);
}

function textOf(node: Node): string {
  return (node.textContent ?? "").replace(/\s+/g, " ").trim();
}

function main(): HTMLElement {
  return screen.getByRole("main");
}

function mainText(): string {
  return textOf(main());
}

/** Lets the requests still in flight answer and the page render them. */
function pause(): Promise<void> {
  return new Promise((done) => setTimeout(done, 80));
}

/** The select of the banner: the `header` of `Layout`, the one outside `main`. */
function selector(): HTMLSelectElement {
  const banners = [...document.querySelectorAll("header")].filter((h) => !h.closest("main"));
  expect(banners, "banner of the layout").toHaveLength(1);
  return within(banners[0] as HTMLElement).getByRole("combobox", {
    name: "Village affiché",
  }) as HTMLSelectElement;
}

/** Chooses the builder base in an earlier visit, on a route that reads nothing. */
async function rememberBuilderBase(): Promise<void> {
  window.history.pushState({}, "", "/nowhere");
  const visit = render(<App />);
  await userEvent.setup().selectOptions(selector(), "Base des ouvriers");
  visit.unmount();
  calls = [];
}

function sent(method: string, path: string, from = 0): Call[] {
  return calls.slice(from).filter((c) => c.method === method && c.path === path);
}

async function request(method: string, path: string, from = 0): Promise<Call> {
  await waitFor(() => expect(sent(method, path, from), `${method} ${path}`).not.toHaveLength(0));
  return sent(method, path, from).at(-1) as Call;
}

function headingNames(): string[] {
  return within(main())
    .queryAllByRole("heading")
    .map((heading) => textOf(heading));
}

/** The action card of `/maintenant` headed by `name`. */
function card(name: string): HTMLElement {
  const cards = [...main().querySelectorAll<HTMLElement>("article")].filter((article) => {
    const heading = article.querySelector("h1, h2, h3, h4");
    return heading !== null && textOf(heading) === name;
  });
  expect(cards, `card « ${name} »`).toHaveLength(1);
  return cards[0] as HTMLElement;
}

function expectNoFarmBox(): void {
  const boxes = within(main())
    .queryAllByRole("checkbox")
    .filter((box) => FARM_BOX.test(box.getAttribute("aria-label") ?? labelOf(box)));
  expect(boxes, "checkbox « Je farme ce qu'il faut »").toHaveLength(0);
  expect(mainText()).not.toMatch(FARM_BOX);
}

function labelOf(element: HTMLElement): string {
  const input = element as HTMLInputElement;
  return [...(input.labels ?? [])].map((label) => textOf(label)).join(" ");
}

beforeEach(() => {
  localStorage.clear();
  document.documentElement.removeAttribute("lang");
  window.history.pushState({}, "", "/nowhere");
  installFetch(() => undefined);
});

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

// ------------------------------------------------------------------------------------ Réglages

describe("Réglages without a Ressources section", () => {
  it("shows the other sections and no farm setting, for a stored farm mode too", async () => {
    installFetch(world(OLD_PREFS));
    open("/reglages");
    render(<App />);

    await waitFor(() => {
      const names = headingNames();
      for (const section of ["Connexions", "Guerres", "Notifications"]) {
        expect(names, `section « ${section} »`).toContain(section);
      }
    });
    await request("GET", `${VILLAGE}/schedule`);
    await pause();

    expect(headingNames()).not.toContain("Ressources");
    expect(within(main()).queryAllByRole("heading", { name: /^\s*Ressources\s*$/ })).toHaveLength(
      0,
    );
    expectNoFarmBox();
  });

  it("has no farm setting on the builder base either", async () => {
    installFetch(world(OLD_PREFS));
    await rememberBuilderBase();
    open("/reglages");
    render(<App />);

    await waitFor(() => expect(headingNames()).toContain("Connexions"));
    await request("GET", `${VILLAGE}/schedule`);
    await pause();

    expect(headingNames()).not.toContain("Ressources");
    expectNoFarmBox();
  });
});

// ------------------------------------------------------------------------- Que faire maintenant ?

describe("Que faire maintenant ? without farm targets nor costs", () => {
  it("shows the action cards and neither « Ressources à farmer » nor « Coût : »", async () => {
    installFetch(world({}));
    open("/maintenant");
    render(<App />);

    await waitFor(() => expect(card(MIST.name)).toBeTruthy());
    await waitFor(() => expect(card(CANNON.name)).toBeTruthy());
    await pause();

    const text = mainText();
    expect(text).not.toMatch(FARM_TITLE);
    expect(text).not.toMatch(FARM_BEFORE);
    expect(text).not.toMatch(COST);
    for (const name of [CANNON.name, MIST.name, WAIT.name]) {
      const found = [...main().querySelectorAll<HTMLElement>("article")].filter((article) =>
        textOf(article).includes(name),
      );
      for (const article of found) {
        expect(textOf(article), `card « ${name} »`).not.toMatch(COST);
      }
    }
    expect(headingNames().filter((name) => FARM_TITLE.test(name))).toHaveLength(0);
  });
});

// ----------------------------------------------------------------------------- Saisie manuelle

describe("Saisie manuelle without the farm mode notice", () => {
  it("shows no « je farme ce qu'il faut » notice on the home village", async () => {
    installFetch(world(OLD_PREFS));
    open("/importer#saisie");
    render(<App />);

    await request("GET", MANUAL);
    await waitFor(() =>
      expect(screen.getByRole("spinbutton", { name: "Nombre de constructeurs" })).toBeTruthy(),
    );
    await pause();

    expect(mainText()).not.toMatch(NOTHING_TO_TYPE);
    expect(mainText()).not.toMatch(/ne servent plus au plan/i);
  });

  it("shows no « je farme ce qu'il faut » notice on the builder base", async () => {
    installFetch(world(OLD_PREFS));
    await rememberBuilderBase();
    open("/importer#saisie");
    render(<App />);

    await request("GET", MANUAL);
    await waitFor(() =>
      expect(screen.getByRole("spinbutton", { name: "Ouvriers de la base" })).toBeTruthy(),
    );
    await pause();

    expect(mainText()).not.toMatch(NOTHING_TO_TYPE);
    expect(mainText()).not.toMatch(/ne servent plus au plan/i);
  });
});

// ------------------------------------------------------------------------------------ Stratégie

describe("Stratégie saves the preferences without farm_mode", () => {
  it("sends the page's choices with no farm_mode key, then posts the plan", async () => {
    installFetch(world(OLD_PREFS));
    open("/strategie");
    render(<App />);
    const user = userEvent.setup();

    await waitFor(() =>
      expect((screen.getByRole("radio", { name: "Défense" }) as HTMLInputElement).checked).toBe(
        true,
      ),
    );
    await pause();
    const mark = calls.length;
    await user.click(screen.getByRole("button", { name: COMPUTE }));

    const post = await request("POST", PLANS, mark);
    const put = await request("PUT", PREFS, mark);
    expect(calls.indexOf(put), "PUT preferences before POST plans").toBeLessThan(
      calls.indexOf(post),
    );
    const body = parsed(put);
    expect(body.strategy).toBe("defense");
    expect(Object.keys(body), "keys of the PUT preferences body").not.toContain("farm_mode");
    expect(parsed(post)).not.toHaveProperty("farm_mode");
  });
});
