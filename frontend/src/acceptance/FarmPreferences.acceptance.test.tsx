/**
 * E36 acceptance tests: the "je farme ce qu'il faut" setting, the village preferences in the
 * interface, the farm targets of `/maintenant` and their README section (frozen with the exam
 * commit).
 *
 * Contract of the UI these tests drive (everything is French, labels come from `fr.ts`; the UI
 * computes no plan). The current village is `localStorage["clashpilot.village"]`; the base shown is
 * chosen with the `<select>` "Village affiché" of the banner (E33), before the page is opened. Texts
 * are read on `textContent` with white space collapsed, so sibling elements need real text nodes
 * between them. An apostrophe may be typographic (’).
 *
 * Preferences (E35 API): `GET` and `PUT /api/villages/{id}/preferences`, with `?base=builder` for
 * the builder base and no `base` (or `base=home`) for the home village. They are only read and
 * written for the base shown. A `PUT` body holds only the keys `farm_mode`, `strategy`,
 * `composition`, `critical_path`, `town_hall_skip_lanes`, `composition_first`; a key left out reads
 * as its server default (tracked, null, [], false, [], false), so the tests compare bodies with
 * those defaults filled in.
 *
 * `/reglages`: a section headed "Ressources" (`h2`) holds one checkbox "Je farme ce qu'il faut (pas
 * de stock ni de revenu à saisir)", checked when the stored `farm_mode` is "on_demand". Checking or
 * unchecking it sends `PUT .../preferences` with `farm_mode` "on_demand" or "tracked" and every other
 * stored preference unchanged, then the page says "Réglage enregistré.".
 *
 * `/strategie`: the strategy radio, the composition (ids in the "Composition" field) and the three
 * checkboxes are filled from the stored preferences. "Calculer mon plan" first sends `PUT
 * .../preferences` with the page's choices (the stored `farm_mode` kept), then `POST .../plans` with
 * exactly the keys it sends today: `strategy` when one is chosen, `composition` when it names units,
 * `critical_path` / `town_hall_skip_lanes: ["lab"]` / `composition_first` only when checked, `base`
 * only for the builder base.
 *
 * `/maintenant`: "Calculer mon plan" still posts `{}` and writes no preference. When
 * `recommendations/now` carries `farm_targets`, the page shows "À farmer avant {heure} :" followed by
 * the totals, and one line "{heure} – {nom} : {coût}" per payment. A cost reads as `formatNumber`
 * next to the resource name ("Or 2 700 000" or "2 700 000 Or"); an hour is `formatInZone` in the
 * answer's zone, or its time part alone. Each `start` action card (`article` headed by its name) shows
 * its `cost` the same way. A tracked answer (no `farm_targets`, no `cost`) shows none of it.
 *
 * Manual input (`#saisie` of `/importer`): when the base shown stores `farm_mode` "on_demand", its
 * stock fields, status selects and hourly income fields are gone and the form says "Mode « je farme
 * ce qu'il faut » : rien à saisir ici"; the other base's resources, the builder counts, the magic
 * items and the events stay. Without preference the form is the one of today.
 *
 * README: a `##` or `###` section whose heading says "farme ce qu'il faut" explains the setting of
 * Réglages, the stock and income no longer typed, the storage cap (plafond des réserves), "À farmer
 * avant", the stored preferences (Stratégie, "Calculer mon plan") and that they are kept per village.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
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
/** The zone of the answers: neither UTC nor the zone of the machine running the tests. */
const ZONE = "Asia/Tokyo";

type Base = "home" | "builder";
type Prefs = Record<string, unknown>;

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

function planOut(base: Base) {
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
    farm_mode: "tracked",
  };
}

const CANNON = { task_id: "9300004:0:3", name: "Canon de foire", at: NOW + 600 };
const MIST = { task_id: "9300009:0:2", name: "Tour à brume", at: NOW + 2 * HOUR };
const CANNON_COST = { gold: 2_200_000, elixir: 50_000 };
const MIST_COST = { gold: 500_000, elixir: 450_000 };
const SESSION_END = NOW + 3 * HOUR;

