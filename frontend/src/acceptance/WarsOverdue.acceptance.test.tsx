/**
 * E40 acceptance tests: the "Guerres" section of Réglages, the overdue actions and the heroes kept
 * for a war on "Que faire maintenant ?", and the README section on war detection (frozen with the
 * exam commit).
 *
 * Contract of the UI these tests drive (everything is French, labels come from `fr.ts`; the UI
 * computes no plan). The current village is `localStorage["clashpilot.village"]`; the base shown is
 * chosen with the `<select>` "Village affiché" of the banner (E33), before the page is opened. Texts
 * are read on `textContent` with white space collapsed, so sibling elements need real text nodes
 * between them. An apostrophe may be typographic (’). A date and time is `formatInZone` (Intl
 * fr-FR, short date and short time) in the zone of the answers; an hour is that, or its time part
 * alone. Every zone here is the same (the schedule's, the plan's, the recommendations').
 *
 * Preferences (E35/E39 API): `GET` and `PUT /api/villages/{id}/preferences` (no `base`, or
 * `base=home`, for the home village). The war keys are `war_auto` (bool, default false) and
 * `war_windows` (manual windows `{start, end}` in UTC epochs, never `[]`: no window = key absent).
 * `GET` adds `detected_war_windows` (`{start, end, source: "api" | "estimated", label}`) while
 * `war_auto` is on; that key is an answer only: a `PUT` body never carries it (the server refuses
 * unknown keys). Every `PUT` of preferences, from any page, sends the stored document with only the
 * changed keys changed: the war keys survive a change of `farm_mode` (Réglages) or of the strategy
 * (Stratégie), and the Stratégie `POST .../plans` body stays the one of today (no war key).
 *
 * `/reglages`, home village only: a section headed "Guerres" (`h2`, inside a `section`) holds
 * - the checkbox "Détecter automatiquement mes guerres et ma ligue (API officielle)", checked when
 *   the stored `war_auto` is true; checking or unchecking it sends `PUT .../preferences` with
 *   `war_auto` true or false (a false may also be left out) and every other stored key unchanged;
 * - one `li` per detected window reading "du {start} au {end}" (dates and times), with the word
 *   "estimé" for the source `estimated` only;
 * - one `li` per manual window reading "du {start} au {end}" with a button "Retirer": it sends
 *   `PUT .../preferences` without that window (the key left out when none is left);
 * - two fields "Début de la guerre (heure locale)" and "Fin de la guerre (heure locale)" (text or
 *   datetime-local, `AAAA-MM-JJTHH:MM`) and the button "Ajouter une guerre": each typed time goes
 *   through `POST .../schedule/to-epoch {local_datetime}` (the typed text, `:00` seconds allowed),
 *   then `PUT .../preferences` appends `{start, end}` (those epochs) to the stored manual windows;
 * - when the latest home plan (`GET .../plans/latest`) carries the warning
 *   `war_detection_unavailable`: "Détection impossible : jeton de l'API officielle absent ou
 *   refusé. Voir le README.", and nothing of it otherwise.
 * No field of the page asks for the token (jeton). On the builder base there is no "Guerres"
 * section and every preferences request stays about the builder base (frozen E36 test).
 *
 * `/maintenant`: each action is an `article` headed by its name, in the API's order. An `overdue`
 * action (E37: `overdue_since` = its planned start) reads "À lancer maintenant – prévu à {hour}"
 * and comes before the future actions. On the home village, when a hero window of the plan is in
 * progress or still to come, the page says "Héros réservés à la guerre jusqu'au {date and time of
 * its end}"; the windows are those of the plan (`war_windows` of `plans/latest`, war_cwl) and of the
 * home preferences (`war_windows` and `detected_war_windows`). Only past windows, or the builder
 * base, show no such sentence. "Calculer mon plan" still posts `{}` and writes no preference.
 *
 * README: a `##` or `###` section whose heading says "guerre" explains how to create a key on the
 * Clash of Clans developer site for the IP address of the box (internet router), put it in
 * `CLASHPILOT_COC_TOKEN` before `npm start`, and create the key again when that IP address changes.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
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

const TAG = "WQ8PL2V";
const VILLAGE = `/api/villages/${TAG}`;
const PREFS = `${VILLAGE}/preferences`;
const PLANS = `${VILLAGE}/plans`;
const LATEST = `${VILLAGE}/plans/latest`;
const NOW_ACTIONS = `${VILLAGE}/recommendations/now`;
const SCHEDULE = `${VILLAGE}/schedule`;
const TO_EPOCH = `${SCHEDULE}/to-epoch`;

const MINUTE = 60;
const HOUR = 3_600;
const DAY = 86_400;
/** A whole minute, so every time reads the same at the minute. */
const NOW = Math.floor(Date.now() / 1000 / MINUTE) * MINUTE;
/** The zone of the answers: neither UTC nor the zone of the machine running the tests. */
const ZONE = "America/Sao_Paulo";

