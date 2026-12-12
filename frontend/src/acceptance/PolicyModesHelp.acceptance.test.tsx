/**
 * T18 acceptance tests: the description of each connection mode and the README section on the rule
 * "aucun ouvrier inactif" (frozen with the exam commit).
 *
 * Guarantees:
 * - Réglages (`/reglages`), section « Connexions »: each of the four modes carries a visible description
 *   under its label. « Interdire les fins pendant le sommeil »: « Aucun ouvrier ne reste inactif quand une
 *   amélioration peut être lancée tout de suite. » « Tolérer une inactivité limitée », « Priorité à la
 *   progression » and « Minimiser les connexions »: « Un ouvrier peut rester inactif si attendre regroupe
 *   tes connexions ou améliore le plan. »
 * - Each description is tied to its radio button by `aria-describedby`, and the group keeps exactly its
 *   four radio buttons.
 * - The scenario form (`/scenarios`, overlay « Politique de connexion », select « Mode ») shows the same
 *   description for the chosen mode.
 * - The README holds a section « Modes de connexion et règle « aucun ouvrier inactif » » that names the four
 *   modes by their label, says that only the strict mode (« Interdire les fins pendant le sommeil »)
 *   guarantees the rule, gives the 15 minutes of tolerance of that guarantee, and says that in the three
 *   other modes a worker may wait.
 * - Saving the schedule sends the same body as before for each mode.
 *
 * Readings fixed here:
 *
 * - « visible »: the element is in the document, has no `hidden` attribute, no `aria-hidden="true"`, no
 *   `hidden` or `sr-only` class, and is not `display: none` nor `visibility: hidden` (for itself or an
 *   ancestor). The reader is witnessed on elements the repository already draws.
 * - « under its label »: the described element comes after the radio button in the document and before the
 *   next radio button. The radios are found by their exact label, as the frozen schedule tests do.
 * - « tied by `aria-describedby` »: the attribute of the radio lists ids; every id is an element of the
 *   page, and the text of those elements, white space collapsed, is the description. Each of the four
 *   radios has its own described element.
 * - The scenario form shows the description of the chosen mode and not that of the other kind.
 * - README: read from the repository root, the section runs from its `##` heading to the next `##`; a
 *   « block » is a paragraph or a list item. The reader of the sections is witnessed on an existing one.
 * - « the same body as before »: `{tz, weekly: [], exceptions: [], policy: {mode, tolerance_minutes,
 *   max_logins_per_day}}` with 0 / null for a field that does not apply, as the schedule page sends it
 *   today. Each case first requires the description of the chosen mode, so the test fails until the
 *   descriptions exist.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { render, screen, waitFor, within } from "@testing-library/react";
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
    const call: Call = {
      method: request.method.toUpperCase(),
      path: new URL(request.url).pathname,
      body: await request.clone().text(),
    };
    calls.push(call);
    const reply = handler(call);
    if (reply === undefined) {
      const code = call.path === SCHEDULE ? "schedule_not_found" : "not_found";
      return json(404, { detail: { code, message: "Introuvable." } });
    }
    return json(reply.status ?? 200, reply.body);
  };
  vi.stubGlobal("fetch", (input: unknown, init?: unknown) => router.dispatch(input, init));
}

function callsTo(method: string, path: string): Call[] {
  return calls.filter((c) => c.method === method && c.path === path);
}

// -------------------------------------------------------------------------------------- fixtures

const TAG = "P2Y8QQ0";
const VILLAGE = `/api/villages/${TAG}`;
const SCHEDULE = `${VILLAGE}/schedule`;

const STRICT_TEXT =
  "Aucun ouvrier ne reste inactif quand une amélioration peut être lancée tout de suite.";
const WAIT_TEXT =
  "Un ouvrier peut rester inactif si attendre regroupe tes connexions ou améliore le plan.";

const STRICT_LABEL = "Interdire les fins pendant le sommeil";
const MODES = [
  { label: STRICT_LABEL, mode: "strict", text: STRICT_TEXT },
  { label: "Tolérer une inactivité limitée", mode: "tolerance", text: WAIT_TEXT },
  { label: "Priorité à la progression", mode: "progress", text: WAIT_TEXT },
  { label: "Minimiser les connexions", mode: "min_logins", text: WAIT_TEXT },
] as const;

const STORED_SCHEDULE = {
  tz: "Europe/Paris",
  weekly: [],
  exceptions: [],
  policy: { mode: "strict", tolerance_minutes: 0, max_logins_per_day: null },
};

// ----------------------------------------------------------------------------------- helpers

type User = ReturnType<typeof userEvent.setup>;

function open(route: string): void {
  localStorage.setItem("clashpilot.village", TAG);
  window.history.pushState({}, "", route);
}

function collapse(text: string | null): string {
  return (text ?? "").replace(/[\s  ]+/g, " ").trim();
}

function isVisible(element: Element): boolean {
  if (!element.isConnected) {
    return false;
  }
  for (let node: Element | null = element; node !== null; node = node.parentElement) {
    const classes = node.className.toString().split(/\s+/);
    if (
      node.hasAttribute("hidden") ||
      node.getAttribute("aria-hidden") === "true" ||
      classes.includes("hidden") ||
      classes.includes("sr-only")
    ) {
      return false;
    }
    const style = window.getComputedStyle(node);
    if (style.display === "none" || style.visibility === "hidden") {
      return false;
    }
  }
  return true;
}

/** The elements an `aria-describedby` points to, or an error naming what is missing. */
function describers(field: HTMLElement, name: string): HTMLElement[] {
  const ids = (field.getAttribute("aria-describedby") ?? "").split(/\s+/).filter((id) => id !== "");
  if (ids.length === 0) {
    throw new Error(`the field "${name}" has no aria-describedby`);
  }
  return ids.map((id) => {
    const target = document.getElementById(id);
    if (target === null) {
      throw new Error(`the field "${name}" points to "${id}", which is not on the page`);
    }
    return target;
  });
}

