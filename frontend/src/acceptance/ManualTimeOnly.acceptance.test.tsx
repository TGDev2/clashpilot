/**
 * T09 acceptance tests: the manual input and the dashboard without resources (frozen with the exam
 * commit).
 *
 * Guarantees:
 * - In the interface, the Saisie manuelle only shows the builders (home village and builder base),
 *   the magic items and the events; it has neither « Ressources en stock », nor an income field,
 *   nor a cost cut field; saving it sends a body without any of the refused keys.
 * - The dashboard no longer shows stocks and still shows the builder count with its provenance.
 *
 * Readings fixed here:
 *
 * - The refused keys are those `PUT .../manual` answers 422 to: `resources`, `farm_rate`,
 *   `storage_override`, `cost_pct` on an event, and the old free gold pass (`gold_pass: {}` or
 *   `{"season": "x"}`). The body may hold `gold_pass` in another shape (a later task gives it a
 *   strict one), never those two.
 * - The stubbed server answers either as the API of this task (`GET .../manual` without
 *   `resources`, `farm_rate`, `storage_override`, `gold_pass`, events without `cost_pct`; `GET
 *   .../state` without `resources`) or as an older server still holding stocks, incomes, a storage
 *   override, a free gold pass and an event with `cost_pct`. The interface shows none of that and
 *   sends none of it back, whatever the answer holds.
 * - The manual input is the section `#saisie` of `/importer`. « shows the builders »: the number
 *   fields « Nombre de constructeurs » and « Ouvriers de la base » filled from the stored document;
 *   « the magic items »: the fields « Nom de l'objet » and « Quantité » of the stored item; « the
 *   events »: the fields of the stored event (« Nom de l'événement » holds its label) and the
 *   button « Ajouter un événement ». « nothing else »: no form control of the section is labelled
 *   with a resource name (Or, Élixir, Élixir noir, Gemmes, the three ores, the two builder base
 *   resources), a status, an income (« Revenu ») or a cost (« coût »), and its text holds neither
 *   « Ressources en stock » nor « Revenu par heure » nor « Réduction de coût », nor a stored stock.
 * - « the builder count with its provenance » on the dashboard (`/`): an `li`, `tr`, `article`,
 *   `row` or `listitem` of `main` holds the count of `GET .../state` `builders` and the
 *   provenance badge of its status (Confirmé, Estimé). « no stocks »: no such element starts with
 *   a resource name, no heading reads « Ressources », and a stock an older server sends is not
 *   shown.
 * - Texts are read on `textContent` with white space collapsed (number separators included).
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

const TAG = "QV9M4TK";
const VILLAGE = `/api/villages/${TAG}`;
const MANUAL = `${VILLAGE}/manual`;
const STATE_PATH = `${VILLAGE}/state`;

const NOW = Math.floor(Date.now() / 1000);
const DAY = 86_400;

/** A stock only an older server would send: it must never be shown. */
const STOCK = 4_321_987;
const STOCK_DIGITS = "4321987";

const STORED_EVENT = {
  label: "Semaine des bâtisseurs",
  start: NOW + DAY,
  end: NOW + 3 * DAY,
  lane: "builder",
  duration_pct: 80,
  base: "builder",
};

/** `GET .../manual` as the API of this task answers it. */
const MANUAL_DOC = {
  village_id: TAG,
  builders_total: 5,
  builder_base_builders: 2,
  magic_items: { book_of_building: 1 },
  events: [STORED_EVENT],
  source: "manual",
  updated_at: NOW - DAY,
};

/** `GET .../manual` as an older server answered it, with every key this task removes. */
const OLD_MANUAL_DOC = {
  ...MANUAL_DOC,
  resources: {
    gold: { value: STOCK, status: "confirmed", as_of: NOW - DAY, source: "manual" },
    builder_gold: { value: STOCK, status: "estimated", as_of: NOW - DAY, source: "manual" },
  },
  gold_pass: { season: "x" },
  farm_rate: { gold: { low: 1_000, expected: 2_000, high: 3_000 } },
  storage_override: { gold: 25_000_000 },
  events: [{ ...STORED_EVENT, cost_pct: 70 }],
};

type Provenance = { value: number | null; status: string; source: string; as_of: number | null };

function stateOf(builders: Provenance, withStocks: boolean) {
  const state = {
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
    builders,
    builder_base_builders: { value: 2, status: "confirmed", source: "manual", as_of: NOW - DAY },
  };
  if (!withStocks) {
    return state;
  }
  const stock = { value: STOCK, status: "confirmed", source: "manual", as_of: NOW - DAY };
  return {
    ...state,
    resources: {
      gold: stock,
      elixir: stock,
      dark_elixir: stock,
      gems: stock,
      shiny_ore: stock,
      glowy_ore: stock,
      starry_ore: stock,
    },
  };
}

const TYPED_BUILDERS: Provenance = { value: 7, status: "confirmed", source: "manual", as_of: NOW };
const ESTIMATED_BUILDERS: Provenance = {
  value: 6,
  status: "estimated",
  source: "model",
  as_of: NOW - DAY,
};

