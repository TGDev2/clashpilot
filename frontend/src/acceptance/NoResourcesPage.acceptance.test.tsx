/**
 * T05 acceptance tests: the resource forecast page is gone (frozen with the exam commit).
 *
 * Guarantees:
 * - The menu has no "Ressources" entry any more, the address `/ressources` no longer shows a
 *   forecast page, and no page calls `/forecast` nor `/farm-rate`.
 * - The pages Scénarios and Objets magiques stay reserved to the home village and work as before.
 *
 * Readings fixed here:
 * - The menu is the main navigation (`nav` named "Navigation principale"); "no entry" = no link named
 *   "Ressources" and no link to `/ressources`, on either base.
 * - "no forecast page" at `/ressources`: no heading "Ressources", no stock chart (`[data-series]`),
 *   none of the forecast sections ("Saturations", "Ressource bloquante", "Murs recommandés"), and no
 *   request to `/forecast` or `/farm-rate`. What the address shows instead is left free.
 * - "no page calls": every address of the menu, `/ressources` included, is rendered on both bases
 *   and none sends a request whose path ends with `/forecast` or `/farm-rate`; and no source file of
 *   `frontend/src` outside the tests spells either path (the generated `api/schema.d.ts` included,
 *   so the typed client no longer offers them).
 * - "as before" (contracts of E20 and E33): on the home village `/scenarios` lists the scenarios of
 *   `GET .../scenarios` with their name, and `/objets` sends `POST .../items/compare {item}` with the
 *   typed key and shows the answer ("Non pris en charge" and the reason for an unsupported item);
 *   on the builder base both pages say "Disponible pour le village principal seulement" and send no
 *   request at all.
 */
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import { fileURLToPath } from "node:url";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "../App";

// ---------------------------------------------------------------------------------- fetch stub

type Call = { method: string; path: string; body: string };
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
  if (status === 204) {
    return new Response(null, { status });
  }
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

// ---------------------------------------------------------------------------------- the world

const TAG = "FICTIFNR";
const VILLAGE = `/api/villages/${TAG}`;
const NOW = Date.UTC(2026, 10, 27, 8, 0, 0) / 1000;
const DAY = 86400;
const MAIN_ONLY = "Disponible pour le village principal seulement";
const UNSUPPORTED_REASON = "Cet objet n'a pas de règle dans le pack.";

const PROFILE = {
  tz: "UTC",
  weekly: [],
  exceptions: [],
  policy: { mode: "progress", tolerance_minutes: 0, max_logins_per_day: null },
};

const SCENARIO = {
  scenario_id: 31,
  plan_id: 7,
  name: "Objet sans règle du port",
  overlays: [{ type: "use_item", item: "mystery", task_id: null, at: NOW }],
  status: "unsupported",
  reasons: [{ code: "unsupported_item", message: UNSUPPORTED_REASON }],
  now: NOW,
  horizon_end: NOW + 90 * DAY,
  timezone: "UTC",
  engine: "auto",
  profile: "fast",
  assignments: [],
  proof: null,
  warnings: [],
};

const ITEM_ANSWER = {
  status: "unsupported",
  reasons: [{ code: "unsupported_item", message: UNSUPPORTED_REASON }],
  options: [],
  proof: null,
  reference_plan_id: null,
  scope: "",
};

/** Answers the reads these pages need; anything else is a 404 with an API error body. */
function world(): Handler {
  return (call) => {
    if (call.method === "GET" && call.path === `${VILLAGE}/schedule`) {
      return { body: PROFILE };
    }
    if (call.method === "GET" && call.path === "/api/meta/strategies") {
      return { body: { strategies: [] } };
    }
    if (call.method === "GET" && call.path === `${VILLAGE}/scenarios`) {
      return { body: [SCENARIO] };
    }
    if (call.method === "POST" && call.path === `${VILLAGE}/items/compare`) {
      return { body: ITEM_ANSWER };
    }
    return undefined;
  };
}

// ----------------------------------------------------------------------------------- helpers

type Base = "home" | "builder";
const BASES: Base[] = ["home", "builder"];

const MENU: Array<[string, string]> = [
  ["/", "Tableau de bord"],
  ["/importer", "Importer"],
  ["/maintenant", "Que faire maintenant ?"],
  ["/calendrier", "Calendrier"],
  ["/constructeurs", "Constructeurs"],
  ["/strategie", "Stratégie"],
  ["/hdv", "Lancer l'HDV"],
  ["/scenarios", "Scénarios"],
  ["/objets", "Objets magiques"],
  ["/historique", "Historique"],
  ["/reglages", "Réglages"],
];

const FORECAST_SECTIONS = ["Saturations", "Ressource bloquante", "Murs recommandés"];
const REMOVED_PATH = /\/(forecast|farm-rate)$/;

function open(route: string, base: Base = "home"): void {
  localStorage.setItem("clashpilot.village", TAG);
  localStorage.setItem("clashpilot.base", base);
  window.history.pushState({}, "", route);
}

function mainText(): string {
  return (screen.getByRole("main").textContent ?? "").replace(/\s+/g, " ").trim();
}

/** Lets the requests still in flight answer and the page render them. */
function pause(): Promise<void> {
  return new Promise((done) => setTimeout(done, 80));
}