type Base = "home" | "builder";
type Prefs = Record<string, unknown>;
type Window = { start: number; end: number };
type Detected = Window & { source: "api" | "estimated"; label: string };

const PACK = { pack_id: "pack-brume", game_version: "7.2-test", fictional: false };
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

/** Two manual windows already stored, one day apart, in a week. */
const MANUAL_A: Window = { start: NOW + 7 * DAY, end: NOW + 8 * DAY };
const MANUAL_B: Window = { start: NOW + 10 * DAY, end: NOW + 11 * DAY };
/** A classic war read from the API, then a league round estimated after it. */
const DETECTED_API: Detected = {
  start: NOW - 2 * HOUR,
  end: NOW + DAY + 5 * HOUR,
  source: "api",
  label: "Guerre de clans",
};
const DETECTED_ESTIMATED: Detected = {
  start: NOW + 2 * DAY,
  end: NOW + 3 * DAY + 7 * HOUR,
  source: "estimated",
  label: "Ligue, manche 4",
};

/** What the stub of `to-epoch` answers for each typed local time. */
const TYPED_START = "2027-01-14T20:30";
const TYPED_END = "2027-01-16T21:45";
const EPOCHS: Record<string, number> = {
  [TYPED_START]: NOW + 40 * DAY,
  [TYPED_END]: NOW + 42 * DAY + 75 * MINUTE,
};

type World = {
  prefs?: Partial<Record<Base, Prefs>>;
  /** Detected windows the home GET adds while `war_auto` is on. */
  detected?: Detected[];
  planWarnings?: string[];
  planWarWindows?: Window[];
  actions?: unknown[];
};

function planOut(base: Base, world: World) {
  return {
    plan_id: base === "home" ? 21 : 22,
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
    warnings: base === "home" ? (world.planWarnings ?? []) : [],
    stale: false,
    strategy: null,
    composition: [],
    goal: null,
    war_windows: base === "home" ? (world.planWarWindows ?? []) : [],
    critical_path: false,
    town_hall_skip_lanes: [],
    composition_first: false,
    farm_mode: "tracked",
  };
}

const MORTAR = { task_id: "9400011:0:4", name: "Mortier des marais", start: NOW - 25 * MINUTE };
const TOWER = { task_id: "9400017:1:2", name: "Tour des lucioles", start: NOW + 3 * HOUR };

function action(task: { task_id: string; name: string; start: number }, kind: "start" | "overdue") {
  return {
    task_id: task.task_id,
    name: task.name,
    action: kind,
    at: task.start,
    end: task.start + 6 * HOUR,
    lane: "builder",
    lane_slot: kind === "overdue" ? 0 : 1,
    cost: null,
    why: { reasons: [{ code: "best_ratio", message: "Meilleur rapport.", value: null }] },
    advantages: [],
    drawbacks: [],
    reliability: { level: "high", factors: [] },
    counterfactual: null,
    float_s: null,
    critical: null,
    date_gain_s: null,
    overdue_since: kind === "overdue" ? task.start : null,
  };
}

