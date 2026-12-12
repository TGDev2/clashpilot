/**
 * T16 acceptance tests: the gold pass in the Saisie manuelle (frozen with the exam commit).
 *
 * Guarantees:
 * - The Saisie manuelle holds a section « Pass or » with a checkbox « J'ai le Pass or » and the
 *   fields « Réduction de durée des ouvriers (%) », « Réduction de durée du laboratoire (%) » and
 *   « Fin du Pass or » (a text field, local time of the schedule's zone, `AAAA-MM-JJTHH:MM`). A
 *   reduction of 20 % is saved as `builder_duration_pct: 80`; the box unchecked saves `gold_pass:
 *   null`.
 * - The end typed is converted by the server: saving calls `POST .../schedule/to-epoch` with the
 *   typed text, then sends the `epoch` received as `end` in the `PUT`; the browser never converts a
 *   local time to an instant itself.
 * - A saved gold pass is read back with the box checked, the reductions shown (20 for
 *   `builder_duration_pct: 80`) and « Fin du Pass or » holding `end` written in the zone `tz` of
 *   `GET .../schedule` as `AAAA-MM-JJTHH:MM` (`Europe/Paris`, 1798758000: `2027-01-01T00:00`). A
 *   save that leaves that field alone sends the saved `end` as it is and does not call `to-epoch`.
 * - Without a saved schedule (`GET .../schedule` and `to-epoch` answer 404 `schedule_not_found`): a
 *   date typed or changed with the box checked shows the alert (`role="alert"`) « Enregistre
 *   d'abord tes horaires dans les Réglages : la date de fin du Pass or se lit dans leur fuseau. »
 *   and no `PUT` is sent; a saved gold pass is shown in UTC and sent back as it is when its date is
 *   left alone; with the box unchecked saving works without a schedule.
 * - A reduction outside 0 to 99, an empty date with the box checked, or a date `to-epoch` refuses
 *   (422) shows an error in the form and sends no `PUT`.
 *
 * Readings fixed here:
 *
 * - The manual input is the section `#saisie` of `/importer`. Every control is found by its exact
 *   label inside it; the fields are read once the box is checked (a form may show them before).
 *   The section is the heading « Pass or » (any level) of that section.
 * - The stubbed server answers `GET .../manual` with a stored document (the gold pass given by each
 *   case, or none), `GET .../schedule` with a profile of the zone of the case or 404
 *   `schedule_not_found`, `POST .../schedule/to-epoch` with the epoch the case maps the typed text
 *   to (the text as typed or with `:00` seconds; any other text 422) or 404 `schedule_not_found`
 *   without schedule, and echoes a `PUT`. Epochs of the stub are arbitrary numbers no zone
 *   arithmetic gives, so a conversion made in the browser cannot go unseen.
 * - « the reduction of 20 % »: the field holds `20`; the one of the laboratory follows the same
 *   rule (`30` is saved as `lab_duration_pct: 70`). `0` is a valid reduction (100 %).
 * - « an error in the form »: a `role="alert"` element with text, or a gold pass field marked
 *   `aria-invalid="true"`, appears after the save, with no `PUT` sent. The reader of that error is
 *   witnessed on an error the form already shows (an item without quantity).
 * - Texts are read on `textContent` with white space collapsed.
 */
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

const TAG = "GP7K2MV";
const VILLAGE = `/api/villages/${TAG}`;
const MANUAL = `${VILLAGE}/manual`;
const STATE_PATH = `${VILLAGE}/state`;
const SCHEDULE = `${VILLAGE}/schedule`;
const TO_EPOCH = `${SCHEDULE}/to-epoch`;

const NOW = Math.floor(Date.now() / 1000);
const DAY = 86_400;

/** 2026-12-31T23:00:00Z: `2027-01-01T00:00` in Paris, `2026-12-31T23:00` in UTC. */
const SAVED_END = 1_798_758_000;
const SAVED = { builder_duration_pct: 80, lab_duration_pct: 75, end: SAVED_END };

