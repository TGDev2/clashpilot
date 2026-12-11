/**
 * T07 acceptance tests: the interface without economy around the plan (frozen with the exam commit).
 *
 * Guarantee: the scenario comparison table has no column « Coût restant » any more, the page Objets
 * magiques has no helpers table nor any column « Coût », the Historique has no label for the
 * resource corrections any more.
 *
 * Readings fixed here:
 *
 * - The stubbed server still answers as an older one would: comparison rows carrying `remaining_cost`,
 *   a gems answer carrying `helpers` (one priced upgrade) and consequences carrying `resource`,
 *   `before`, `after`, a journal holding a `resources_corrected` row. The interface shows none of it,
 *   whatever the answer holds.
 * - « no column « Coût restant » »: the comparison table (the one with the column « Preuve ») has no
 *   column header « Coût restant », and the page shows that text nowhere.
 * - « no helpers table nor any column « Coût » »: after « Comparer les gemmes » (and after
 *   « Comparer » of an item), no heading « Assistants », no table with a column « Assistant », and no
 *   table of the page with a column « Coût ».
 * - « no label for the resource corrections »: `fr.history.types` has no key `resources_corrected`,
 *   and the page `/historique` never shows « Ressources corrigées », even for such a row.
 * - Each absence is read once the page shows something that exists today: the comparison table with
 *   its columns « Tâches terminées » and « Preuve », the gems options table with its row « Finir avec
 *   des gemmes », the item options table with its column « Variation du score », the journal row
 *   « Lancement ».
 * - Texts are read on `textContent` with white space collapsed.
 */
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "../App";
import { fr } from "../i18n/fr";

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
  return new Response(status === 204 ? null : JSON.stringify(body ?? null), {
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

function callsTo(method: string, path: string): Call[] {
  return calls.filter((call) => call.method === method && call.path === path);
}

// -------------------------------------------------------------------------------------- fixtures

const TAG = "R7KQ2VL";
const VILLAGE = `/api/villages/${TAG}`;
const ZONE = "Europe/Lisbon";
const NOW = Date.UTC(2026, 11, 3, 10, 0, 0) / 1000;
const DAY = 86_400;

const PROFILE = {
  tz: ZONE,
  weekly: [],
  exceptions: [],
  policy: { mode: "strict", tolerance_minutes: 0, max_logins_per_day: null },
};
const HEURISTIC = { kind: "heuristic", objective: 10, bound: null, gap_abs: null, scope: "" };
const RELIABILITY = { level: "high", factors: [] };

/** The routes every page may read: the schedule (zone) and the strategies. */
function common(call: Call): Reply | undefined {
  if (call.method === "GET" && call.path === `${VILLAGE}/schedule`) {
    return { body: PROFILE };
  }
  if (call.method === "GET" && call.path === "/api/meta/strategies") {
    return { body: { strategies: [{ key: "balanced", label: "Équilibrée", weights: {} }] } };
  }
  return undefined;
}

function chain(...handlers: Handler[]): Handler {
  return (call) => {
    for (const handler of handlers) {
      const reply = handler(call);
      if (reply !== undefined) {
        return reply;
      }
    }
    return undefined;
  };
}

// ----------------------------------------------------------------------------------- helpers

function open(route: string): void {
  localStorage.setItem("clashpilot.village", TAG);
  window.history.pushState({}, "", route);
}

function textOf(node: Node): string {
  const parts: string[] = [];
  const walker = document.createTreeWalker(node, NodeFilter.SHOW_TEXT);
  for (let text = walker.nextNode(); text !== null; text = walker.nextNode()) {
    parts.push(text.textContent ?? "");
  }
  return parts.join(" ").replace(/\s+/g, " ").trim();
}

function bodyText(): string {
  return textOf(document.body);
}

function headersOf(table: HTMLElement): string[] {
  return within(table)
    .queryAllByRole("columnheader")
    .map((header) => textOf(header));
}

/** The table whose column headers include `header`, once it is on the page. */
async function tableWith(header: string): Promise<HTMLElement> {
  return waitFor(() => {
    const found = screen.queryAllByRole("table").find((table) => headersOf(table).includes(header));
    if (found === undefined) {
      throw new Error(`no table with the column "${header}"`);
    }
    return found;
  });
}

function rowsOf(table: HTMLElement): HTMLElement[] {
  return within(table)
    .getAllByRole("row")
    .filter((row) => within(row).queryAllByRole("columnheader").length === 0);
}

/** No table of the page has a column `header`. */
function expectNoColumn(header: string): void {
  for (const table of screen.queryAllByRole("table")) {
    expect(headersOf(table)).not.toContain(header);
  }
}

beforeEach(() => {
  localStorage.clear();
  installFetch(() => undefined);
});

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

// ---------------------------------------------------------------------------------- Scénarios

const SCENARIO = {
  scenario_id: 31,
  plan_id: 5,
  name: "Labo tout de suite",
  overlays: [{ type: "start_now", task_id: "lab-2" }],
  status: "ok",
  reasons: [],
  now: NOW,
  horizon_end: NOW + 90 * DAY,
  timezone: ZONE,
  engine: "auto",
  profile: "fast",
  assignments: [],
  proof: HEURISTIC,
  warnings: [],
};

function figures(overrides: Record<string, unknown>) {
  return {
    goal_finish: null,
    finished_count: null,
    remaining_cost: null,
    value_gained: null,
    hero_unavailable_s: null,
    logins: null,
    idle_builder_s: null,
    proof: HEURISTIC,
    ...overrides,
  };
}

/** A comparison as an older server answers it: each row still carries `remaining_cost`. */
const COMPARISON = {
  plan: {
    plan_id: 5,
    ...figures({ finished_count: 27, remaining_cost: { gold: 444_333, elixir: 22_111 } }),
  },
  scenarios: [
    {
      scenario_id: 31,
      name: "Labo tout de suite",
      status: "ok",
      ...figures({ finished_count: 29, remaining_cost: { gold: 333_222 } }),
    },
  ],
};

function scenarioWorld(): Handler {
  return chain(common, (call) => {
    if (call.method === "GET" && call.path === `${VILLAGE}/scenarios`) {
      return { body: [SCENARIO] };
    }
    if (call.method === "POST" && call.path === `${VILLAGE}/scenarios/compare`) {
      return { body: COMPARISON };
    }
    return undefined;
  });
}

describe("Scénarios", () => {
  it("compares without a column Coût restant", async () => {
    installFetch(scenarioWorld());
    const user = userEvent.setup();
    open("/scenarios");
    render(<App />);

    await user.click(await screen.findByRole("checkbox", { name: "Comparer Labo tout de suite" }));
    await user.click(screen.getByRole("button", { name: "Comparer la sélection" }));
    await waitFor(() => expect(callsTo("POST", `${VILLAGE}/scenarios/compare`)).toHaveLength(1));

    const table = await tableWith("Preuve");
    const headers = headersOf(table);
    expect(headers).toContain("Tâches terminées");
    expect(rowsOf(table).map((row) => textOf(row.children[0] as Element))).toEqual([
      "Plan réel",
      "Labo tout de suite",
    ]);
    expect(headers).not.toContain("Coût restant");
    expect(bodyText()).not.toContain("Coût restant");
  });
});

// ---------------------------------------------------------------------------- Objets magiques

/** A consequence as an older server answers it, with the resource keys. */
const consequence = (code: string, message: string, extra: Record<string, unknown> = {}) => ({
  code,
  message,
  task_id: null,
  end_before: null,
  end_after: null,
  resource: null,
  before: null,
  after: null,
  ...extra,
});

function option(overrides: Record<string, unknown>) {
  return {
    kind: "use",
    task_id: "cannon-3",
    at: NOW,
    score_delta: 0,
    finish_delta_s: 0,
    consequences: [],
    reliability: RELIABILITY,
    gems: null,
    ...overrides,
  };
}

const ITEM_ANSWER = {
  status: "ok",
  reasons: [],
  options: [
    option({
      score_delta: 1.75,
      consequences: [
        consequence("job_shortened", "Le canon finit 25 min plus tôt.", {
          task_id: "cannon-3",
          end_before: NOW + 1_500,
          end_after: NOW,
        }),
      ],
    }),
    option({ kind: "keep", task_id: null, at: null, score_delta: 0 }),
  ],
  proof: HEURISTIC,
  reference_plan_id: 5,
  scope: "Comparaison sur 1 tâche candidate",
};

/** A gems answer as an older server answers it: `helpers` holds one priced upgrade. */
const GEMS_ANSWER = {
  status: "ok",
  reasons: [],
  options: [
    option({
      kind: "gem_finish",
      score_delta: 0.5,
      gems: 77,
      consequences: [consequence("job_shortened", "Le canon finit tout de suite.")],
    }),
    option({ kind: "keep", task_id: null, at: null, score_delta: 0 }),
  ],
  proof: HEURISTIC,
  reference_plan_id: 5,
  scope: "Comparaison sur 1 amélioration en cours",
  helpers: {
    status: "ok",
    reasons: [],
    options: [
      {
        data_id: 1_000_700,
        from_level: 2,
        to_level: 3,
        cost: { gems: 75 },
        score_delta: null,
        consequences: [],
        reliability: RELIABILITY,
      },
    ],
  },
};

function itemsWorld(): Handler {
  return chain(common, (call) => {
    if (call.method === "POST" && call.path === `${VILLAGE}/items/compare`) {
      return { body: ITEM_ANSWER };
    }
    if (call.method === "POST" && call.path === `${VILLAGE}/gems/compare`) {
      return { body: GEMS_ANSWER };
    }
    return undefined;
  });
}

describe("Objets magiques", () => {
  it("compares the gems without a helpers table nor a column Coût", async () => {
    installFetch(itemsWorld());
    const user = userEvent.setup();
    open("/objets");
    render(<App />);

    await user.click(await screen.findByRole("button", { name: "Comparer les gemmes" }));
    await waitFor(() => expect(callsTo("POST", `${VILLAGE}/gems/compare`)).toHaveLength(1));

    const table = await tableWith("Variation du score");
    expect(rowsOf(table).map((row) => textOf(row.children[0] as Element))).toContain(
      "Finir avec des gemmes",
    );
    expect(screen.queryByRole("heading", { name: "Assistants" })).toBeNull();
    expectNoColumn("Assistant");
    expectNoColumn("Coût");
  });

  it("compares an item without a column Coût", async () => {
    installFetch(itemsWorld());
    const user = userEvent.setup();
    open("/objets");
    render(<App />);

    await user.type(await screen.findByLabelText("Objet"), "book_of_building");
    await user.click(screen.getByRole("button", { name: "Comparer" }));
    await waitFor(() => expect(callsTo("POST", `${VILLAGE}/items/compare`)).toHaveLength(1));

    const table = await tableWith("Variation du score");
    expect(rowsOf(table)).toHaveLength(2);
    expectNoColumn("Coût");
    expect(screen.queryByRole("heading", { name: "Assistants" })).toBeNull();
  });
});

// --------------------------------------------------------------------------------- Historique

/** A journal as an older database holds it: a resource correction next to a start. */
const JOURNAL = [
  {
    entry_id: 2,
    type: "resources_corrected",
    at: NOW - 600,
    task_id: null,
    payload: { resources: { gold: 1_000 } },
    plan_id: 5,
  },
  {
    entry_id: 1,
    type: "task_started",
    at: NOW - 1_200,
    task_id: "cannon-3",
    payload: { lane: "builder", lane_slot: 0, end: NOW + 300 },
    plan_id: 4,
  },
];

describe("Historique", () => {
  it("has no label for the resource corrections", () => {
    expect(Object.keys(fr.history.types)).toContain("task_started");
    expect(Object.keys(fr.history.types)).not.toContain("resources_corrected");
  });

  it("never says Ressources corrigées", async () => {
    installFetch(
      chain(common, (call) =>
        call.method === "GET" && call.path === `${VILLAGE}/journal` ? { body: JOURNAL } : undefined,
      ),
    );
    open("/historique");
    render(<App />);

    expect(await screen.findByText("Lancement")).toBeTruthy();
    expect(bodyText()).not.toContain("Ressources corrigées");
  });
});