function parsed(call: Call): Record<string, unknown> {
  return (call.body === "" ? {} : JSON.parse(call.body)) as Record<string, unknown>;
}

/** The stub server: `manual` is the stored manual document, `state` the village state. */
function world(manual: Record<string, unknown>, state: unknown): Handler {
  return (call) => {
    if (call.method === "PUT" && call.path === MANUAL) {
      return { body: { ...MANUAL_DOC, ...parsed(call), updated_at: NOW } };
    }
    if (call.method !== "GET") {
      return undefined;
    }
    switch (call.path) {
      case MANUAL:
        return { body: manual };
      case STATE_PATH:
        return { body: state };
      case "/api/gamedata/packs":
        return { body: [] };
      default:
        return undefined;
    }
  };
}

// ----------------------------------------------------------------------------------- helpers

const RESOURCE_NAMES = [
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
const RESOURCE_LABEL = /(^|\s)(Or|Élixir|Gemmes|Minerai)(\s|$)/;
const FORBIDDEN_LABEL = /Statut|Revenu|co[uû]t|stock|Ressource/i;
const STATUS_TEXT: Record<string, string> = { confirmed: "Confirmé", estimated: "Estimé" };

function open(route: string): void {
  localStorage.setItem("clashpilot.village", TAG);
  window.history.pushState({}, "", route);
}

/** The text nodes of `node` joined by spaces: sibling elements never glue their words. */
function textOf(node: Node): string {
  const walker = document.createTreeWalker(node, NodeFilter.SHOW_TEXT);
  const parts: string[] = [];
  for (let text = walker.nextNode(); text !== null; text = walker.nextNode()) {
    parts.push(text.textContent ?? "");
  }
  return parts.join(" ").replace(/\s+/g, " ").trim();
}

function main(): HTMLElement {
  return screen.getByRole("main");
}

function manualSection(): HTMLElement {
  const section = document.getElementById("saisie");
  expect(section, "manual input (#saisie of /importer)").not.toBeNull();
  return section as HTMLElement;
}

function labelOf(control: Element): string {
  const input = control as HTMLInputElement;
  const labels = [...(input.labels ?? [])].map((label) => textOf(label));
  return [control.getAttribute("aria-label") ?? "", ...labels].join(" ").trim();
}

/** The labels of every form control of the manual input section. */
function controlLabels(): string[] {
  return [...manualSection().querySelectorAll("input, select, textarea")].map(labelOf);
}

function sent(method: string, path: string): Call[] {
  return calls.filter((c) => c.method === method && c.path === path);
}

async function request(method: string, path: string): Promise<Call> {
  await waitFor(() => expect(sent(method, path), `${method} ${path}`).not.toHaveLength(0));
  return sent(method, path).at(-1) as Call;
}

/** Lets the requests still in flight answer and the page render them. */
function pause(): Promise<void> {
  return new Promise((done) => setTimeout(done, 80));
}

/** Waits for the manual input to show the stored document. */
async function shownManualInput(): Promise<void> {
  await waitFor(() => {
    expect(
      document.getElementById("saisie"),
      "manual input (#saisie) showing the stored document",
    ).not.toBeNull();
    const section = within(manualSection());
    const builders = section.getByRole("spinbutton", { name: "Nombre de constructeurs" });
    expect((builders as HTMLInputElement).value, "home builders of the stored document").toBe("5");
    const builderBase = section.getByRole("spinbutton", { name: "Ouvriers de la base" });
    expect((builderBase as HTMLInputElement).value, "builder base builders").toBe("2");
  });
  const section = within(manualSection());
  const itemNames = section.getAllByLabelText("Nom de l'objet") as HTMLInputElement[];
  expect(itemNames.map((input) => input.value)).toContain("book_of_building");
  expect(section.getAllByLabelText("Quantité")).not.toHaveLength(0);
  const eventNames = section.getAllByLabelText("Nom de l'événement") as HTMLInputElement[];
  expect(eventNames.map((input) => input.value)).toContain(STORED_EVENT.label);
  expect(section.getByRole("button", { name: "Ajouter un événement" })).toBeTruthy();
}

function expectNoResourceControl(): void {
  const labels = controlLabels();
  expect(labels.length, "form controls of the manual input").toBeGreaterThan(0);
  const resourceLabels = labels.filter((label) => RESOURCE_LABEL.test(label));
  expect(resourceLabels, "controls labelled with a resource").toEqual([]);
  const forbidden = labels.filter((label) => FORBIDDEN_LABEL.test(label));
  expect(forbidden, "status, income or cost controls").toEqual([]);
  const text = textOf(manualSection());
  expect(text).not.toMatch(/Ressources en stock/);
  expect(text).not.toMatch(/Revenu par heure/);
  expect(text).not.toMatch(/Réduction de coût/);
  expect(text.replace(/\s/g, ""), "a stored stock").not.toContain(STOCK_DIGITS);
}

async function addEventAndSave(): Promise<Record<string, unknown>> {
  const user = userEvent.setup();
  const section = within(manualSection());
  await user.click(section.getByRole("button", { name: "Ajouter un événement" }));
  const last = (label: string) => section.getAllByLabelText(label).at(-1) as HTMLElement;
  await user.type(last("Nom de l'événement"), "Fête des bâtisseurs");
  await user.type(last("Début"), "2027-01-10T08:00");
  await user.type(last("Fin"), "2027-01-17T08:00");
  await user.type(last("Réduction de durée (%)"), "50");
  expectNoResourceControl();
  await user.click(section.getByRole("button", { name: "Enregistrer la saisie" }));
  return parsed(await request("PUT", MANUAL));
}

function expectNoRefusedKey(body: Record<string, unknown>): void {
  for (const key of ["resources", "farm_rate", "storage_override"]) {
    expect(Object.keys(body), `PUT body key ${key}`).not.toContain(key);
  }
  expect([{}, { season: "x" }], "free gold pass in the PUT body").not.toContainEqual(
    body.gold_pass,
  );
  const events = body.events as Record<string, unknown>[];
  expect(Array.isArray(events), "events of the PUT body").toBe(true);
  expect(events.length, "events of the PUT body").toBeGreaterThan(0);
  for (const event of events) {
    expect(Object.keys(event), `event « ${String(event.label)} »`).not.toContain("cost_pct");
  }
}

/** The list rows of the dashboard, as the E12 markup contract names them. */
function dashboardRows(): HTMLElement[] {
  const page = document.querySelector("main");
  return page === null
    ? []
    : [...page.querySelectorAll<HTMLElement>("li, tr, article, [role='row'], [role='listitem']")];
}

async function builderRow(builders: Provenance): Promise<HTMLElement> {
  const count = new RegExp(`(^|\\s)${String(builders.value)}(\\s|$)`);
  const badge = STATUS_TEXT[builders.status] as string;
  return waitFor(() => {
    const rows = dashboardRows().filter((row) => {
      const text = textOf(row);
      return count.test(text) && text.includes(badge);
    });
    expect(
      rows,
      `row with the builder count ${String(builders.value)} and « ${badge} »`,
    ).not.toHaveLength(0);
    return rows[0] as HTMLElement;
  });
}

function expectNoStock(): void {
  const stockRows = dashboardRows().filter((row) =>
    RESOURCE_NAMES.some((name) => textOf(row).startsWith(`${name} `) || textOf(row) === name),
  );
  expect(stockRows.map(textOf), "stock rows of the dashboard").toEqual([]);
  const headings = within(main())
    .queryAllByRole("heading")
    .map((heading) => textOf(heading));
  expect(headings, "dashboard headings").not.toContain("Ressources");
  expect(textOf(main()).replace(/\s/g, ""), "a stock of the state").not.toContain(STOCK_DIGITS);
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

// ------------------------------------------------------------------------------ Saisie manuelle

describe("Saisie manuelle without resources", () => {
  it("shows the builders, the magic items and the events of the stored document, nothing else", async () => {
    installFetch(world(MANUAL_DOC, stateOf(TYPED_BUILDERS, false)));
    open("/importer#saisie");
    render(<App />);

    await shownManualInput();
    await pause();
    expectNoResourceControl();
  });

  it("saves a body without any refused key", async () => {
    installFetch(world(MANUAL_DOC, stateOf(TYPED_BUILDERS, false)));
    open("/importer#saisie");
    render(<App />);

    await shownManualInput();
    expectNoRefusedKey(await addEventAndSave());
  });

  it("shows no stock, income nor cost cut when an older server still sends them", async () => {
    installFetch(world(OLD_MANUAL_DOC, stateOf(TYPED_BUILDERS, true)));
    open("/importer#saisie");
    render(<App />);

    await shownManualInput();
    await pause();
    expectNoResourceControl();
  });

  it("sends none of the stored refused keys back when an older server still sends them", async () => {
    installFetch(world(OLD_MANUAL_DOC, stateOf(TYPED_BUILDERS, true)));
    open("/importer#saisie");
    render(<App />);

    await shownManualInput();
    expectNoRefusedKey(await addEventAndSave());
  });
});

// ------------------------------------------------------------------------------- Tableau de bord

describe("Tableau de bord without stocks", () => {
  for (const builders of [TYPED_BUILDERS, ESTIMATED_BUILDERS]) {
    it(`shows the ${builders.status} builder count with its badge and no stock`, async () => {
      installFetch(world(MANUAL_DOC, stateOf(builders, false)));
      open("/");
      render(<App />);

      await builderRow(builders);
      await request("GET", STATE_PATH);
      await pause();
      expectNoStock();
    });
  }

  it("shows no stock when an older server still sends them", async () => {
    installFetch(world(OLD_MANUAL_DOC, stateOf(TYPED_BUILDERS, true)));
    open("/");
    render(<App />);

    await builderRow(TYPED_BUILDERS);
    await pause();
    expectNoStock();
  });
});