const MANUAL_DOC = {
  village_id: TAG,
  builders_total: 5,
  builder_base_builders: 2,
  magic_items: { book_of_building: 1 },
  events: [],
  source: "manual",
  updated_at: NOW - DAY,
};

const BOX = "J'ai le Pass or";
const BUILDERS_CUT = "Réduction de durée des ouvriers (%)";
const LAB_CUT = "Réduction de durée du laboratoire (%)";
const END_FIELD = "Fin du Pass or";
const SAVE = "Enregistrer la saisie";
const NEED_SCHEDULE =
  "Enregistre d'abord tes horaires dans les Réglages : la date de fin du Pass or se lit dans leur fuseau.";

/** An arbitrary instant per typed text: nothing a time zone calculation would give. */
const TYPED = "2027-02-03T04:05";
const TYPED_EPOCH = 1_900_000_123;
const OTHER_TYPED = "2027-03-04T05:06";
const OTHER_EPOCH = 1_911_111_237;
const EPOCHS: Record<string, number> = { [TYPED]: TYPED_EPOCH, [OTHER_TYPED]: OTHER_EPOCH };

type World = {
  /** The stored gold pass; undefined = the document has no such key. */
  goldPass?: Record<string, unknown> | null;
  /** The zone of the saved schedule; null = no schedule saved. */
  zone?: string | null;
};

function parsed(call: Call): Record<string, unknown> {
  return (call.body === "" ? {} : JSON.parse(call.body)) as Record<string, unknown>;
}

function notFound(code: string, message: string): Reply {
  return { status: 404, body: { detail: { code, message } } };
}

