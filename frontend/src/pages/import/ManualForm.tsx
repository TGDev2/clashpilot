import { useEffect, useRef, useState } from "react";
import {
  type ApiProblem,
  api,
  type Base,
  type ManualBody,
  type ManualOut,
  manualBody,
  settle,
} from "../../api/client";
import { useApi } from "../../api/useApi";
import { useScheduleZone } from "../../api/useZone";
import { CheckboxInput, TextInput } from "../../components/forms";
import { Button, inputClass, ProblemAlert, Section, TextAlert } from "../../components/ui";
import { fr, frBuilder } from "../../i18n/fr";
import { formatDate, formatNumber } from "../../lib/format";
import { localDateTimeValue } from "../../lib/time";

type ItemDraft = { id: number; name: string; quantity: string };
type EventDraft = {
  id: number;
  label: string;
  lane: string;
  start: string;
  end: string;
  durationCut: string;
  /** As saved or chosen; absent = never said, the server default (home). */
  base?: Base;
};
const EVENT_LANES = ["builder", "lab", "pet_house", "blacksmith"] as const;

type GoldPassDraft = {
  on: boolean;
  /** Reductions in percent, as typed: the server stores the percentage left, 100 minus them. */
  builderCut: string;
  labCut: string;
  /** The end as typed; undefined = not touched since the saved one was read. */
  end: string | undefined;
  /** The `end` of the saved gold pass: sent as it is while the field is left alone. */
  savedEnd: number | undefined;
};

type Draft = {
  builders: string;
  builderBaseBuilders: string;
  items: ItemDraft[];
  events: EventDraft[];
  goldPass: GoldPassDraft;
};

let nextItemId = 1;
function blankItem(): ItemDraft {
  return { id: nextItemId++, name: "", quantity: "" };
}

function blankEvent(): EventDraft {
  return {
    id: nextItemId++,
    label: "",
    lane: "builder",
    start: "",
    end: "",
    durationCut: "",
  };
}

