/**
 * T01 acceptance tests: a gold pass reduction that is not a whole number is refused in the form
 * with the gold pass message (frozen with the exam commit).
 *
 * Guarantee:
 * - In the Saisie manuelle (`/importer`), box « J'ai le Pass or » checked, the end and the
 *   schedule valid, a « Réduction de durée des ouvriers (%) » of `12.5`, or a « Réduction de durée
 *   du laboratoire (%) » of `-5`, then « Enregistrer la saisie », shows in an alert exactly « Une
 *   réduction du Pass or est un entier de 0 à 99. », does not show « Les valeurs doivent être des
 *   nombres entiers positifs. » and sends no `PUT .../manual`.
 *
 * Readings fixed here:
 *
 * - The manual input is the section `#saisie` of `/importer`; every control is found by its exact
 *   label inside it. The stubbed server answers the reads of the page (manual input without gold
 *   pass, a schedule in `Europe/Paris`, the state), `POST .../schedule/to-epoch` with an arbitrary
 *   instant for the typed end, and echoes a `PUT`.
 * - « in an alert »: one element with `role="alert"` whose text, white space collapsed, is the
 *   message. « does not show »: no element of the page holds the other text. The reader of the
 *   alerts is witnessed on an error the form already shows (an item without quantity), and the
 *   valid form is witnessed to send its `PUT`, so the absence of a `PUT` below is not a form that
 *   never saves.
 * - Texts are read from the text nodes, white space collapsed.
 */
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "../App";

// ---------------------------------------------------------------------------------- fetch stub

type Call = { method: string; path: string; body: string };
type Reply = { status?: number; body?: unknown };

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

const TAG = "GP9R4XQ";
const VILLAGE = `/api/villages/${TAG}`;
const MANUAL = `${VILLAGE}/manual`;
const SCHEDULE = `${VILLAGE}/schedule`;
const TO_EPOCH = `${SCHEDULE}/to-epoch`;
const NOW = Math.floor(Date.now() / 1000);
const DAY = 86_400;

const MANUAL_DOC = {
  village_id: TAG,
  builders_total: 5,
  builder_base_builders: 2,
  magic_items: { book_of_building: 1 },
  events: [],
  source: "manual",
  updated_at: NOW - DAY,
};

const TYPED = "2027-02-03T04:05";
const TYPED_EPOCH = 1_900_000_123;

function reply(call: Call): Reply | undefined {
  if (call.method === "PUT" && call.path === MANUAL) {
    return {
      body: { ...MANUAL_DOC, gold_pass: null, ...JSON.parse(call.body || "{}"), updated_at: NOW },
    };
  }
  if (call.method === "POST" && call.path === TO_EPOCH) {
    const typed = String(JSON.parse(call.body || "{}").local_datetime ?? "");
    return typed.startsWith(TYPED)
      ? { body: { epoch: TYPED_EPOCH } }
      : {
          status: 422,
          body: { detail: { code: "invalid_local_datetime", message: "Date refusée." } },
        };
  }
  if (call.method !== "GET") {
    return undefined;
  }
  switch (call.path) {
    case MANUAL:
      return { body: MANUAL_DOC };
    case SCHEDULE:
      return {
        body: {
          tz: "Europe/Paris",
          weekly: [],
          exceptions: [],
          policy: { mode: "progress", tolerance_minutes: 0, max_logins_per_day: null },
        },
      };
    case `${VILLAGE}/state`:
      return {
        body: {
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
          builders: { value: 5, status: "confirmed", source: "manual", as_of: NOW - DAY },
          builder_base_builders: {
            value: 2,
            status: "confirmed",
            source: "manual",
            as_of: NOW - DAY,
          },
        },
      };
    case "/api/gamedata/packs":
      return { body: [] };
    default:
      return undefined;
  }
}

function installFetch(): void {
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
    const answer = reply(call);
    if (answer === undefined) {
      return json(404, { detail: { code: "not_found", message: "Introuvable." } });
    }
    return json(answer.status ?? 200, answer.body);
  };
  vi.stubGlobal("fetch", (input: unknown, init?: unknown) => router.dispatch(input, init));
}

// ----------------------------------------------------------------------------------- helpers

const BOX = "J'ai le Pass or";
const BUILDERS_CUT = "Réduction de durée des ouvriers (%)";
const LAB_CUT = "Réduction de durée du laboratoire (%)";
const END_FIELD = "Fin du Pass or";
const SAVE = "Enregistrer la saisie";
const GOLD_PASS_PERCENT = "Une réduction du Pass or est un entier de 0 à 99.";
const NOT_AN_INTEGER = "Les valeurs doivent être des nombres entiers positifs.";
const ITEM_INCOMPLETE = "Chaque objet magique a besoin d'un nom et d'une quantité.";