function world({ goldPass, zone = null }: World = {}): Handler {
  const stored = { ...MANUAL_DOC, ...(goldPass === undefined ? {} : { gold_pass: goldPass }) };
  return (call) => {
    if (call.method === "PUT" && call.path === MANUAL) {
      return { body: { ...MANUAL_DOC, gold_pass: null, ...parsed(call), updated_at: NOW } };
    }
    if (call.method === "POST" && call.path === TO_EPOCH) {
      if (zone === null) {
        return notFound("schedule_not_found", "Aucun horaire enregistré.");
      }
      const typed = String(parsed(call).local_datetime ?? "");
      const epoch =
        EPOCHS[typed.length === 19 && typed.endsWith(":00") ? typed.slice(0, 16) : typed];
      return epoch === undefined
        ? {
            status: 422,
            body: { detail: { code: "invalid_local_datetime", message: "Date refusée." } },
          }
        : { body: { epoch } };
    }
    if (call.method !== "GET") {
      return undefined;
    }
    switch (call.path) {
      case MANUAL:
        return { body: stored };
      case SCHEDULE:
        return zone === null
          ? notFound("schedule_not_found", "Aucun horaire enregistré.")
          : {
              body: {
                tz: zone,
                weekly: [],
                exceptions: [],
                policy: { mode: "progress", tolerance_minutes: 0, max_logins_per_day: null },
              },
            };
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

function callIndex(method: string, path: string): number {
  return calls.findIndex((c) => c.method === method && c.path === path);
}

/** Lets the requests still in flight answer and the page render them. */
function pause(): Promise<void> {
  return new Promise((done) => setTimeout(done, 120));
}

/** The manual input showing the stored document. */
async function shownManualInput(): Promise<void> {
  await waitFor(() => {
    expect(
      document.getElementById("saisie"),
      "manual input (#saisie) showing the stored document",
    ).not.toBeNull();
    expect(control("Nombre de constructeurs").value, "builders of the stored document").toBe("5");
  });
}

/** The manual input, with the gold pass section drawn (its heading) and its box found. */
async function shownGoldPass(): Promise<void> {
  await shownManualInput();
  await waitFor(() => {
    expect(
      within(manualSection()).queryByRole("heading", { name: "Pass or" }),
      "section « Pass or » (a heading of that name) in the manual input",
    ).not.toBeNull();
    expect(
      within(manualSection()).queryByLabelText(BOX),
      `checkbox « ${BOX} » in the manual input`,
    ).not.toBeNull();
  });
}

function box(): HTMLInputElement {
  const found = control(BOX);
  expect(found.type, "the gold pass box is a checkbox").toBe("checkbox");
  return found;
}

/** Checks the box (when it is not) and waits for the three fields. */
async function checkBox(): Promise<void> {
  if (!box().checked) {
    await userEvent.setup().click(box());
  }
  await waitFor(() => {
    expect(box().checked).toBe(true);
    for (const label of [BUILDERS_CUT, LAB_CUT, END_FIELD]) {
      expect(
        within(manualSection()).queryByLabelText(label),
        `field « ${label} » of the gold pass`,
      ).not.toBeNull();
    }
  });
}

function fill(label: string, value: string): void {
  fireEvent.change(control(label), { target: { value } });
}

async function save(): Promise<void> {
  await userEvent.setup().click(within(manualSection()).getByRole("button", { name: SAVE }));
}

function alerts(): string[] {
  return screen.queryAllByRole("alert").map((element) => textOf(element));
}

/** An error of the form: an alert with text, or a gold pass field marked invalid. */
function formError(): string | undefined {
  const text = alerts().find((message) => message !== "");
  if (text !== undefined) {
    return text;
  }
  const invalid = [BUILDERS_CUT, LAB_CUT, END_FIELD].find(
    (label) =>
      within(manualSection()).queryByLabelText(label)?.getAttribute("aria-invalid") === "true",
  );
  return invalid === undefined ? undefined : `${invalid} marked invalid`;
}

async function shownError(what: string): Promise<void> {
  await waitFor(() => expect(formError(), `an error shown for ${what}`).toBeDefined());
}

async function expectNoPut(what: string): Promise<void> {
  await pause();
  expect(sent("PUT", MANUAL), `PUT of the manual input (${what})`).toHaveLength(0);
}

async function goldPassSent(): Promise<unknown> {
  const body = parsed(await request("PUT", MANUAL));
  expect(body, "body of the PUT").toHaveProperty("gold_pass");
  return body.gold_pass;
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
  it("finds a labelled control, the save button and the PUT body of the present form", async () => {
    installFetch(world());
    open("/importer#saisie");
    render(<App />);

    await shownManualInput();
    expect(control("Nombre de constructeurs").value).toBe("5");
    await save();
    const body = parsed(await request("PUT", MANUAL));
    expect(body.builders_total).toBe(5);
  });

  it("reads an error the form already shows, and no PUT behind it", async () => {
    installFetch(world());
    open("/importer#saisie");
    render(<App />);

    await shownManualInput();
    const quantities = within(manualSection()).getAllByLabelText("Quantité") as HTMLInputElement[];
    fireEvent.change(quantities[0] as HTMLInputElement, { target: { value: "" } }); // a name, no quantity
    await save();
    await shownError("an item without quantity");
    await expectNoPut("an item without quantity");
  });
});

// ------------------------------------------------------------------------------------- the form

describe("Pass or in the Saisie manuelle", () => {
  it("shows the section, the box and, once checked, the three fields", async () => {
    installFetch(world({ zone: "Europe/Paris" }));
    open("/importer#saisie");
    render(<App />);

    await shownGoldPass();
    expect(box().checked, "no gold pass saved").toBe(false);
    await checkBox();
    expect(control(END_FIELD).type, "the end is a text field").toBe("text");
  });

  it("saves the reductions as percentages and the end converted by the server", async () => {
    installFetch(world({ zone: "America/Sao_Paulo" }));
    open("/importer#saisie");
    render(<App />);

    await shownGoldPass();
    await checkBox();
    fill(BUILDERS_CUT, "20");
    fill(LAB_CUT, "30");
    fill(END_FIELD, TYPED);
    await save();

    const put = await request("PUT", MANUAL);
    expect(parsed(put).gold_pass).toEqual({
      builder_duration_pct: 80,
      lab_duration_pct: 70,
      end: TYPED_EPOCH,
    });
    const conversions = sent("POST", TO_EPOCH);
    expect(conversions, "one conversion of the typed end").toHaveLength(1);
    expect(parsed(conversions[0] as Call).local_datetime).toBe(TYPED);
    expect(callIndex("POST", TO_EPOCH), "to-epoch before the PUT").toBeLessThan(
      callIndex("PUT", MANUAL),
    );
  });

  it("accepts no reduction at all: 0 % is 100 % of the duration", async () => {
    installFetch(world({ zone: "America/Sao_Paulo" }));
    open("/importer#saisie");
    render(<App />);

    await shownGoldPass();
    await checkBox();
    fill(BUILDERS_CUT, "0");
    fill(LAB_CUT, "99");
    fill(END_FIELD, TYPED);
    await save();

    expect(await goldPassSent()).toEqual({
      builder_duration_pct: 100,
      lab_duration_pct: 1,
      end: TYPED_EPOCH,
    });
  });

  for (const [name, stored] of [
    ["no gold pass saved", undefined],
    ["a gold pass saved", SAVED],
    ["a saved gold pass read as null", null],
  ] as const) {
    it(`sends gold_pass null with the box unchecked, without any schedule (${name})`, async () => {
      installFetch(world({ goldPass: stored, zone: null }));
      open("/importer#saisie");
      render(<App />);

      await shownGoldPass();
      if (stored !== undefined && stored !== null) {
        await waitFor(() => expect(box().checked, "the saved gold pass is read").toBe(true));
        await userEvent.setup().click(box());
      }
      expect(box().checked).toBe(false);
      await save();

      expect(await goldPassSent()).toBeNull();
      expect(sent("POST", TO_EPOCH), "no conversion without a gold pass").toHaveLength(0);
    });
  }
});

describe("Pass or read back from the server", () => {
  it("checks the box, shows 100 minus the percentages and the end in Paris", async () => {
    installFetch(world({ goldPass: SAVED, zone: "Europe/Paris" }));
    open("/importer#saisie");
    render(<App />);

    await shownGoldPass();
    await waitFor(() => {
      expect(box().checked, "box of the saved gold pass").toBe(true);
      expect(control(BUILDERS_CUT).value).toBe("20");
      expect(control(LAB_CUT).value).toBe("25");
      expect(control(END_FIELD).value).toBe("2027-01-01T00:00");
    });
  });

  it("writes the end in the zone of the schedule, whatever the zone of the browser", async () => {
    installFetch(world({ goldPass: SAVED, zone: "America/Sao_Paulo" }));
    open("/importer#saisie");
    render(<App />);

    await shownGoldPass();
    await waitFor(() => expect(control(END_FIELD).value).toBe("2026-12-31T20:00"));
  });

  it("sends the saved end as it is when the date is left alone, with no conversion", async () => {
    installFetch(world({ goldPass: SAVED, zone: "Europe/Paris" }));
    open("/importer#saisie");
    render(<App />);

    await shownGoldPass();
    await waitFor(() => expect(control(END_FIELD).value).toBe("2027-01-01T00:00"));
    fill(BUILDERS_CUT, "30");
    await save();

    expect(await goldPassSent()).toEqual({ ...SAVED, builder_duration_pct: 70 });
    expect(sent("POST", TO_EPOCH), "no conversion of an untouched date").toHaveLength(0);
  });

  it("converts the date again once it is changed", async () => {
    installFetch(world({ goldPass: SAVED, zone: "Europe/Paris" }));
    open("/importer#saisie");
    render(<App />);

    await shownGoldPass();
    await waitFor(() => expect(control(END_FIELD).value).toBe("2027-01-01T00:00"));
    fill(END_FIELD, OTHER_TYPED);
    await save();

    expect(await goldPassSent()).toEqual({ ...SAVED, end: OTHER_EPOCH });
    const conversions = sent("POST", TO_EPOCH);
    expect(conversions).toHaveLength(1);
    expect(parsed(conversions[0] as Call).local_datetime).toBe(OTHER_TYPED);
  });
});

describe("Pass or without a saved schedule", () => {
  it("asks for the schedule first when a date is typed, and sends no PUT", async () => {
    installFetch(world({ zone: null }));
    open("/importer#saisie");
    render(<App />);

    await shownGoldPass();
    await checkBox();
    fill(BUILDERS_CUT, "20");
    fill(LAB_CUT, "0");
    fill(END_FIELD, TYPED);
    await save();

    await waitFor(() => expect(alerts(), "alert asking for the schedule").toContain(NEED_SCHEDULE));
    await expectNoPut("a date typed without schedule");
  });

  it("shows a saved gold pass in UTC and sends it back when the date is left alone", async () => {
    installFetch(world({ goldPass: SAVED, zone: null }));
    open("/importer#saisie");
    render(<App />);

    await shownGoldPass();
    await waitFor(() => {
      expect(box().checked, "box of the saved gold pass").toBe(true);
      expect(control(END_FIELD).value).toBe("2026-12-31T23:00");
      expect(control(BUILDERS_CUT).value).toBe("20");
    });
    await save();

    expect(await goldPassSent()).toEqual(SAVED);
    expect(sent("POST", TO_EPOCH), "no conversion of an untouched date").toHaveLength(0);
    expect(alerts(), "no alert for an untouched date").not.toContain(NEED_SCHEDULE);
  });

  it("asks for the schedule first when the saved date is changed, and sends no PUT", async () => {
    installFetch(world({ goldPass: SAVED, zone: null }));
    open("/importer#saisie");
    render(<App />);

    await shownGoldPass();
    await waitFor(() => expect(control(END_FIELD).value).toBe("2026-12-31T23:00"));
    fill(END_FIELD, OTHER_TYPED);
    await save();

    await waitFor(() => expect(alerts(), "alert asking for the schedule").toContain(NEED_SCHEDULE));
    await expectNoPut("a saved date changed without schedule");
  });
});

describe("Pass or refused before any PUT", () => {
  const invalid = [
    ["a builder reduction of 100", BUILDERS_CUT, "100"],
    ["a laboratory reduction of 100", LAB_CUT, "100"],
    ["a builder reduction of 150", BUILDERS_CUT, "150"],
    ["a negative laboratory reduction", LAB_CUT, "-5"],
  ] as const;

  for (const [name, label, value] of invalid) {
    it(`shows an error and sends no PUT for ${name}`, async () => {
      installFetch(world({ zone: "Europe/Paris" }));
      open("/importer#saisie");
      render(<App />);

      await shownGoldPass();
      await checkBox();
      fill(BUILDERS_CUT, "20");
      fill(LAB_CUT, "20");
      fill(END_FIELD, TYPED);
      fill(label, value);
      await save();

      await shownError(name);
      await expectNoPut(name);
    });
  }

  it("shows an error and sends no PUT for an empty date with the box checked", async () => {
    installFetch(world({ zone: "Europe/Paris" }));
    open("/importer#saisie");
    render(<App />);

    await shownGoldPass();
    await checkBox();
    fill(BUILDERS_CUT, "20");
    fill(LAB_CUT, "20");
    fill(END_FIELD, "");
    await save();

    await shownError("an empty date");
    await expectNoPut("an empty date");
  });

  it("shows an error and sends no PUT for a date the server refuses", async () => {
    installFetch(world({ zone: "Europe/Paris" }));
    open("/importer#saisie");
    render(<App />);

    await shownGoldPass();
    await checkBox();
    fill(BUILDERS_CUT, "20");
    fill(LAB_CUT, "20");
    fill(END_FIELD, "2027-13-45T99:99");
    await save();

    await shownError("a date to-epoch refuses");
    await expectNoPut("a date to-epoch refuses");
  });
});