const WAIT = {
  task_id: null,
  name: "Attendre la prochaine fenêtre",
  action: "wait",
  at: NOW + 5 * HOUR,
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
  overdue_since: null,
};

function recommendations(base: Base, world: World) {
  return {
    plan_id: base === "home" ? 21 : 22,
    now: NOW,
    timezone: ZONE,
    fictional: false,
    pack: PACK,
    proof: HEURISTIC,
    actions: world.actions ?? [action(TOWER, "start"), WAIT],
    critical_alerts: [],
    farm_targets: null,
  };
}

function parsed(call: Call): Record<string, unknown> {
  return (call.body === "" ? {} : JSON.parse(call.body)) as Record<string, unknown>;
}

/** The base a request is about: the home village unless `?base=builder`. */
function baseOfQuery(call: Call): string {
  return new URLSearchParams(call.search).get("base") ?? "home";
}

/** The stored preferences, as the stub keeps them: each PUT replaces the document of its base. */
let stored: Record<Base, Prefs> = { home: {}, builder: {} };

function world(options: World = {}): Handler {
  const { prefs = {}, detected = [] } = options;
  stored = { home: { ...(prefs.home ?? {}) }, builder: { ...(prefs.builder ?? {}) } };
  const answer = (base: Base): Prefs =>
    base === "home" && stored.home.war_auto === true
      ? { ...stored.home, detected_war_windows: detected }
      : stored[base];
  return (call) => {
    if (call.path === PREFS) {
      const base = baseOfQuery(call);
      if (base !== "home" && base !== "builder") {
        return { status: 422, body: { detail: { code: "invalid_request", message: "Base." } } };
      }
      if (call.method === "PUT") {
        const body = parsed(call);
        if ("detected_war_windows" in body || (body.war_windows as unknown[])?.length === 0) {
          return { status: 422, body: { detail: { code: "invalid_request", message: "Clé." } } };
        }
        stored[base] = body;
      }
      return { body: answer(base) };
    }
    if (call.method === "POST" && call.path === TO_EPOCH) {
      const typed = String(parsed(call).local_datetime ?? "");
      const epoch =
        EPOCHS[typed.endsWith(":00") && typed.length === 19 ? typed.slice(0, 16) : typed];
      return epoch === undefined
        ? { status: 422, body: { detail: { code: "invalid_request", message: "Heure." } } }
        : { body: { epoch } };
    }
    if (call.method === "PUT" && call.path === SCHEDULE) {
      return { body: parsed(call) };
    }
    if (call.method === "POST" && call.path === PLANS) {
      const base = parsed(call).base === "builder" ? "builder" : "home";
      return { status: 201, body: planOut(base, options) };
    }
    if (call.method !== "GET") {
      return undefined;
    }
    const base: Base = baseOfQuery(call) === "builder" ? "builder" : "home";
    switch (call.path) {
      case NOW_ACTIONS:
        return { body: recommendations(base, options) };
      case LATEST:
        return { body: planOut(base, options) };
      case SCHEDULE:
        return { body: PROFILE };
      case "/api/meta/strategies":
        return { body: STRATEGIES };
      default:
        return undefined;
    }
  };
}

// ----------------------------------------------------------------------------------- helpers

const WAR_BOX = "Détecter automatiquement mes guerres et ma ligue (API officielle)";
const FARM_BOX = "Je farme ce qu'il faut (pas de stock ni de revenu à saisir)";
const UNAVAILABLE =
  "Détection impossible : jeton de l'API officielle absent ou refusé. Voir le README.";
const START_FIELD = "Début de la guerre (heure locale)";
const END_FIELD = "Fin de la guerre (heure locale)";
const ADD = "Ajouter une guerre";
const COMPUTE = "Calculer mon plan";
const RESERVED = "Héros réservés à la guerre jusqu'au";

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