function describedText(field: HTMLElement, name: string): string {
  return collapse(
    describers(field, name)
      .map((element) => element.textContent)
      .join(" "),
  );
}

function radioOf(label: string): HTMLElement {
  return screen.getByRole("radio", { name: label });
}

async function openSettings(): Promise<User> {
  installFetch((call) =>
    call.method === "PUT" && call.path === SCHEDULE ? { body: STORED_SCHEDULE } : undefined,
  );
  const user = userEvent.setup();
  open("/reglages");
  render(<App />);
  await screen.findByLabelText("Fuseau horaire");
  return user;
}

/** The description of the radio of `label`: tied to it, visible, text read. */
function descriptionOfRadio(label: string): { element: HTMLElement; text: string } {
  const radio = radioOf(label);
  const [element, ...others] = describers(radio, label);
  if (element === undefined || others.length > 0) {
    throw new Error(`the radio "${label}" must point to one description`);
  }
  return { element, text: describedText(radio, label) };
}

beforeEach(() => {
  localStorage.clear();
  installFetch(() => undefined);
});

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

// ----------------------------------------------------------------- witnesses of the test readers

describe("readers of this file", () => {
  it("read an existing description and an existing visible field", async () => {
    installFetch(() => undefined);
    open("/objets");
    render(<App />);
    const field = await screen.findByLabelText("Objet");
    expect(isVisible(field)).toBe(true);
    expect(describedText(field, "Objet")).toBe("Clé de la règle de l'objet dans le pack actif.");
    expect(isVisible(describers(field, "Objet")[0] as HTMLElement)).toBe(true);
  });

  it("judge a hidden element not visible", () => {
    const host = document.createElement("div");
    host.innerHTML =
      '<div hidden><p id="a">x</p></div><p id="b" class="sr-only">y</p><p id="c">z</p>';
    document.body.append(host);
    expect(isVisible(host.querySelector("#a") as Element)).toBe(false);
    expect(isVisible(host.querySelector("#b") as Element)).toBe(false);
    expect(isVisible(host.querySelector("#c") as Element)).toBe(true);
    host.remove();
  });
});

// -------------------------------------------------------------------------------- settings page