function textOf(node: Node): string {
  const walker = document.createTreeWalker(node, NodeFilter.SHOW_TEXT);
  const parts: string[] = [];
  for (let text = walker.nextNode(); text !== null; text = walker.nextNode()) {
    parts.push(text.textContent ?? "");
  }
  return parts.join(" ").replace(/\s+/g, " ").trim();
}

function manualSection(): HTMLElement {
  const section = document.getElementById("saisie");
  expect(section, "manual input (#saisie of /importer)").not.toBeNull();
  return section as HTMLElement;
}

function control(label: string): HTMLInputElement {
  return within(manualSection()).getByLabelText(label) as HTMLInputElement;
}

function fill(label: string, value: string): void {
  fireEvent.change(control(label), { target: { value } });
}

function puts(): Call[] {
  return calls.filter((c) => c.method === "PUT" && c.path === MANUAL);
}

function alerts(): string[] {
  return screen.queryAllByRole("alert").map((element) => textOf(element));
}

function pause(): Promise<void> {
  return new Promise((done) => setTimeout(done, 120));
}

async function shownManualInput(): Promise<void> {
  await waitFor(() => {
    expect(document.getElementById("saisie"), "manual input (#saisie)").not.toBeNull();
    expect(control("Nombre de constructeurs").value, "builders of the stored document").toBe("5");
  });
}

async function save(): Promise<void> {
  await userEvent.setup().click(within(manualSection()).getByRole("button", { name: SAVE }));
}

/** The gold pass section with the box checked and every field valid. */
async function validGoldPass(): Promise<void> {
  installFetch();
  localStorage.setItem("clashpilot.village", TAG);
  window.history.pushState({}, "", "/importer#saisie");
  render(<App />);
  await shownManualInput();
  await waitFor(() => expect(within(manualSection()).queryByLabelText(BOX)).not.toBeNull());
  const box = control(BOX);
  if (!box.checked) {
    await userEvent.setup().click(box);
  }
  await waitFor(() => {
    expect(box.checked).toBe(true);
    for (const label of [BUILDERS_CUT, LAB_CUT, END_FIELD]) {
      expect(
        within(manualSection()).queryByLabelText(label),
        `field « ${label} » of the gold pass`,
      ).not.toBeNull();
    }
  });
  fill(BUILDERS_CUT, "20");
  fill(LAB_CUT, "30");
  fill(END_FIELD, TYPED);
}

beforeEach(() => {
  localStorage.clear();
  document.documentElement.removeAttribute("lang");
  window.history.pushState({}, "", "/nowhere");
  installFetch();
});

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

// -------------------------------------------------------------- witnesses of the readers above

describe("the readers of this file see what the form already has", () => {
  it("reads an alert the form already shows, word for word", async () => {
    installFetch();
    localStorage.setItem("clashpilot.village", TAG);
    window.history.pushState({}, "", "/importer#saisie");
    render(<App />);

    await shownManualInput();
    const quantities = within(manualSection()).getAllByLabelText("Quantité") as HTMLInputElement[];
    fireEvent.change(quantities[0] as HTMLInputElement, { target: { value: "" } });
    await save();

    await waitFor(() => expect(alerts()).toContain(ITEM_INCOMPLETE));
    await pause();
    expect(puts(), "PUT behind an error the form already shows").toHaveLength(0);
  });

  it("sends the PUT of a valid gold pass", async () => {
    await validGoldPass();
    await save();

    await waitFor(() => expect(puts(), "PUT of the valid form").toHaveLength(1));
    const body = JSON.parse((puts()[0] as Call).body);
    expect(body.gold_pass).toEqual({
      builder_duration_pct: 80,
      lab_duration_pct: 70,
      end: TYPED_EPOCH,
    });
  });
});

// ------------------------------------------------------------------ the reductions of the form

describe("a Pass or reduction that is not a whole number", () => {
  const cases = [
    ["12.5 of the builders", BUILDERS_CUT, "12.5"],
    ["-5 of the laboratory", LAB_CUT, "-5"],
  ] as const;

  for (const [name, label, value] of cases) {
    it(`shows the Pass or message in an alert and sends no PUT for ${name}`, async () => {
      await validGoldPass();
      fill(label, value);
      await save();

      await waitFor(() =>
        expect(alerts(), `an alert with the Pass or message for ${name}`).toContain(
          GOLD_PASS_PERCENT,
        ),
      );
      await pause();
      expect(textOf(document.body), "the generic message").not.toContain(NOT_AN_INTEGER);
      expect(puts(), `PUT of the manual input (${name})`).toHaveLength(0);
    });
  }
});