function action(
  task: { task_id: string; name: string; at: number },
  cost: Record<string, number> | null,
) {
  return {
    task_id: task.task_id,
    name: task.name,
    action: "start",
    at: task.at,
    end: task.at + 5 * HOUR,
    lane: "builder",
    lane_slot: 0,
    cost,
    why: { reasons: [{ code: "best_ratio", message: "Meilleur rapport.", value: null }] },
    advantages: [],
    drawbacks: [],
    reliability: { level: "high", factors: [] },
    counterfactual: null,
    float_s: null,
    critical: null,
    date_gain_s: null,
  };
}

const WAIT = {
  task_id: null,
  name: "Attendre la prochaine fenêtre",
  action: "wait",
  at: NOW + 4 * HOUR,
  end: null,
  lane: null,
  lane_slot: null,
  cost: null,
  why: { reasons: [{ code: "asleep", message: "Tu dors.", value: null }] },
  advantages: [],
  drawbacks: [],
  reliability: { level: "high", factors: [] },
  counterfactual: null,
  float_s: null,
  critical: null,
  date_gain_s: null,
};

/** The answer of `recommendations/now` for a plan farmed on demand, or for a tracked one. */
function recommendations(onDemand: boolean) {
  return {
    plan_id: 14,
    now: NOW,
    timezone: ZONE,
    fictional: false,
    pack: PACK,
    proof: HEURISTIC,
    actions: [
      action(CANNON, onDemand ? CANNON_COST : null),
      action(MIST, onDemand ? MIST_COST : null),
      WAIT,
    ],
    critical_alerts: [],
    farm_targets: onDemand
      ? {
          session_end: SESSION_END,
          totals: { gold: 2_700_000, elixir: 500_000 },
          payments: [
            { task_id: CANNON.task_id, name: CANNON.name, at: CANNON.at, cost: CANNON_COST },
            { task_id: MIST.task_id, name: MIST.name, at: MIST.at, cost: MIST_COST },
          ],
        }
      : null,
  };
}

const PROVENANCE = { value: 1, status: "confirmed", source: "export", as_of: NOW };

const STATE = {
  village_id: TAG,
  snapshot_id: 1,
  tag: `#${TAG}`,
  exported_at: NOW - DAY,
  format_version: "2026-11",
  items: [
    {
      data_id: 9300005,
      name: "Pique-lune",
      level: 1,
      count: 1,
      section: "units",
      village: "home",
      provenance: PROVENANCE,
    },
  ],
  running: [],
  unknown_ids: [],
  unknown_sections: [],
  warnings: [],
  resources: {},
  builders: PROVENANCE,
  builder_base_builders: PROVENANCE,
};

const EMPTY_MANUAL = {
  village_id: TAG,
  resources: {},
  builders_total: null,
  builder_base_builders: null,
  magic_items: {},
  gold_pass: {},
  farm_rate: {},
  storage_override: {},
  events: [],
  source: "manual",
  updated_at: null,
};

function parsed(call: Call): Record<string, unknown> {
  return (call.body === "" ? {} : JSON.parse(call.body)) as Record<string, unknown>;
}

/** The base a preferences request is about: the home village unless `?base=builder`. */
function baseOfQuery(call: Call): string {
  return new URLSearchParams(call.search).get("base") ?? "home";
}

type World = {
  prefs?: Partial<Record<Base, Prefs>>;
  onDemandReco?: boolean;
};

/** The stored preferences, as the stub keeps them: each PUT replaces the document of its base. */
let stored: Record<Base, Prefs> = { home: {}, builder: {} };