describe("Réglages : description de chaque mode", () => {
  it("keeps exactly the four radio buttons of the group, in order", async () => {
    await openSettings();
    const group = screen.getByRole("radiogroup", { name: "Politique de connexion" });
    const radios = within(group).getAllByRole("radio");
    expect(radios).toHaveLength(4);
    for (const [index, { label }] of MODES.entries()) {
      expect(radios[index], label).toBe(radioOf(label));
      // Each of the four keeps its description (red until the descriptions exist).
      expect(descriptionOfRadio(label).text, label).not.toBe("");
    }
  });

  it.each(MODES)(
    "describes $label by a visible text tied to its radio",
    async ({ label, text }) => {
      await openSettings();
      const { element, text: described } = descriptionOfRadio(label);
      expect(described).toBe(text);
      expect(isVisible(element), `${label}: the description is hidden`).toBe(true);
    },
  );

  it("gives each radio its own described element, in the order of the modes", async () => {
    await openSettings();
    const elements = MODES.map(({ label }) => descriptionOfRadio(label).element);
    expect(new Set(elements).size).toBe(4);
  });

  it("places each description under its own radio, before the next one", async () => {
    await openSettings();
    for (const [index, { label }] of MODES.entries()) {
      const radio = radioOf(label);
      const { element } = descriptionOfRadio(label);
      expect(
        radio.compareDocumentPosition(element) & Node.DOCUMENT_POSITION_FOLLOWING,
        label,
      ).not.toBe(0);
      const next = MODES[index + 1];
      if (next !== undefined) {
        expect(
          radioOf(next.label).compareDocumentPosition(element) & Node.DOCUMENT_POSITION_PRECEDING,
          label,
        ).not.toBe(0);
      }
    }
  });

  it("says that no worker stays idle for the strict mode only", async () => {
    await openSettings();
    const page = collapse(document.body.textContent);
    const times = (text: string) => page.split(text).length - 1;
    expect(times(STRICT_TEXT), "the page shows the strict description once").toBe(1);
    expect(times(WAIT_TEXT), "the page shows the waiting description for three modes").toBe(3);
    expect(descriptionOfRadio(STRICT_LABEL).text).not.toBe(WAIT_TEXT);
  });

  it.each([
    [
      "strict",
      STRICT_LABEL,
      async () => {},
      { mode: "strict", tolerance_minutes: 0, max_logins_per_day: null },
    ],
    [
      "tolerance",
      "Tolérer une inactivité limitée",
      async (user: User) => {
        const field = screen.getByLabelText(/Durée de tolérance/);
        await user.clear(field);
        await user.type(field, "45");
      },
      { mode: "tolerance", tolerance_minutes: 45, max_logins_per_day: null },
    ],
    [
      "progress",
      "Priorité à la progression",
      async () => {},
      { mode: "progress", tolerance_minutes: 0, max_logins_per_day: null },
    ],
    [
      "min_logins",
      "Minimiser les connexions",
      async (user: User) => {
        const field = screen.getByLabelText(/Nombre maximal de connexions par jour/);
        await user.clear(field);
        await user.type(field, "3");
      },
      { mode: "min_logins", tolerance_minutes: 0, max_logins_per_day: 3 },
    ],
  ] as const)(
    "saves the mode %s with the same body as before",
    async (mode, label, fillExtra, policy) => {
      const user = await openSettings();
      const tz = screen.getByLabelText("Fuseau horaire");
      await user.clear(tz);
      await user.type(tz, "Europe/Paris");
      await user.click(radioOf(label));
      await fillExtra(user);
      expect(
        descriptionOfRadio(label).text,
        `${mode}: the description of the chosen mode`,
      ).not.toBe("");
      await user.click(screen.getByRole("button", { name: "Enregistrer l'horaire" }));

      await waitFor(() => expect(callsTo("PUT", SCHEDULE)).toHaveLength(1));
      expect(JSON.parse(callsTo("PUT", SCHEDULE)[0]?.body ?? "null")).toEqual({
        tz: "Europe/Paris",
        weekly: [],
        exceptions: [],
        policy,
      });
    },
  );
});

// ------------------------------------------------------------------------------- scenario form