/** A French phrase as a pattern: either apostrophe, any dash, any white space (or none). */
function phrase(text: string): string {
  return literal(text).replace(/'/g, "['’]").replace(/–/g, "[–—-]").replace(/ /g, "\\s*");
}

function exactly(text: string): RegExp {
  return new RegExp(`^\\s*${phrase(text)}\\s*$`);
}

/** Lets the requests still in flight answer and the page render them. */
function pause(): Promise<void> {
  return new Promise((done) => setTimeout(done, 80));
}

function stamp(epoch: number, options: Intl.DateTimeFormatOptions): string {
  return new Intl.DateTimeFormat("fr-FR", { ...options, timeZone: ZONE })
    .format(new Date(epoch * 1000))
    .replace(/\s+/g, " ");
}

/** A date and time of the answers: `formatInZone`. */
function dateTime(epoch: number): string {
  return phrase(stamp(epoch, { dateStyle: "short", timeStyle: "short" }));
}

/** An hour of the answers: `formatInZone` (date and time) or its time part alone. */
function hour(epoch: number): string {
  return `(?:${dateTime(epoch)}|${phrase(stamp(epoch, { timeStyle: "short" }))})`;
}

/** "du {start} au {end}" of a window. */
function span(window: Window): RegExp {
  return new RegExp(`du\\s*${dateTime(window.start)}\\s*au\\s*${dateTime(window.end)}`);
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

const DEFAULTS: Prefs = {
  farm_mode: "tracked",
  strategy: null,
  composition: [],
  critical_path: false,
  town_hall_skip_lanes: [],
  composition_first: false,
  war_auto: false,
};
const KEYS = [...Object.keys(DEFAULTS), "war_windows"];

/**
 * A preferences document as the server reads it, defaults filled in. Only stored keys may be sent
 * (never `detected_war_windows`), and `war_windows` is never an empty list.
 */
function preferencesOf(call: Call): Prefs {
  const body = parsed(call);
  for (const key of Object.keys(body)) {
    expect(KEYS, `key ${key} of the PUT body`).toContain(key);
  }
  if ("war_windows" in body) {
    expect(body.war_windows, "war_windows of the PUT body").not.toEqual([]);
  }
  return { ...DEFAULTS, ...body };
}

function withDefaults(prefs: Prefs): Prefs {
  return { ...DEFAULTS, ...prefs };
}

/** The section headed `title` (`h2`) of `main`. */
function sectionNow(title: string): HTMLElement {
  const heading = within(main()).getByRole("heading", { name: title, level: 2 });
  const section = heading.closest("section");
  expect(section, `section « ${title} »`).not.toBeNull();
  return section as HTMLElement;
}

function warsNow(): HTMLElement {
  return sectionNow("Guerres");
}

function wars(): Promise<HTMLElement> {
  return waitFor(warsNow);
}

function warBoxNow(): HTMLInputElement {
  return within(warsNow()).getByRole("checkbox", { name: exactly(WAR_BOX) }) as HTMLInputElement;
}

function farmBoxNow(): HTMLInputElement {
  return within(sectionNow("Ressources")).getByRole("checkbox", {
    name: exactly(FARM_BOX),
  }) as HTMLInputElement;
}

/** The `li` items of the Guerres section reading "du {start} au {end}" of `window`. */
function itemsOf(window: Window): HTMLElement[] {
  return [...warsNow().querySelectorAll<HTMLElement>("li")].filter((li) =>
    span(window).test(textOf(li)),
  );
}

function itemOf(window: Window): HTMLElement {
  const items = itemsOf(window);
  expect(items, `item « du … au … » of ${window.start}-${window.end}`).toHaveLength(1);
  return items[0] as HTMLElement;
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

function precedes(first: HTMLElement, second: HTMLElement): boolean {
  return (first.compareDocumentPosition(second) & Node.DOCUMENT_POSITION_FOLLOWING) !== 0;
}

function reservedUntil(end: number): RegExp {
  return new RegExp(`${phrase(RESERVED)}\\s*${dateTime(end)}`);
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

// --------------------------------------------------------------------------- Réglages: Guerres

describe("Réglages: section Guerres", () => {
  it("shows the detection box, unchecked without preference, and asks for no token", async () => {
    installFetch(world());
    open("/reglages");
    render(<App />);

    await wars();
    await request("GET", PREFS);
    await pause();
    expect(warBoxNow().checked).toBe(false);
    expect(within(warsNow()).getByLabelText(START_FIELD)).toBeTruthy();
    expect(within(warsNow()).getByLabelText(END_FIELD)).toBeTruthy();
    expect(within(warsNow()).getByRole("button", { name: ADD })).toBeTruthy();
    for (const input of main().querySelectorAll("input")) {
      expect(input.type, "no password field").not.toBe("password");
    }
    expect(within(main()).queryAllByLabelText(/jeton|token/i)).toHaveLength(0);
    expect(textOf(warsNow())).not.toMatch(new RegExp(phrase(UNAVAILABLE)));
    expect(sent("PUT", PREFS)).toHaveLength(0);
  });

  it("checks the box and saves war_auto, keeping every other preference", async () => {
    const others = { strategy: "defense", farm_mode: "on_demand", war_windows: [MANUAL_A] };
    installFetch(world({ prefs: { home: others } }));
    open("/reglages");
    render(<App />);
    const user = userEvent.setup();

    await wars();
    await request("GET", PREFS);
    await pause();
    const mark = calls.length;
    await user.click(warBoxNow());
    const put = await request("PUT", PREFS, mark);
    expect(baseOfQuery(put)).toBe("home");
    expect(preferencesOf(put)).toEqual(withDefaults({ ...others, war_auto: true }));
    await waitFor(() => expect(warBoxNow().checked).toBe(true));
  });

  it("lists the detected windows « du … au … », the estimated one marked estimé", async () => {
    installFetch(
      world({ prefs: { home: { war_auto: true } }, detected: [DETECTED_API, DETECTED_ESTIMATED] }),
    );
    open("/reglages");
    render(<App />);

    await waitFor(() => expect(warBoxNow().checked).toBe(true));
    await waitFor(() => expect(itemsOf(DETECTED_ESTIMATED)).toHaveLength(1));
    expect(textOf(itemOf(DETECTED_ESTIMATED))).toMatch(/estimé/i);
    expect(textOf(itemOf(DETECTED_API))).not.toMatch(/estimé/i);
  });

  it("unchecks the box without sending the detected windows back", async () => {
    installFetch(
      world({
        prefs: { home: { war_auto: true, composition: [9400005], war_windows: [MANUAL_B] } },
        detected: [DETECTED_API],
      }),
    );
    open("/reglages");
    render(<App />);
    const user = userEvent.setup();

    await waitFor(() => expect(warBoxNow().checked).toBe(true));
    await pause();
    const mark = calls.length;
    await user.click(warBoxNow());
    const put = await request("PUT", PREFS, mark);
    expect(preferencesOf(put)).toEqual(
      withDefaults({ war_auto: false, composition: [9400005], war_windows: [MANUAL_B] }),
    );
    await waitFor(() => expect(warBoxNow().checked).toBe(false));
  });

  it("says that detection is impossible when the latest plan carries the warning", async () => {
    installFetch(
      world({ prefs: { home: { war_auto: true } }, planWarnings: ["war_detection_unavailable"] }),
    );
    open("/reglages");
    render(<App />);

    await wars();
    await waitFor(() => expect(textOf(warsNow())).toMatch(new RegExp(phrase(UNAVAILABLE))));
  });

  it("says nothing of it when the latest plan has no such warning", async () => {
    installFetch(world({ prefs: { home: { war_auto: true } }, planWarnings: ["no_farm_rate"] }));
    open("/reglages");
    render(<App />);

    await wars();
    await request("GET", LATEST);
    await pause();
    expect(textOf(warsNow())).not.toMatch(/Détection impossible/);
  });

  it("adds a manual window, converting the local times with schedule/to-epoch", async () => {
    installFetch(world({ prefs: { home: { strategy: "defense", war_windows: [MANUAL_A] } } }));
    open("/reglages");
    render(<App />);
    const user = userEvent.setup();

    await wars();
    await waitFor(() => expect(itemsOf(MANUAL_A)).toHaveLength(1));
    const mark = calls.length;
    fireEvent.change(within(warsNow()).getByLabelText(START_FIELD), {
      target: { value: TYPED_START },
    });
    fireEvent.change(within(warsNow()).getByLabelText(END_FIELD), {
      target: { value: TYPED_END },
    });
    await user.click(within(warsNow()).getByRole("button", { name: ADD }));

    const put = await request("PUT", PREFS, mark);
    const conversions = sent("POST", TO_EPOCH, mark).map((c) => String(parsed(c).local_datetime));
    expect(conversions).toHaveLength(2);
    expect(conversions.some((typed) => new RegExp(`^${TYPED_START}(:00)?$`).test(typed))).toBe(
      true,
    );
    expect(conversions.some((typed) => new RegExp(`^${TYPED_END}(:00)?$`).test(typed))).toBe(true);
    const added = { start: EPOCHS[TYPED_START] as number, end: EPOCHS[TYPED_END] as number };
    expect(preferencesOf(put)).toEqual(
      withDefaults({ strategy: "defense", war_windows: [MANUAL_A, added] }),
    );
    await waitFor(() => expect(itemsOf(added)).toHaveLength(1));
  });

  it("removes a manual window, leaving the key out once none is left", async () => {
    installFetch(
      world({ prefs: { home: { strategy: "defense", war_windows: [MANUAL_A, MANUAL_B] } } }),
    );
    open("/reglages");
    render(<App />);
    const user = userEvent.setup();

    await wars();
    await waitFor(() => expect(itemsOf(MANUAL_A)).toHaveLength(1));
    let mark = calls.length;
    await user.click(within(itemOf(MANUAL_A)).getByRole("button", { name: /^Retirer/ }));
    let put = await request("PUT", PREFS, mark);
    expect(preferencesOf(put)).toEqual(
      withDefaults({ strategy: "defense", war_windows: [MANUAL_B] }),
    );
    await waitFor(() => expect(itemsOf(MANUAL_A)).toHaveLength(0));

    mark = calls.length;
    await user.click(within(itemOf(MANUAL_B)).getByRole("button", { name: /^Retirer/ }));
    put = await request("PUT", PREFS, mark);
    expect(parsed(put)).not.toHaveProperty("war_windows");
    expect(preferencesOf(put)).toEqual(withDefaults({ strategy: "defense" }));
    await waitFor(() => expect(itemsOf(MANUAL_B)).toHaveLength(0));
  });

  it("has no Guerres section on the builder base", async () => {
    installFetch(
      world({ prefs: { home: { war_auto: true }, builder: {} }, detected: [DETECTED_API] }),
    );
    await rememberBuilderBase();
    open("/reglages");
    render(<App />);

    await waitFor(() => expect(farmBoxNow()).toBeTruthy());
    await pause();
    expect(within(main()).queryByRole("heading", { name: "Guerres", level: 2 })).toBeNull();
    expect(within(main()).queryByRole("checkbox", { name: exactly(WAR_BOX) })).toBeNull();
    for (const call of calls.filter((c) => c.path === PREFS)) {
      expect(baseOfQuery(call), `${call.method} ${call.path}${call.search}`).toBe("builder");
    }
  });
});

// ------------------------------------------------------------ bodies unchanged elsewhere

describe("Bodies unchanged when nothing else is modified", () => {
  it("keeps the war keys, never the detected windows, when Ressources saves", async () => {
    const home = { war_auto: true, war_windows: [MANUAL_A], strategy: "defense" };
    installFetch(world({ prefs: { home }, detected: [DETECTED_API, DETECTED_ESTIMATED] }));
    open("/reglages");
    render(<App />);
    const user = userEvent.setup();

    await waitFor(() => expect(farmBoxNow()).toBeTruthy());
    await request("GET", PREFS);
    await pause();
    const mark = calls.length;
    await user.click(farmBoxNow());
    const put = await request("PUT", PREFS, mark);
    expect(put.body).not.toContain("detected_war_windows");
    expect(preferencesOf(put)).toEqual(withDefaults({ ...home, farm_mode: "on_demand" }));
    await waitFor(() => expect(farmBoxNow().checked).toBe(true));
  });

  it("keeps a war_auto just checked when Ressources saves next", async () => {
    installFetch(world({ prefs: { home: { strategy: "balanced" } } }));
    open("/reglages");
    render(<App />);
    const user = userEvent.setup();

    await wars();
    await request("GET", PREFS);
    await pause();
    let mark = calls.length;
    await user.click(warBoxNow());
    await request("PUT", PREFS, mark);
    await waitFor(() => expect(warBoxNow().checked).toBe(true));
    await pause();

    mark = calls.length;
    await user.click(farmBoxNow());
    const put = await request("PUT", PREFS, mark);
    expect(preferencesOf(put)).toEqual(
      withDefaults({ strategy: "balanced", war_auto: true, farm_mode: "on_demand" }),
    );
  });

  it("keeps the war keys when Stratégie saves its choices, and posts the same plan body", async () => {
    const home = { war_auto: true, war_windows: [MANUAL_A, MANUAL_B], strategy: "defense" };
    installFetch(world({ prefs: { home }, detected: [DETECTED_API] }));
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
    expect(calls.indexOf(put)).toBeLessThan(calls.indexOf(post));
    expect(put.body).not.toContain("detected_war_windows");
    expect(preferencesOf(put)).toEqual(withDefaults(home));
    expect(parsed(post)).toEqual({ strategy: "defense" });
  });

  it("leaves « Calculer mon plan » of /maintenant posting {} and writing nothing", async () => {
    const home = { war_auto: true, war_windows: [MANUAL_A] };
    installFetch(
      world({
        prefs: { home },
        detected: [DETECTED_API],
        actions: [action(MORTAR, "overdue"), action(TOWER, "start"), WAIT],
      }),
    );
    open("/maintenant");
    render(<App />);
    const user = userEvent.setup();

    await waitFor(() => expect(card(MORTAR.name)).toBeTruthy());
    const mark = calls.length;
    await user.click(screen.getByRole("button", { name: COMPUTE }));
    const post = await request("POST", PLANS, mark);
    expect(parsed(post)).toEqual({});
    await pause();
    expect(sent("PUT", PREFS)).toHaveLength(0);
    expect(stored.home).toEqual(home);
  });
});

// ------------------------------------------------------------------- Que faire maintenant ?

describe("Que faire maintenant ?: overdue actions", () => {
  it("shows an overdue action « À lancer maintenant – prévu à … » before the future ones", async () => {
    installFetch(world({ actions: [action(MORTAR, "overdue"), action(TOWER, "start"), WAIT] }));
    open("/maintenant");
    render(<App />);

    const overdue = await waitFor(() => card(MORTAR.name));
    const future = card(TOWER.name);
    expect(textOf(overdue)).toMatch(
      new RegExp(`${phrase("À lancer maintenant – prévu à")}\\s*${hour(MORTAR.start)}`),
    );
    expect(textOf(future)).not.toMatch(/À lancer maintenant/);
    expect(precedes(overdue, future), "overdue card before the future start").toBe(true);
    expect(precedes(overdue, card(WAIT.name)), "overdue card before the wait").toBe(true);
  });

  it("says nothing of it without an overdue action", async () => {
    installFetch(world({ actions: [action(TOWER, "start"), WAIT] }));
    open("/maintenant");
    render(<App />);

    await waitFor(() => expect(card(TOWER.name)).toBeTruthy());
    expect(mainText()).not.toMatch(/À lancer maintenant/);
  });
});

describe("Que faire maintenant ?: heroes kept for a war", () => {
  it("says until when for a detected war in progress", async () => {
    installFetch(
      world({ prefs: { home: { war_auto: true } }, detected: [DETECTED_API, DETECTED_ESTIMATED] }),
    );
    open("/maintenant");
    render(<App />);

    await waitFor(() => expect(mainText()).toMatch(reservedUntil(DETECTED_API.end)));
  });

  it("says until when for a manual window still to come", async () => {
    installFetch(world({ prefs: { home: { war_windows: [MANUAL_A] } } }));
    open("/maintenant");
    render(<App />);

    await waitFor(() => expect(mainText()).toMatch(reservedUntil(MANUAL_A.end)));
  });

  it("says until when for a war window of the plan itself (war_cwl)", async () => {
    const window = { start: NOW - DAY, end: NOW + 2 * DAY + 3 * HOUR };
    installFetch(world({ planWarWindows: [window] }));
    open("/maintenant");
    render(<App />);

    await waitFor(() => expect(mainText()).toMatch(reservedUntil(window.end)));
  });

  it("says nothing when every window is over", async () => {
    const past = { start: NOW - 3 * DAY, end: NOW - DAY };
    installFetch(
      world({
        prefs: { home: { war_auto: true, war_windows: [past] } },
        detected: [{ ...past, source: "api", label: "Guerre de clans" }],
        planWarWindows: [past],
      }),
    );
    open("/maintenant");
    render(<App />);

    await waitFor(() => expect(card(TOWER.name)).toBeTruthy());
    await request("GET", LATEST);
    await pause();
    await pause();
    expect(mainText()).not.toMatch(new RegExp(phrase("Héros réservés")));
  });

  it("says nothing on the builder base", async () => {
    installFetch(
      world({
        prefs: { home: { war_auto: true, war_windows: [MANUAL_A] } },
        detected: [DETECTED_API],
      }),
    );
    await rememberBuilderBase();
    open("/maintenant");
    render(<App />);

    await waitFor(() => expect(card(TOWER.name)).toBeTruthy());
    await pause();
    await pause();
    expect(mainText()).not.toMatch(new RegExp(phrase("Héros réservés")));
  });
});

// ------------------------------------------------------------------------------------- README

describe("README: détection des guerres", () => {
  /** The body of the section, up to the next heading of the same level or above. */
  function section(): string {
    // Vitest runs from `frontend/`.
    const readme = readFileSync(resolve(process.cwd(), "..", "README.md"), "utf8").replace(
      /\r\n/g,
      "\n",
    );
    const heading = /^(#{2,3}) +.*guerre.*$/im.exec(readme);
    expect(heading, "section « guerres »").not.toBeNull();
    const rest = readme.slice((heading?.index ?? 0) + (heading?.[0].length ?? 0));
    const next = new RegExp(`^#{1,${heading?.[1]?.length ?? 2}} `, "m").exec(rest);
    // Wrapped lines read as one text.
    return rest.slice(0, next?.index ?? rest.length).replace(/\s+/g, " ");
  }

  it.each([
    ["the developer site", /developer\.clashofclans\.com/i],
    ["the key to create", /\bclé/i],
    ["the IP address", /adresse IP/i],
    ["the internet box", /\bbox\b/i],
    ["the environment variable", /CLASHPILOT_COC_TOKEN/],
    ["the start command", /npm start/],
    ["the Réglages section", /Guerres/],
    ["a new key when the IP address changes", /(refai|recré|nouvelle clé|autre clé)/i],
    ["the change of address", /chang/i],
  ])("explains %s", (_name, pattern) => {
    expect(section()).toMatch(pattern);
  });
});