function world({ prefs = {}, onDemandReco = false }: World = {}): Handler {
  stored = { home: { ...(prefs.home ?? {}) }, builder: { ...(prefs.builder ?? {}) } };
  return (call) => {
    if (call.path === PREFS) {
      const base = baseOfQuery(call);
      if (base !== "home" && base !== "builder") {
        return { status: 422, body: { detail: { code: "invalid_request", message: "Base." } } };
      }
      if (call.method === "PUT") {
        stored[base] = parsed(call);
      }
      return { body: stored[base] };
    }
    if (call.method === "PUT" && call.path === MANUAL) {
      return { body: { ...EMPTY_MANUAL, ...parsed(call), updated_at: NOW } };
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
        return { body: recommendations(onDemandReco) };
      case LATEST:
        return { body: planOut(baseOfQuery(call) === "builder" ? "builder" : "home") };
      case MANUAL:
        return { body: EMPTY_MANUAL };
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

const FARM_BOX = "Je farme ce qu'il faut (pas de stock ni de revenu à saisir)";
const SAVED = "Réglage enregistré.";
const NOTHING_TO_TYPE = "Mode « je farme ce qu'il faut » : rien à saisir ici";
const COMPUTE = "Calculer mon plan";

function open(route: string): void {
  localStorage.setItem("clashpilot.village", TAG);
  window.history.pushState({}, "", route);
}

/** The text of an element as it reads, every run of white space (non-breaking too) as one space. */
function textOf(node: Node): string {
  return (node.textContent ?? "").replace(/\s+/g, " ").trim();
}

function main(): HTMLElement {
  return screen.getByRole("main");
}

function mainText(): string {
  return textOf(main());
}

function literal(text: string): string {
  return text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

/** A French phrase as a pattern: either apostrophe, any white space (or none) between words. */
function phrase(text: string): string {
  return literal(text).replace(/'/g, "['’]").replace(/ /g, "\\s*");
}

function exactly(text: string): RegExp {
  return new RegExp(`^\\s*${phrase(text)}\\s*$`);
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

/** Waits for a request of `method path` sent after the mark `from`, and returns the latest. */
async function request(method: string, path: string, from = 0): Promise<Call> {
  await waitFor(() => expect(sent(method, path, from), `${method} ${path}`).not.toHaveLength(0));
  return sent(method, path, from).at(-1) as Call;
}

/** Every preferences request so far is about `base`. */
function expectPrefsAbout(base: Base): void {
  const prefs = calls.filter((c) => c.path === PREFS);
  expect(prefs.length).toBeGreaterThan(0);
  for (const call of prefs) {
    expect(baseOfQuery(call), `${call.method} ${call.path}${call.search}`).toBe(base);
  }
}

const DEFAULTS: Prefs = {
  farm_mode: "tracked",
  strategy: null,
  composition: [],
  critical_path: false,
  town_hall_skip_lanes: [],
  composition_first: false,
};

/** A preferences document as the server reads it: only its six keys, defaults filled in. */
function preferencesOf(call: Call): Prefs {
  const body = parsed(call);
  for (const key of Object.keys(body)) {
    expect(Object.keys(DEFAULTS), `key ${key} of the PUT body`).toContain(key);
  }
  return { ...DEFAULTS, ...body };
}

function withDefaults(prefs: Prefs): Prefs {
  return { ...DEFAULTS, ...prefs };
}

/** The checkbox of the "Ressources" section of `/reglages`, once it is there. */
function farmBox(): Promise<HTMLInputElement> {
  return waitFor(farmBoxNow);
}

function farmBoxNow(): HTMLInputElement {
  const heading = within(main()).getByRole("heading", { name: "Ressources", level: 2 });
  const section = heading.closest("section");
  expect(section, "section « Ressources »").not.toBeNull();
  return within(section as HTMLElement).getByRole("checkbox", {
    name: exactly(FARM_BOX),
  }) as HTMLInputElement;
}

function radio(name: string): HTMLInputElement {
  return screen.getByRole("radio", { name }) as HTMLInputElement;
}

function checkbox(name: string): HTMLInputElement {
  return screen.getByRole("checkbox", { name: exactly(name) }) as HTMLInputElement;
}

function compositionIds(): string[] {
  const field = screen.getByRole("textbox", { name: "Composition" }) as HTMLInputElement;
  return field.value.match(/\d+/g) ?? [];
}

function stamp(epoch: number, options: Intl.DateTimeFormatOptions): string {
  return new Intl.DateTimeFormat("fr-FR", { ...options, timeZone: ZONE })
    .format(new Date(epoch * 1000))
    .replace(/\s+/g, " ");
}

/** An hour of the answer: `formatInZone` (date and time) or its time part alone. */
function hour(epoch: number): string {
  const full = stamp(epoch, { dateStyle: "short", timeStyle: "short" });
  const time = stamp(epoch, { timeStyle: "short" });
  return `(?:${phrase(full)}|${phrase(time)})`;
}

const LABELS: Record<string, string> = { gold: "Or", elixir: "Élixir" };

/** An amount as the app writes it: `formatNumber` beside the resource name, either side. */
function amount(resource: string, value: number): RegExp {
  const label = literal(LABELS[resource] as string);
  const number = new Intl.NumberFormat("fr-FR")
    .format(value)
    .replace(/\s+/g, " ")
    .replace(/ /g, "\\s");
  return new RegExp(
    `(?:${label}\\s*:?\\s*${number}(?!\\s?\\d)|(?<!\\d\\s?)${number}\\s*${label}(?![a-zà-ÿ]))`,
  );
}

function expectCosts(text: string, cost: Record<string, number>, where: string): void {
  for (const [resource, value] of Object.entries(cost)) {
    expect(text, `${where}: ${resource} ${value}`).toMatch(amount(resource, value));
  }
}

/** The deepest elements of `main` whose text matches `pattern`. */
function deepest(pattern: RegExp): HTMLElement[] {
  const matching = [...main().querySelectorAll<HTMLElement>("*")].filter((el) =>
    pattern.test(textOf(el)),
  );
  return matching.filter((el) => !matching.some((other) => other !== el && el.contains(other)));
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

describe("Réglages: section Ressources", () => {
  it("checks the box and saves on_demand, keeping the other preferences", async () => {
    const others = { strategy: "defense", critical_path: true, town_hall_skip_lanes: ["lab"] };
    installFetch(world({ prefs: { home: others } }));
    open("/reglages");
    render(<App />);
    const user = userEvent.setup();

    const box = await farmBox();
    await request("GET", PREFS);
    await pause();
    expect(box.checked).toBe(false);
    expect(mainText()).not.toContain(SAVED);

    const mark = calls.length;
    await user.click(box);
    const put = await request("PUT", PREFS, mark);
    expect(baseOfQuery(put)).toBe("home");
    expect(preferencesOf(put)).toEqual(withDefaults({ ...others, farm_mode: "on_demand" }));
    await waitFor(() => expect(mainText()).toMatch(new RegExp(phrase(SAVED))));
    expect((await farmBox()).checked).toBe(true);
    expectPrefsAbout("home");
  });

  it("starts checked from a stored on_demand and saves tracked when unchecked", async () => {
    installFetch(world({ prefs: { home: { farm_mode: "on_demand", composition: [9300005] } } }));
    open("/reglages");
    render(<App />);
    const user = userEvent.setup();

    await waitFor(() => expect(farmBoxNow().checked).toBe(true));
    const mark = calls.length;
    await user.click(await farmBox());
    const put = await request("PUT", PREFS, mark);
    expect(preferencesOf(put)).toEqual(
      withDefaults({ farm_mode: "tracked", composition: [9300005] }),
    );
    await waitFor(() => expect(mainText()).toMatch(new RegExp(phrase(SAVED))));
    expect((await farmBox()).checked).toBe(false);
  });

  it("reads and writes the preferences of the builder base when it is shown", async () => {
    installFetch(
      world({
        prefs: { home: { strategy: "defense" }, builder: { farm_mode: "on_demand" } },
      }),
    );
    await rememberBuilderBase();
    open("/reglages");
    render(<App />);
    const user = userEvent.setup();

    await waitFor(() => expect(farmBoxNow().checked).toBe(true));
    const mark = calls.length;
    await user.click(await farmBox());
    const put = await request("PUT", PREFS, mark);
    expect(baseOfQuery(put)).toBe("builder");
    expect(preferencesOf(put)).toEqual(withDefaults({ farm_mode: "tracked" }));
    await waitFor(() => expect(mainText()).toMatch(new RegExp(phrase(SAVED))));
    expectPrefsAbout("builder");
    expect(stored.home).toEqual({ strategy: "defense" });
  });
});

// ----------------------------------------------------------------------------------- Stratégie

describe("Stratégie: preferences of the village shown", () => {
  const FULL = {
    farm_mode: "on_demand",
    strategy: "defense",
    composition: [9300005, 9300006],
    critical_path: true,
    town_hall_skip_lanes: ["lab"],
    composition_first: true,
  };

  it("fills the page from the preferences, saves them with PUT, then posts the plan", async () => {
    installFetch(world({ prefs: { home: FULL } }));
    open("/strategie");
    render(<App />);
    const user = userEvent.setup();

    await waitFor(() => expect(radio("Défense").checked).toBe(true));
    expect(radio("Équilibrée").checked).toBe(false);
    expect(compositionIds()).toEqual(["9300005", "9300006"]);
    expect(checkbox("Viser la date d'HDV au plus tôt").checked).toBe(true);
    expect(checkbox("L'Hôtel de Ville n'attend pas le laboratoire").checked).toBe(true);
    expect(checkbox("Laboratoire : ma composition d'abord").checked).toBe(true);

    await user.click(checkbox("Viser la date d'HDV au plus tôt"));
    const mark = calls.length;
    await user.click(screen.getByRole("button", { name: COMPUTE }));
    const post = await request("POST", PLANS, mark);
    const put = await request("PUT", PREFS, mark);
    expect(calls.indexOf(put), "PUT preferences before POST plans").toBeLessThan(
      calls.indexOf(post),
    );
    expect(baseOfQuery(put)).toBe("home");
    expect(preferencesOf(put)).toEqual(withDefaults({ ...FULL, critical_path: false }));
    expect(parsed(post)).toEqual({
      strategy: "defense",
      composition: [9300005, 9300006],
      town_hall_skip_lanes: ["lab"],
      composition_first: true,
    });
    await waitFor(() => expect(mainText()).toContain("Plan calculé."));
    expectPrefsAbout("home");
  });

  it("keeps the stored farm mode when it saves the page's choices", async () => {
    installFetch(world({ prefs: { home: { farm_mode: "on_demand" } } }));
    open("/strategie");
    render(<App />);
    const user = userEvent.setup();

    await request("GET", PREFS);
    await waitFor(() => expect(radio("Équilibrée")).toBeTruthy());
    await pause();
    await user.click(radio("Équilibrée"));
    const mark = calls.length;
    await user.click(screen.getByRole("button", { name: COMPUTE }));
    const post = await request("POST", PLANS, mark);
    const put = await request("PUT", PREFS, mark);
    expect(calls.indexOf(put)).toBeLessThan(calls.indexOf(post));
    expect(preferencesOf(put)).toEqual(
      withDefaults({ farm_mode: "on_demand", strategy: "balanced" }),
    );
    expect(parsed(post)).toEqual({ strategy: "balanced" });
  });

  it("reads and writes the builder base's preferences when it is shown", async () => {
    installFetch(
      world({
        prefs: {
          home: { strategy: "defense" },
          builder: { strategy: "balanced", town_hall_skip_lanes: ["lab"] },
        },
      }),
    );
    await rememberBuilderBase();
    open("/strategie");
    render(<App />);
    const user = userEvent.setup();

    await waitFor(() => expect(radio("Équilibrée").checked).toBe(true));
    expect(radio("Défense").checked).toBe(false);
    expect(checkbox("L'Hôtel des ouvriers n'attend pas le labo des étoiles").checked).toBe(true);
    expect(checkbox("Viser la date de l'Hôtel des ouvriers au plus tôt").checked).toBe(false);

    const mark = calls.length;
    await user.click(screen.getByRole("button", { name: COMPUTE }));
    const post = await request("POST", PLANS, mark);
    const put = await request("PUT", PREFS, mark);
    expect(calls.indexOf(put)).toBeLessThan(calls.indexOf(post));
    expect(baseOfQuery(put)).toBe("builder");
    expect(preferencesOf(put)).toEqual(
      withDefaults({ strategy: "balanced", town_hall_skip_lanes: ["lab"] }),
    );
    expect(parsed(post)).toEqual({
      base: "builder",
      strategy: "balanced",
      town_hall_skip_lanes: ["lab"],
    });
    expectPrefsAbout("builder");
    expect(stored.home).toEqual({ strategy: "defense" });
  });

  it("leaves « Calculer mon plan » of /maintenant posting {} and writing nothing", async () => {
    installFetch(world({ prefs: { home: FULL } }));
    open("/maintenant");
    render(<App />);
    const user = userEvent.setup();

    const mark = calls.length;
    await user.click(await screen.findByRole("button", { name: COMPUTE }));
    const post = await request("POST", PLANS, mark);
    expect(parsed(post)).toEqual({});
    await pause();
    expect(sent("PUT", PREFS)).toHaveLength(0);
    expect(stored.home).toEqual(FULL);
  });
});

// ------------------------------------------------------------------------------- Saisie manuelle

/**
 * Stock, status and hourly income fields of a resource, found by their label text as the frozen
 * E12 test reads them ("Or", "Statut Or", "Revenu par heure en bas Or", ...).
 */
function resourceFields(label: string): (HTMLElement | null)[] {
  return [
    label,
    `Statut ${label}`,
    `Revenu par heure en bas ${label}`,
    `Revenu par heure attendu ${label}`,
    `Revenu par heure haut ${label}`,
  ].map((text) => within(main()).queryAllByLabelText(text)[0] ?? null);
}

const HOME_FARMED = ["Or", "Élixir", "Élixir noir"];
const BUILDER_FARMED = ["Or des ouvriers", "Élixir des ouvriers"];
const EVERY_RESOURCE = [
  "Or",
  "Élixir",
  "Élixir noir",
  "Gemmes",
  "Minerai brillant",
  "Minerai luisant",
  "Minerai étoilé",
  "Or des ouvriers",
  "Élixir des ouvriers",
];

describe("Saisie manuelle in on demand mode", () => {
  it("hides the home stocks and incomes, keeps builders, magic items and events", async () => {
    installFetch(world({ prefs: { home: { farm_mode: "on_demand" } } }));
    open("/importer#saisie");
    render(<App />);
    const user = userEvent.setup();

    await waitFor(() => expect(mainText()).toMatch(new RegExp(phrase(NOTHING_TO_TYPE))));
    await request("GET", MANUAL);
    await pause();
    for (const label of HOME_FARMED) {
      expect(resourceFields(label), label).toEqual([null, null, null, null, null]);
    }
    for (const label of BUILDER_FARMED) {
      expect(screen.getByRole("spinbutton", { name: label }), label).toBeTruthy();
    }
    expect(screen.getByRole("button", { name: "Ajouter un événement" })).toBeTruthy();

    await user.type(screen.getByRole("spinbutton", { name: "Nombre de constructeurs" }), "6");
    await user.type(screen.getByRole("spinbutton", { name: "Ouvriers de la base" }), "3");
    await user.type(screen.getByRole("textbox", { name: "Nom de l'objet" }), "Sablier rêveur");
    await user.type(screen.getByRole("spinbutton", { name: "Quantité" }), "2");
    const mark = calls.length;
    await user.click(screen.getByRole("button", { name: "Enregistrer la saisie" }));
    const put = await request("PUT", MANUAL, mark);
    const body = parsed(put);
    expect(body.builders_total).toBe(6);
    expect(body.builder_base_builders).toBe(3);
    expect(body.magic_items).toEqual({ "Sablier rêveur": 2 });
    expectPrefsAbout("home");
  });

  it("hides the builder base's stocks when it is shown and farmed on demand", async () => {
    installFetch(world({ prefs: { builder: { farm_mode: "on_demand" } } }));
    await rememberBuilderBase();
    open("/importer#saisie");
    render(<App />);

    await waitFor(() => expect(mainText()).toMatch(new RegExp(phrase(NOTHING_TO_TYPE))));
    await request("GET", MANUAL);
    await pause();
    for (const label of BUILDER_FARMED) {
      expect(resourceFields(label), label).toEqual([null, null, null, null, null]);
    }
    for (const label of HOME_FARMED) {
      expect(screen.getByRole("spinbutton", { name: label }), label).toBeTruthy();
    }
    expect(screen.getByRole("spinbutton", { name: "Ouvriers de la base" })).toBeTruthy();
    expect(screen.getByRole("spinbutton", { name: "Nombre de constructeurs" })).toBeTruthy();
    expectPrefsAbout("builder");
  });
});

// ------------------------------------------------------------------------- Que faire maintenant ?

describe("Que faire maintenant ?: farm targets", () => {
  it("shows what to farm before the session ends, the dated payments and each start's cost", async () => {
    installFetch(world({ prefs: { home: { farm_mode: "on_demand" } }, onDemandReco: true }));
    open("/maintenant");
    render(<App />);

    const head = new RegExp(`${phrase("À farmer avant ")}\\s*${hour(SESSION_END)}\\s*:`);
    await waitFor(() => expect(mainText()).toMatch(head));
    const text = mainText();
    const found = head.exec(text);
    const after = text.slice((found?.index ?? 0) + (found?.[0].length ?? 0));
    expectCosts(after.slice(0, 160), { gold: 2_700_000, elixir: 500_000 }, "totals");

    for (const [task, cost] of [
      [CANNON, CANNON_COST],
      [MIST, MIST_COST],
    ] as const) {
      const line = new RegExp(`${hour(task.at)}\\s*[–—-]\\s*${phrase(task.name)}\\s*:`);
      const lines = deepest(line);
      expect(lines, `payment line of ${task.name}`).toHaveLength(1);
      expectCosts(textOf(lines[0] as HTMLElement), cost, `payment of ${task.name}`);
    }

    expectCosts(textOf(card(CANNON.name)), CANNON_COST, "card of the cannon");
    expectCosts(textOf(card(MIST.name)), MIST_COST, "card of the mist tower");
    for (const [resource, value] of [
      ...Object.entries(CANNON_COST),
      ...Object.entries(MIST_COST),
    ]) {
      expect(textOf(card(WAIT.name)), "card of the wait").not.toMatch(amount(resource, value));
    }
  });

  it("shows no farm target and no cost for a tracked plan", async () => {
    installFetch(world({ onDemandReco: false }));
    open("/maintenant");
    render(<App />);

    await waitFor(() => expect(card(CANNON.name)).toBeTruthy());
    await pause();
    expect(mainText()).not.toMatch(/farmer avant/i);
    for (const name of [CANNON.name, MIST.name]) {
      expect(textOf(card(name))).not.toMatch(amount("gold", CANNON_COST.gold));
      expect(textOf(card(name))).not.toMatch(amount("gold", MIST_COST.gold));
      expect(textOf(card(name))).not.toMatch(amount("elixir", MIST_COST.elixir));
    }
  });
});

// ---------------------------------------------------------------- home village, no preference

describe("Village principal without preference: as today", () => {
  it("/maintenant reads and posts as before", async () => {
    installFetch(world());
    open("/maintenant");
    render(<App />);
    const user = userEvent.setup();

    const reco = await request("GET", NOW_ACTIONS);
    expect(reco.search).toBe("");
    const mark = calls.length;
    await user.click(await screen.findByRole("button", { name: COMPUTE }));
    const post = await request("POST", PLANS, mark);
    expect(parsed(post)).toEqual({});
    await pause();
    expect(mainText()).not.toMatch(/farmer avant/i);
    expect(sent("PUT", PREFS)).toHaveLength(0);
  });

  it("/strategie starts blank and posts only what is chosen", async () => {
    installFetch(world());
    open("/strategie");
    render(<App />);
    const user = userEvent.setup();

    await waitFor(() => expect(radio("Défense")).toBeTruthy());
    await pause();
    expect(radio("Défense").checked).toBe(false);
    expect(radio("Équilibrée").checked).toBe(false);
    expect(compositionIds()).toEqual([]);
    expect(checkbox("Viser la date d'HDV au plus tôt").checked).toBe(false);
    expect(checkbox("L'Hôtel de Ville n'attend pas le laboratoire").checked).toBe(false);

    const mark = calls.length;
    await user.click(screen.getByRole("button", { name: COMPUTE }));
    const post = await request("POST", PLANS, mark);
    expect(parsed(post)).toEqual({});
    for (const put of sent("PUT", PREFS)) {
      expect(baseOfQuery(put)).toBe("home");
      expect(preferencesOf(put)).toEqual(DEFAULTS);
    }
  });

  it("/importer shows every stock and income field and no on demand notice", async () => {
    installFetch(world());
    open("/importer#saisie");
    render(<App />);

    await request("GET", MANUAL);
    await waitFor(() => expect(screen.getByRole("spinbutton", { name: "Or" })).toBeTruthy());
    await pause();
    for (const label of EVERY_RESOURCE) {
      expect(
        resourceFields(label).map((field) => field !== null),
        label,
      ).toEqual([true, true, true, true, true]);
    }
    expect(mainText()).not.toMatch(/rien à saisir ici/i);
  });

  it("/reglages leaves the farm box unchecked", async () => {
    installFetch(world());
    open("/reglages");
    render(<App />);

    const box = await farmBox();
    await request("GET", PREFS);
    await pause();
    expect(box.checked).toBe(false);
    expect(sent("PUT", PREFS)).toHaveLength(0);
    expectPrefsAbout("home");
  });
});

// ------------------------------------------------------------------------------------- README

describe("README: je farme ce qu'il faut", () => {
  /** The body of the section, up to the next heading of the same level or above. */
  function section(): string {
    // Vitest runs from `frontend/`.
    const readme = readFileSync(resolve(process.cwd(), "..", "README.md"), "utf8").replace(
      /\r\n/g,
      "\n",
    );
    const heading = /^(#{2,3}) +.*farme ce qu['’]il faut.*$/im.exec(readme);
    expect(heading, "section « je farme ce qu'il faut »").not.toBeNull();
    const rest = readme.slice((heading?.index ?? 0) + (heading?.[0].length ?? 0));
    const next = new RegExp(`^#{1,${heading?.[1]?.length ?? 2}} `, "m").exec(rest);
    // Wrapped lines read as one text.
    return rest.slice(0, next?.index ?? rest.length).replace(/\s+/g, " ");
  }

  it.each([
    ["the setting of Réglages", /Réglages/],
    ["no stock to type", /\bstocks?\b/i],
    ["no income to type", /\brevenus?\b/i],
    ["the storage cap", /plafond/i],
    ["the storages", /réserves?/i],
    ["what to farm before the session ends", /À farmer avant/i],
    ["the stored preferences", /préférences?/i],
    ["the Stratégie page", /Stratégie/],
    ["the plan button of Que faire maintenant", /Calculer mon plan/],
    ["one setting per village", /Village principal|Base des ouvriers|chaque village/i],
  ])("explains %s", (_name, pattern) => {
    expect(section()).toMatch(pattern);
  });
});
