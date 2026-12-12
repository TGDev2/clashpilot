/**
 * T17 acceptance tests: a failed read of the saved manual input never lets a blank form replace
 * it (frozen with the exam commit).
 *
 * Guarantees:
 * - When `GET .../manual` fails (a 500 answer, or a network error), the Saisie manuelle shows an
 *   alert (`role="alert"`) « La saisie enregistrée n'a pas pu être lue. » and a button
 *   « Réessayer »; no button that saves the input is present, and no `PUT .../manual` is sent
 *   whatever the user does.
 * - A click on « Réessayer » asks `GET .../manual` again; once it succeeds the form shows the saved
 *   values and the alert is gone; saving then sends those values, changed only where the user
 *   typed.
 * - As long as the first read has not answered, the save button is disabled.
 * - When the read answers 200 with no earlier input (`updated_at: null`), the blank form can be
 *   saved as before.
 * - When the read answers 404 `village_not_found`, the form cannot be saved and the alert is shown.
 *
 * Readings fixed here:
 *
 * - The manual input is the section `#saisie` of `/importer`; every control is found inside it by
 *   its exact label or name. The alert (its text contains the sentence; it may hold the retry button) and the retry button are looked for in that section only
 *   (other reads of the page may fail on their own: the stub answers 404 to routes it does not
 *   know, as the other acceptance tests do).
 * - « the button that saves the input »: a button of the section whose name contains
 *   « enregistr » (case ignored): « Enregistrer la saisie », or « Enregistrement… » while busy.
 *   « Réessayer » is not one. « Disabled » is the `disabled` attribute or `aria-disabled="true"`.
 * - « whatever the user does »: the user presses « Réessayer » once its read failed again, presses
 *   Enter on it and submits any form of the section; none of it sends a `PUT`.
 * - The stubbed server answers `GET .../manual` as each case says: a stored document, a 500, a
 *   rejected request (network error), a 404 `village_not_found`, or an answer held back until the
 *   test releases it; it echoes a `PUT`.
 * - Texts are read on `textContent` with white space collapsed.
 */
import { fireEvent, render, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App } from "../App";

// ---------------------------------------------------------------------------------- fetch stub

type Call = { method: string; path: string; search: string; body: string };
type Reply = { status?: number; body?: unknown; network?: true };
type Handler = (call: Call) => Reply | Promise<Reply | undefined> | undefined;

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
    const reply = await handler(call);
    if (reply === undefined) {
      return json(404, { detail: { code: "not_found", message: "Introuvable." } });
    }
    if (reply.network) {
      throw new TypeError("Failed to fetch");
    }
    return json(reply.status ?? 200, reply.body);
  };
  vi.stubGlobal("fetch", (input: unknown, init?: unknown) => router.dispatch(input, init));
}

// -------------------------------------------------------------------------------------- fixtures

const TAG = "MF3Q8RT";
const VILLAGE = `/api/villages/${TAG}`;
const MANUAL = `${VILLAGE}/manual`;
const STATE_PATH = `${VILLAGE}/state`;

const NOW = Math.floor(Date.now() / 1000);
const DAY = 86_400;

/** What the server saved earlier. */
const STORED = {
  village_id: TAG,
  builders_total: 5,
  builder_base_builders: 2,
  magic_items: { book_of_building: 1 },
  events: [],
  gold_pass: null,
  source: "manual",
  updated_at: NOW - DAY,
};

/** What the server answers when nothing was ever saved. */
const NOTHING_SAVED = {
  village_id: TAG,
  builders_total: null,
  builder_base_builders: null,
  magic_items: {},
  events: [],
  gold_pass: null,
  source: "manual",
  updated_at: null,
};

const ALERT = "La saisie enregistrée n'a pas pu être lue.";
const RETRY = "Réessayer";
const SAVE = "Enregistrer la saisie";
const BUILDERS = "Nombre de constructeurs";

const FAILED: Reply = {
  status: 500,
  body: { detail: { code: "internal_error", message: "Erreur du serveur." } },
};
const UNKNOWN_VILLAGE: Reply = {
  status: 404,
  body: { detail: { code: "village_not_found", message: "Village introuvable." } },
};

/** The answer of each `GET .../manual`, in order; the last one repeats. */
type Reads = Array<Reply | Promise<Reply>>;