describe("Scénarios : description du mode choisi", () => {
  async function openPolicyOverlay(): Promise<User> {
    installFetch((call) => {
      if (call.method === "GET" && call.path === SCHEDULE) {
        return { body: STORED_SCHEDULE };
      }
      if (call.method === "GET" && call.path === `${VILLAGE}/scenarios`) {
        return { body: [] };
      }
      if (call.method === "GET" && call.path === "/api/meta/strategies") {
        return { body: { strategies: [] } };
      }
      return undefined;
    });
    const user = userEvent.setup();
    open("/scenarios");
    render(<App />);
    await user.selectOptions(
      await screen.findByLabelText("Modification"),
      "Politique de connexion",
    );
    return user;
  }

  it.each(MODES)("shows the description of $label once it is chosen", async ({ label, text }) => {
    const user = await openPolicyOverlay();
    await user.selectOptions(screen.getByLabelText("Mode"), label);

    const shown = await screen.findByText(text).catch(() => {
      throw new Error(`the scenario form shows no description for the mode "${label}"`);
    });
    expect(isVisible(shown), `${label}: the description is hidden`).toBe(true);
    const other = text === STRICT_TEXT ? WAIT_TEXT : STRICT_TEXT;
    expect(screen.queryByText(other), `${label}: the description of the other kind`).toBeNull();
  });
});

// -------------------------------------------------------------------------------------- README

const README = readFileSync(resolve(process.cwd(), "..", "README.md"), "utf8").replace(
  /\r\n/g,
  "\n",
);

/** The text of the section under the `##` heading `title` (white space of the heading collapsed). */
function sectionOf(title: string): string | undefined {
  const lines = README.split("\n");
  const start = lines.findIndex(
    (line) => line.startsWith("## ") && collapse(line.slice(3)) === collapse(title),
  );
  if (start < 0) {
    return undefined;
  }
  const rest = lines.slice(start + 1);
  const end = rest.findIndex((line) => line.startsWith("## "));
  return (end < 0 ? rest : rest.slice(0, end)).join("\n");
}

/** Paragraphs and list items of a section, each on one line. */
function blocksOf(section: string): string[] {
  return section
    .split(/\n\s*\n|\n(?=\s*(?:[-*]|\d+\.)\s)/)
    .map((block) => collapse(block))
    .filter((block) => block !== "");
}

const README_TITLE = "Modes de connexion et règle « aucun ouvrier inactif »";

describe("README : modes de connexion et règle « aucun ouvrier inactif »", () => {
  it("reads an existing section (witness of the reader)", () => {
    const existing = sectionOf("Date d'Hôtel de Ville et chemin critique");
    expect(existing).toBeDefined();
    expect(blocksOf(existing ?? "").some((block) => block.includes("La marge"))).toBe(true);
  });

  it("carries the section", () => {
    expect(sectionOf(README_TITLE), `no "## ${README_TITLE}" section in README.md`).toBeDefined();
  });

  it("names the four modes by their label", () => {
    const section = collapse(sectionOf(README_TITLE) ?? "");
    expect(section, "the section is missing or empty").not.toBe("");
    for (const { label } of MODES) {
      expect(section, label).toContain(label);
    }
  });

  it("says that only the strict mode guarantees the rule", () => {
    const blocks = blocksOf(sectionOf(README_TITLE) ?? "");
    expect(
      blocks.some(
        (block) =>
          block.includes(STRICT_LABEL) && /\bseule?\b/i.test(block) && /garanti/i.test(block),
      ),
      "no block says that only « Interdire les fins pendant le sommeil » guarantees the rule",
    ).toBe(true);
  });

  it("gives the 15 minutes of tolerance of that guarantee", () => {
    const blocks = blocksOf(sectionOf(README_TITLE) ?? "");
    expect(
      blocks.some((block) => /\b15\s*minutes\b|\b900\s*(?:s\b|secondes)/i.test(block)),
      "no block gives the 15 minutes",
    ).toBe(true);
  });

  it("says that a worker may wait in the three other modes", () => {
    const blocks = blocksOf(sectionOf(README_TITLE) ?? "");
    const others = MODES.filter(({ mode }) => mode !== "strict").map(({ label }) => label);
    expect(
      blocks.some(
        (block) =>
          /peut\s+(?:attendre|rester\s+inactif)/i.test(block) &&
          (/trois\s+autres\s+modes/i.test(block) || others.every((label) => block.includes(label))),
      ),
      "no block says that a worker may wait in the three other modes",
    ).toBe(true);
  });
});