/** `datetime-local` text of an epoch, in the browser's time zone. */
function localInput(epoch: number): string {
  const date = new Date(epoch * 1000);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

function blankDraft(): Draft {
  return {
    builders: "",
    builderBaseBuilders: "",
    items: [blankItem()],
    events: [],
    goldPass: { on: false, builderCut: "", labCut: "", end: "", savedEnd: undefined },
  };
}

/** The saved gold pass, when the document holds a whole one (an empty object is none). */
function savedGoldPass(saved: ManualOut): GoldPassDraft | undefined {
  const stored: Record<string, unknown> | null | undefined = saved.gold_pass;
  const { builder_duration_pct: builder, lab_duration_pct: lab, end } = stored ?? {};
  if (typeof builder !== "number" || typeof lab !== "number" || typeof end !== "number") {
    return undefined;
  }
  return {
    on: true,
    builderCut: String(100 - builder),
    labCut: String(100 - lab),
    end: undefined,
    savedEnd: end,
  };
}

/** The form as it was last saved: the server's values, never a default. */
function draftOf(saved: ManualOut): Draft {
  const draft = blankDraft();
  draft.builders = saved.builders_total === null ? "" : String(saved.builders_total);
  draft.builderBaseBuilders = String(saved.builder_base_builders ?? "");
  const items = Object.entries(saved.magic_items).map(([name, quantity]) => ({
    id: nextItemId++,
    name,
    quantity: String(quantity),
  }));
  draft.items = items.length > 0 ? items : [blankItem()];
  draft.events = saved.events.map((event) => ({
    id: nextItemId++,
    label: String(event.label),
    lane: String(event.lane),
    start: localInput(Number(event.start)),
    end: localInput(Number(event.end)),
    durationCut: String(100 - Number(event.duration_pct)),
    ...(event.base === "home" || event.base === "builder" ? { base: event.base as Base } : {}),
  }));
  draft.goldPass = savedGoldPass(saved) ?? draft.goldPass;
  return draft;
}

const INTEGER = /^\d+$/;

class DraftError extends Error {}

function count(text: string): number | null {
  const trimmed = text.trim();
  if (trimmed === "") {
    return null;
  }
  if (!INTEGER.test(trimmed)) {
    throw new DraftError(fr.manual.notAnInteger);
  }
  return Number(trimmed);
}

/** A gold pass reduction, 0 to 99 percent. */
function reduction(text: string): number {
  const trimmed = text.trim();
  const value = INTEGER.test(trimmed) ? Number(trimmed) : null;
  if (value === null || value > 99) {
    throw new DraftError(fr.manual.goldPassPercent);
  }
  return value;
}

/** A local time of the schedule zone as an epoch, converted by the server (the browser never does). */
async function toEpoch(villageId: string, local: string) {
  return settle(() =>
    api().POST("/api/villages/{village_id}/schedule/to-epoch", {
      params: { path: { village_id: villageId } },
      body: { local_datetime: local },
    }),
  );
}

/** Build the request body. A blank field is left out: absent means unknown, never 0. */
function bodyOf(draft: Draft) {
  const magicItems: Record<string, number> = {};
  for (const item of draft.items) {
    const name = item.name.trim();
    const quantity = count(item.quantity);
    if (name === "" && quantity === null) {
      continue;
    }
    if (name === "" || quantity === null) {
      throw new DraftError(fr.manual.itemIncomplete);
    }
    magicItems[name] = quantity;
  }
  const events = draft.events.map((event) => {
    const start = Date.parse(event.start) / 1000;
    const end = Date.parse(event.end) / 1000;
    const durationCut = count(event.durationCut) ?? 0;
    if (event.label.trim() === "" || Number.isNaN(start) || Number.isNaN(end) || end <= start) {
      throw new DraftError(fr.manual.eventIncomplete);
    }
    if (durationCut > 100) {
      throw new DraftError(fr.manual.eventPercent);
    }
    return {
      label: event.label.trim(),
      lane: event.lane,
      start,
      end,
      duration_pct: 100 - durationCut,
      ...(event.base !== undefined ? { base: event.base } : {}),
    };
  });
  const builderBaseBuilders = count(draft.builderBaseBuilders);
  return {
    builders_total: count(draft.builders),
    ...(builderBaseBuilders === null ? {} : { builder_base_builders: builderBaseBuilders }),
    magic_items: magicItems,
    events,
  };
}

function NumberField({
  label,
  value,
  onChange,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
}) {
  return (
    <label className="block space-y-1">
      <span className="block text-xs text-mist">{label}</span>
      <input
        type="number"
        inputMode="numeric"
        min={0}
        step={1}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        className={inputClass}
      />
    </label>
  );
}

function Saved({ saved }: { saved: ManualOut }) {
  return (
    <div className="space-y-3 rounded-lg border border-line bg-ink p-4">
      <h3 className="font-display text-lg">{fr.manual.savedTitle}</h3>
      <ul>
        {saved.builders_total !== null && (
          <li className="flex flex-wrap items-center gap-x-3 py-1">
            <span className="w-40">{fr.dashboard.builders}</span>
            <span className="font-mono tabular-nums">{formatNumber(saved.builders_total)}</span>
          </li>
        )}
        {typeof saved.builder_base_builders === "number" && (
          <li className="flex flex-wrap items-center gap-x-3 py-1">
            <span className="w-40">{fr.manual.builderBaseBuilders}</span>{" "}
            <span className="font-mono tabular-nums">
              {formatNumber(saved.builder_base_builders)}
            </span>
          </li>
        )}
        {Object.entries(saved.magic_items).map(([name, quantity]) => (
          <li key={`item-${name}`} className="flex flex-wrap items-center gap-x-3 py-1">
            <span className="w-40 font-mono text-sm">{name}</span>
            <span className="font-mono tabular-nums">{formatNumber(quantity)}</span>
          </li>
        ))}
      </ul>
      {saved.updated_at !== null && (
        <p className="text-xs text-mist">{fr.manual.savedAt(formatDate(saved.updated_at))}</p>
      )}
    </div>
  );
}

/** What the export cannot say: the builders of both villages, magic items and game events. */
export function ManualForm({ villageId }: { villageId: string | null }) {
  const [draft, setDraft] = useState<Draft>(blankDraft);
  const [saved, setSaved] = useState<ManualOut | undefined>();
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<ApiProblem | undefined>();
  const [localError, setLocalError] = useState<string | undefined>();
  const touched = useRef(false);
  // The zone is only read once a gold pass is to be shown or typed.
  const zone = useScheduleZone(draft.goldPass.on ? villageId : null);

  const stored = useApi(
    () =>
      settle(() =>
        api().GET("/api/villages/{village_id}/manual", {
          params: { path: { village_id: villageId ?? "" } },
        }),
      ),
    villageId,
  );

  // Three states: reading (nothing to save yet), read failed (the saved input is unknown, so
  // saving would replace it with a blank one) and read (the form below).
  const readFailed =
    villageId !== null && stored.data === undefined && stored.problem !== undefined;
  const reading = villageId !== null && stored.data === undefined && !readFailed;

  // Show what is already saved, unless the player has started typing.
  useEffect(() => {
    const data = stored.data;
    if (data === undefined || data.updated_at === null) {
      return;
    }
    setSaved(data);
    if (!touched.current) {
      setDraft(draftOf(data));
    }
  }, [stored.data]);

  function edit(change: (current: Draft) => Draft) {
    touched.current = true;
    setDraft(change);
  }

  function editGoldPass(patch: Partial<GoldPassDraft>) {
    edit((d) => ({ ...d, goldPass: { ...d.goldPass, ...patch } }));
  }

  const { goldPass } = draft;
  /** The saved end written in the zone of the schedule, as the field first shows it. */
  const readEnd =
    goldPass.savedEnd === undefined ? "" : localDateTimeValue(goldPass.savedEnd, zone);
  const endText = goldPass.end ?? readEnd;

  /** The gold pass of the body: null unchecked, else the percentages left and the end instant. */
  async function goldPassOf(
    current: string,
  ): Promise<
    | { ok: true; value: NonNullable<ManualBody["gold_pass"]> | null }
    | { ok: false; error?: string; problem?: ApiProblem }
  > {
    if (!goldPass.on) {
      return { ok: true, value: null };
    }
    let builder: number;
    let lab: number;
    try {
      builder = reduction(goldPass.builderCut);
      lab = reduction(goldPass.labCut);
    } catch (error) {
      if (error instanceof DraftError) {
        return { ok: false, error: error.message };
      }
      throw error;
    }
    const typed = endText.trim();
    if (typed === "") {
      return { ok: false, error: fr.manual.goldPassEndRequired };
    }
    let end = goldPass.savedEnd;
    if (end === undefined || typed !== readEnd) {
      const converted = await toEpoch(current, typed);
      if (!converted.ok) {
        return converted.problem.code === "schedule_not_found"
          ? { ok: false, error: fr.manual.goldPassNeedSchedule }
          : { ok: false, problem: converted.problem };
      }
      end = converted.data.epoch;
    }
    return {
      ok: true,
      value: { builder_duration_pct: 100 - builder, lab_duration_pct: 100 - lab, end },
    };
  }

  async function submit() {
    if (villageId === null) {
      return;
    }
    setProblem(undefined);
    setLocalError(undefined);
    let body: ReturnType<typeof bodyOf>;
    try {
      body = bodyOf(draft);
    } catch (error) {
      if (error instanceof DraftError) {
        setLocalError(error.message);
        return;
      }
      throw error;
    }
    setBusy(true);
    const gold = await goldPassOf(villageId);
    if (!gold.ok) {
      setBusy(false);
      setLocalError(gold.error);
      setProblem(gold.problem);
      return;
    }
    const outcome = await settle(() =>
      api().PUT("/api/villages/{village_id}/manual", {
        params: { path: { village_id: villageId } },
        body: manualBody({ ...body, gold_pass: gold.value }),
      }),
    );
    setBusy(false);
    if (outcome.ok) {
      setSaved(outcome.data);
    } else {
      setProblem(outcome.problem);
    }
  }

  return (
    <Section id="saisie" title={fr.manual.title}>
      <p className="text-sm text-mist">{fr.manual.hint}</p>
      {villageId === null && <p className="text-sm text-mist">{fr.manual.needVillage}</p>}
      {readFailed && (
        <TextAlert>
          <p>{fr.manual.readFailed}</p>
          <div className="mt-2">
            <Button onPress={stored.reload} isDisabled={stored.loading}>
              {fr.manual.retry}
            </Button>
          </div>
        </TextAlert>
      )}
      {!readFailed && (
        <form
          noValidate
          className="space-y-6"
          onSubmit={(event) => {
            event.preventDefault();
            void submit();
          }}
        >
          <div className="grid max-w-lg gap-4 sm:grid-cols-2">
            <NumberField
              label={fr.manual.builders}
              value={draft.builders}
              onChange={(value) => edit((d) => ({ ...d, builders: value }))}
            />
            <NumberField
              label={fr.manual.builderBaseBuilders}
              value={draft.builderBaseBuilders}
              onChange={(value) => edit((d) => ({ ...d, builderBaseBuilders: value }))}
            />
          </div>

          <div className="space-y-3">
            <h3 className="text-sm font-medium">{fr.manual.magicItems}</h3>
            {draft.items.map((item) => (
              <div key={item.id} className="grid max-w-lg grid-cols-[2fr_1fr] gap-2">
                <label className="block space-y-1">
                  <span className="block text-xs text-mist">{fr.manual.itemName}</span>
                  <input
                    type="text"
                    value={item.name}
                    onChange={(event) =>
                      edit((d) => ({
                        ...d,
                        items: d.items.map((i) =>
                          i.id === item.id ? { ...i, name: event.target.value } : i,
                        ),
                      }))
                    }
                    className={inputClass}
                  />
                </label>
                <NumberField
                  label={fr.manual.quantity}
                  value={item.quantity}
                  onChange={(value) =>
                    edit((d) => ({
                      ...d,
                      items: d.items.map((i) => (i.id === item.id ? { ...i, quantity: value } : i)),
                    }))
                  }
                />
              </div>
            ))}
            <Button onPress={() => edit((d) => ({ ...d, items: [...d.items, blankItem()] }))}>
              {fr.manual.addItem}
            </Button>
          </div>

          <div className="space-y-3">
            <h3 className="text-sm font-medium">{fr.manual.eventsTitle}</h3>
            <p className="text-xs text-mist">{fr.manual.eventsHint}</p>
            {draft.events.map((event) => {
              const change = (patch: Partial<EventDraft>) =>
                edit((d) => ({
                  ...d,
                  events: d.events.map((e) => (e.id === event.id ? { ...e, ...patch } : e)),
                }));
              return (
                <div
                  key={event.id}
                  className="grid gap-2 rounded-lg border border-line/70 p-3 sm:grid-cols-3"
                >
                  <label className="block space-y-1">
                    <span className="block text-xs text-mist">{fr.manual.eventLabel}</span>
                    <input
                      type="text"
                      value={event.label}
                      onChange={(e) => change({ label: e.target.value })}
                      className={inputClass}
                    />
                  </label>
                  <label className="block space-y-1">
                    <span className="block text-xs text-mist">{fr.manual.eventVillage}</span>
                    <select
                      value={event.base ?? "home"}
                      onChange={(e) => change({ base: e.target.value as Base })}
                      className={inputClass}
                    >
                      <option value="home">{fr.village.home}</option>
                      <option value="builder">{fr.village.builder}</option>
                    </select>
                  </label>
                  <label className="block space-y-1">
                    <span className="block text-xs text-mist">{fr.manual.eventLane}</span>
                    <select
                      value={event.lane}
                      onChange={(e) => change({ lane: e.target.value })}
                      className={inputClass}
                    >
                      {EVENT_LANES.map((lane) => (
                        <option key={lane} value={lane}>
                          {(event.base === "builder" ? frBuilder : fr).manual.lanes[lane]}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="block space-y-1">
                    <span className="block text-xs text-mist">{fr.manual.eventStart}</span>
                    <input
                      type="datetime-local"
                      value={event.start}
                      onChange={(e) => change({ start: e.target.value })}
                      className={inputClass}
                    />
                  </label>
                  <label className="block space-y-1">
                    <span className="block text-xs text-mist">{fr.manual.eventEnd}</span>
                    <input
                      type="datetime-local"
                      value={event.end}
                      onChange={(e) => change({ end: e.target.value })}
                      className={inputClass}
                    />
                  </label>
                  <NumberField
                    label={fr.manual.eventDurationCut}
                    value={event.durationCut}
                    onChange={(value) => change({ durationCut: value })}
                  />
                  <Button
                    onPress={() =>
                      edit((d) => ({ ...d, events: d.events.filter((e) => e.id !== event.id) }))
                    }
                  >
                    {fr.manual.removeEvent}
                  </Button>
                </div>
              );
            })}
            <Button onPress={() => edit((d) => ({ ...d, events: [...d.events, blankEvent()] }))}>
              {fr.manual.addEvent}
            </Button>
          </div>

          <div className="space-y-3">
            <h3 className="text-sm font-medium">{fr.manual.goldPassTitle}</h3>
            <p className="text-xs text-mist">{fr.manual.goldPassHint}</p>
            <CheckboxInput
              label={fr.manual.goldPassOwned}
              checked={goldPass.on}
              onChange={(on) => editGoldPass({ on })}
            />
            <div className="grid max-w-lg gap-4 sm:grid-cols-2">
              <TextInput
                type="number"
                min={0}
                disabled={!goldPass.on}
                label={fr.manual.goldPassBuilders}
                value={goldPass.builderCut}
                onChange={(builderCut) => editGoldPass({ builderCut })}
              />
              <TextInput
                type="number"
                min={0}
                disabled={!goldPass.on}
                label={fr.manual.goldPassLab}
                value={goldPass.labCut}
                onChange={(labCut) => editGoldPass({ labCut })}
              />
              <TextInput
                disabled={!goldPass.on}
                label={fr.manual.goldPassEnd}
                value={endText}
                onChange={(end) => editGoldPass({ end })}
                hint={fr.manual.goldPassEndHint}
              />
            </div>
          </div>

          <Button type="submit" isDisabled={villageId === null || reading || busy}>
            {busy ? fr.manual.saving : fr.manual.submit}
          </Button>
        </form>
      )}
      {localError && <TextAlert>{localError}</TextAlert>}
      <ProblemAlert problem={problem} />
      {saved && <Saved saved={saved} />}
    </Section>
  );
}