function world(reads: Reads): Handler {
  let read = 0;
  return (call) => {
    if (call.method === "PUT" && call.path === MANUAL) {
      return { body: { ...STORED, ...parsed(call), updated_at: NOW } };
    }
    if (call.method !== "GET") {
      return undefined;
    }
    switch (call.path) {
      case MANUAL: {
        const answer = reads[Math.min(read, reads.length - 1)];
        read += 1;
        return answer;
      }
      case STATE_PATH:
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
  };
}

function ok(body: unknown): Reply {
  return { body };
}

/** An answer held back until `release` is called. */
function held(reply: Reply): { answer: Promise<Reply>; release: () => void } {
  let release: () => void = () => undefined;
  const answer = new Promise<Reply>((resolve) => {
    release = () => resolve(reply);
  });
  return { answer, release };
}

// ----------------------------------------------------------------------------------- helpers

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

function parsed(call: Call): Record<string, unknown> {
  return (call.body === "" ? {} : JSON.parse(call.body)) as Record<string, unknown>;
}

function manualSection(): HTMLElement {
  const section = document.getElementById("saisie");
  expect(section, "manual input (#saisie of /importer)").not.toBeNull();
  return section as HTMLElement;
}

function control(label: string): HTMLInputElement {
  return within(manualSection()).getByLabelText(label) as HTMLInputElement;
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
  return new Promise((done) => setTimeout(done, 120));
}

/** The buttons of the manual input that save it. */
function saveButtons(): HTMLElement[] {
  return within(manualSection())
    .queryAllByRole("button")
    .filter((button) => /enregistr/i.test(textOf(button)));
}

function saveButton(): HTMLElement {
  const found = saveButtons();
  expect(found, `the button « ${SAVE} » in the manual input`).toHaveLength(1);
  return found[0] as HTMLElement;
}

function isDisabled(element: HTMLElement): boolean {
  return (
    (element as HTMLButtonElement).disabled || element.getAttribute("aria-disabled") === "true"
  );
}

/** The alerts of the manual input. */
function manualAlerts(): string[] {
  return within(manualSection())
    .queryAllByRole("alert")
    .map((element) => textOf(element));
}

/** The manual input showing the stored document. */
async function shownStoredDocument(): Promise<void> {
  await waitFor(() => {
    expect(
      document.getElementById("saisie"),
      "manual input (#saisie) showing the stored document",
    ).not.toBeNull();
    expect(control(BUILDERS).value, "builders of the stored document").toBe("5");
  });
}

/** The manual input told that its saved values could not be read. */
async function shownReadFailure(): Promise<void> {
  await waitFor(() => {
    expect(
      document.getElementById("saisie"),
      "manual input (#saisie) after a failed read",
    ).not.toBeNull();
    expect(
      manualAlerts().some((text) => text.includes(ALERT)),
      `an alert containing « ${ALERT} » in the manual input`,
    ).toBe(true);
  });
}

function retryButton(): HTMLElement {
  return within(manualSection()).getByRole("button", { name: RETRY });
}

async function expectNoPut(what: string): Promise<void> {
  await pause();
  expect(sent("PUT", MANUAL), `PUT of the manual input (${what})`).toHaveLength(0);
}

function getsOfManual(): number {
  return sent("GET", MANUAL).length;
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

// -------------------------------------------------------------- witnesses of the readers above

describe("the readers of this file see what the form already has", () => {
  it("finds the stored values, one save button, the PUT body and the form's own alert", async () => {
    installFetch(world([ok(STORED)]));
    open("/importer#saisie");
    render(<App />);

    await shownStoredDocument();
    expect(saveButtons(), "the save button is seen when it is there").toHaveLength(1);
    expect(saveButton().textContent).toBe(SAVE);

    const quantities = within(manualSection()).getAllByLabelText("Quantité") as HTMLInputElement[];
    fireEvent.change(quantities[0] as HTMLInputElement, { target: { value: "" } }); // a name, no quantity
    await userEvent.setup().click(saveButton());
    await waitFor(() => expect(manualAlerts().some((text) => text !== "")).toBe(true));
    await expectNoPut("an item without quantity");

    fireEvent.change(quantities[0] as HTMLInputElement, { target: { value: "1" } });
    await userEvent.setup().click(saveButton());
    const body = parsed(await request("PUT", MANUAL));
    expect(body.builders_total).toBe(5);
  });
});

// ------------------------------------------------------------------------------- a failed read

describe("a read of the saved manual input that fails", () => {
  it("shows the alert and « Réessayer », no save button, and sends no PUT (500)", async () => {
    installFetch(world([FAILED]));
    open("/importer#saisie");
    render(<App />);

    await shownReadFailure();
    expect(retryButton().textContent).toBe(RETRY);
    expect(
      saveButtons().map((b) => textOf(b)),
      "buttons that save the input",
    ).toEqual([]);

    // Whatever the user does: the read fails again, Enter on the button, a submitted form.
    await userEvent.setup().click(retryButton());
    await waitFor(() => expect(getsOfManual()).toBeGreaterThanOrEqual(2));
    await shownReadFailure();
    retryButton().focus();
    await userEvent.setup().keyboard("{Enter}");
    for (const form of Array.from(manualSection().querySelectorAll("form"))) {
      fireEvent.submit(form);
    }
    expect(
      saveButtons().map((b) => textOf(b)),
      "buttons that save the input",
    ).toEqual([]);
    await expectNoPut("the stored input could not be read");
  });

  it("does the same on a network error", async () => {
    installFetch(world([{ network: true }]));
    open("/importer#saisie");
    render(<App />);

    await shownReadFailure();
    expect(retryButton().textContent).toBe(RETRY);
    expect(
      saveButtons().map((b) => textOf(b)),
      "buttons that save the input",
    ).toEqual([]);
    for (const form of Array.from(manualSection().querySelectorAll("form"))) {
      fireEvent.submit(form);
    }
    await expectNoPut("the stored input could not be read (network error)");
  });

  it("shows the alert and no save button when the village is unknown (404 village_not_found)", async () => {
    installFetch(world([UNKNOWN_VILLAGE]));
    open("/importer#saisie");
    render(<App />);

    await shownReadFailure();
    expect(
      saveButtons().map((b) => textOf(b)),
      "buttons that save the input",
    ).toEqual([]);
    for (const form of Array.from(manualSection().querySelectorAll("form"))) {
      fireEvent.submit(form);
    }
    await expectNoPut("the village is unknown");
  });
});

// -------------------------------------------------------------------------------------- retry

describe("« Réessayer »", () => {
  it("asks the saved input again and shows it, the alert gone", async () => {
    installFetch(world([FAILED, ok(STORED)]));
    open("/importer#saisie");
    render(<App />);

    await shownReadFailure();
    const before = getsOfManual();
    await userEvent.setup().click(retryButton());
    await waitFor(() => expect(getsOfManual()).toBeGreaterThan(before));

    await shownStoredDocument();
    expect(control("Nombre de constructeurs").value).toBe("5");
    expect(control("Ouvriers de la base").value).toBe("2");
    expect((control("Nom de l'objet") as HTMLInputElement).value).toBe("book_of_building");
    await waitFor(() => expect(manualAlerts().some((text) => text.includes(ALERT))).toBe(false));
    expect(
      within(manualSection()).queryByRole("button", { name: RETRY }),
      "no retry button once the read succeeded",
    ).toBeNull();
  });

  it("then saves the saved values, changed only where the user typed", async () => {
    installFetch(world([FAILED, ok(STORED)]));
    open("/importer#saisie");
    render(<App />);

    await shownReadFailure();
    await userEvent.setup().click(retryButton());
    await shownStoredDocument();

    fireEvent.change(control(BUILDERS), { target: { value: "7" } });
    await userEvent.setup().click(saveButton());

    const body = parsed(await request("PUT", MANUAL));
    expect(body.builders_total, "typed").toBe(7);
    expect(body.builder_base_builders, "saved, not typed").toBe(2);
    expect(body.magic_items, "saved, not typed").toEqual({ book_of_building: 1 });
    expect(body.events, "saved, not typed").toEqual([]);
  });
});

// ------------------------------------------------------------------- before the first answer

describe("before the first read has answered", () => {
  it("keeps the save button disabled, then lets a blank form be saved once nothing is stored", async () => {
    const pending = held(ok(NOTHING_SAVED));
    installFetch(world([pending.answer]));
    open("/importer#saisie");
    render(<App />);

    await waitFor(() => expect(getsOfManual(), "GET .../manual").toBeGreaterThanOrEqual(1));
    await waitFor(() => expect(document.getElementById("saisie")).not.toBeNull());
    expect(isDisabled(saveButton()), "save button while the first read is pending").toBe(true);

    pending.release();
    await waitFor(() => expect(isDisabled(saveButton()), "save button once read").toBe(false));
    expect(
      manualAlerts().some((text) => text.includes(ALERT)),
      "no alert: nothing is wrong",
    ).toBe(false);

    await userEvent.setup().click(saveButton());
    const body = parsed(await request("PUT", MANUAL));
    expect(body.magic_items, "blank form").toEqual({});
    expect(body.events, "blank form").toEqual([]);
    expect(body.builders_total, "blank field = unknown").toBeNull();
  });

  it("enables the button once a stored document has answered", async () => {
    const pending = held(ok(STORED));
    installFetch(world([pending.answer]));
    open("/importer#saisie");
    render(<App />);

    await waitFor(() => expect(document.getElementById("saisie")).not.toBeNull());
    expect(isDisabled(saveButton()), "save button while the first read is pending").toBe(true);
    pending.release();
    await shownStoredDocument();
    await waitFor(() => expect(isDisabled(saveButton())).toBe(false));
  });
});