function menu(): HTMLElement {
  return screen.getByRole("navigation", { name: "Navigation principale" });
}

function removedCalls(): string[] {
  return calls.filter((c) => REMOVED_PATH.test(c.path)).map((c) => `${c.method} ${c.path}`);
}

const SRC = fileURLToPath(new URL("../", import.meta.url));

function sourceFiles(folder: string): string[] {
  return readdirSync(folder).flatMap((name) => {
    const path = join(folder, name);
    if (statSync(path).isDirectory()) {
      return name === "acceptance" ? [] : sourceFiles(path);
    }
    return /\.(ts|tsx)$/.test(name) && !/\.test\.(ts|tsx)$/.test(name) ? [path] : [];
  });
}

beforeEach(() => {
  localStorage.clear();
  installFetch(world());
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

// -------------------------------------------------------------------------------- the menu

describe.each(BASES)("the menu, base %s", (base) => {
  it("has no Ressources entry", async () => {
    open("/historique", base);
    render(<App />);
    await pause();

    const nav = menu();
    expect(within(nav).getAllByRole("link").length).toBeGreaterThan(0);
    expect(within(nav).getByRole("link", { name: "Scénarios" }).getAttribute("href")).toBe(
      "/scenarios",
    );
    expect(within(nav).getByRole("link", { name: "Objets magiques" }).getAttribute("href")).toBe(
      "/objets",
    );
    expect(
      within(nav).queryByRole("link", { name: /^\s*Ressources\s*$/ }),
      "menu entry Ressources",
    ).toBeNull();
    expect(nav.querySelector('a[href="/ressources"]'), "menu link to /ressources").toBeNull();
  });
});

// ------------------------------------------------------------------------------ /ressources

describe.each(BASES)("/ressources, base %s", (base) => {
  it("shows no forecast page and asks for no forecast", async () => {
    open("/ressources", base);
    render(<App />);
    await pause();

    const main = screen.getByRole("main");
    expect(
      within(main).queryAllByRole("heading", { name: /^\s*Ressources\s*$/ }),
      "heading of the forecast page",
    ).toEqual([]);
    expect(main.querySelectorAll("[data-series]"), "stock chart").toHaveLength(0);
    for (const title of FORECAST_SECTIONS) {
      expect(mainText(), "forecast section").not.toContain(title);
    }
    expect(removedCalls(), "forecast requests").toEqual([]);
  });
});

// ------------------------------------------------------------------------- no page calls them

describe("no page", () => {
  it.each(BASES)("asks /forecast nor /farm-rate, base %s", async (base) => {
    const asked: string[] = [];
    let requests = 0;
    for (const [route] of [...MENU, ["/ressources", "Ressources"]]) {
      installFetch(world());
      open(route as string, base);
      const view = render(<App />);
      await pause();
      requests += calls.length;
      asked.push(...removedCalls().map((call) => `${route}: ${call}`));
      view.unmount();
    }

    expect(requests).toBeGreaterThan(0); // the pages do read the API
    expect(asked, "forecast requests by route").toEqual([]);
  });
});

describe("the sources", () => {
  it("spell neither the forecast path nor the farm rate path", () => {
    const files = sourceFiles(SRC);
    expect(files.some((path) => path.endsWith("App.tsx"))).toBe(true);
    const spelled = files
      .filter((path) => /\/(forecast|farm-rate)\b/.test(readFileSync(path, "utf8")))
      .map((path) => relative(SRC, path).replaceAll("\\", "/"));

    expect(spelled, "sources spelling a forecast path").toEqual([]);
  });
});

// -------------------------------------------------------------- pages of the home village only

describe("Scénarios and Objets magiques on the home village", () => {
  it("lists the scenarios of the village", async () => {
    open("/scenarios");
    render(<App />);

    expect(await screen.findByText(SCENARIO.name)).toBeTruthy();
    expect(mainText()).not.toContain(MAIN_ONLY);
    expect(calls.some((c) => c.method === "GET" && c.path === `${VILLAGE}/scenarios`)).toBe(true);
  });

  it("compares an item and shows the answer", async () => {
    open("/objets");
    render(<App />);
    const user = userEvent.setup();

    await user.type(await screen.findByLabelText("Objet"), "mystery");
    await user.click(screen.getByRole("button", { name: "Comparer" }));

    expect(await screen.findByText(/Non pris en charge/)).toBeTruthy();
    expect(mainText()).toContain(UNSUPPORTED_REASON);
    const sent = calls.filter((c) => c.method === "POST" && c.path === `${VILLAGE}/items/compare`);
    expect(sent).toHaveLength(1);
    expect(JSON.parse(sent[0]?.body ?? "null")).toEqual({ item: "mystery" });
  });
});

describe.each([
  ["/scenarios", /^Scénarios$/],
  ["/objets", /^Objets magiques$/],
])("%s on the builder base", (route, title) => {
  it("says it is for the home village only and sends nothing", async () => {
    open(route, "builder");
    render(<App />);

    await waitFor(() => expect(mainText()).toContain(MAIN_ONLY));
    expect(screen.getAllByRole("heading", { name: title }).length).toBeGreaterThan(0);
    const user = userEvent.setup();
    for (const button of within(screen.getByRole("main")).queryAllByRole("button")) {
      await user.click(button);
    }
    await pause();
    expect(calls).toEqual([]);
  });
});
