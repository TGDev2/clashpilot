import { useState } from "react";
import { type ApiProblem, api, settle, type WarWindow } from "../../api/client";
import { useLatestPlan } from "../../api/usePlan";
import type { PreferenceDocument } from "../../api/usePreferences";
import { useScheduleZone } from "../../api/useZone";
import { CheckboxInput, TextInput } from "../../components/forms";
import { Button, ProblemAlert, Section, Tag, TextAlert } from "../../components/ui";
import { fr } from "../../i18n/fr";
import { formatInZone } from "../../lib/format";
import { uniqueKeys } from "../../lib/keys";

const t = fr.settings.wars;

/** A local time of the schedule zone as an epoch, converted by the server (the browser never does). */
async function toEpoch(villageId: string, local: string) {
  return settle(() =>
    api().POST("/api/villages/{village_id}/schedule/to-epoch", {
      params: { path: { village_id: villageId } },
      body: { local_datetime: local },
    }),
  );
}

/**
 * The wars of the home village (E39 preferences): automatic detection through the official API,
 * the windows the latest plan detected, and the windows typed by hand. Every change saves the whole
 * preferences document at once, the other keys kept. The API token is never asked here.
 */
export function WarsPanel({
  villageId,
  document,
}: {
  villageId: string;
  document: PreferenceDocument;
}) {
  const { preferences } = document;
  const zone = useScheduleZone(villageId);
  const latest = useLatestPlan(villageId, "home");
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | undefined>();
  const [problem, setProblem] = useState<ApiProblem | undefined>();
  const manual = preferences.war_windows ?? [];
  const detected = preferences.war_auto === true ? (preferences.detected_war_windows ?? []) : [];
  const unavailable = latest.data?.warnings.includes("war_detection_unavailable") === true;
  const span = (window: WarWindow) =>
    t.span(formatInZone(window.start, zone), formatInZone(window.end, zone));

  async function save(change: (current: typeof preferences) => typeof preferences) {
    setSaved(false);
    setProblem(undefined);
    setBusy(true);
    const outcome = await document.save(change(preferences));
    setBusy(false);
    if (outcome.ok) {
      setSaved(true);
    } else {
      setProblem(outcome.problem);
    }
    return outcome.ok;
  }

  /** The manual windows without `index`; the key is left out once none is left. */
  function remove(index: number) {
    void save((current) => {
      const { war_windows: _windows, ...rest } = current;
      const kept = manual.filter((_, i) => i !== index);
      return kept.length > 0 ? { ...rest, war_windows: kept } : rest;
    });
  }

  async function add() {
    setError(undefined);
    setProblem(undefined);
    if (start.trim() === "" || end.trim() === "") {
      setError(t.needBoth);
      return;
    }
    setBusy(true);
    const from = await toEpoch(villageId, start.trim());
    const to = from.ok ? await toEpoch(villageId, end.trim()) : from;
    setBusy(false);
    if (!from.ok || !to.ok) {
      setProblem(!from.ok ? from.problem : to.ok ? undefined : to.problem);
      return;
    }
    if (to.data.epoch <= from.data.epoch) {
      setError(t.endFirst);
      return;
    }
    const window = { start: from.data.epoch, end: to.data.epoch };
    if (await save((current) => ({ ...current, war_windows: [...manual, window] }))) {
      setStart("");
      setEnd("");
    }
  }

  const detectedKeys = uniqueKeys(detected.map((w) => `${w.start}-${w.end}`));
  const manualKeys = uniqueKeys(manual.map((w) => `${w.start}-${w.end}`));

  return (
    <Section title={t.title}>
      <CheckboxInput
        label={t.auto}
        checked={preferences.war_auto === true}
        onChange={(on) => void save((current) => ({ ...current, war_auto: on }))}
        disabled={busy || document.loading}
        hint={t.autoHint}
      />
      {unavailable && <TextAlert>{t.unavailable}</TextAlert>}
      {preferences.war_auto === true && (
        <div>
          <h3 className="text-xs font-medium tracking-wide text-mist uppercase">
            {t.detectedTitle}
          </h3>{" "}
          {detected.length === 0 ? (
            <p className="mt-1 text-sm text-mist">{t.detectedNone}</p>
          ) : (
            <ul className="mt-1 space-y-1 text-sm break-words">
              {detected.map((window, index) => (
                <li key={detectedKeys[index]}>
                  {window.label} : <span className="font-mono">{span(window)}</span>
                  {window.source === "estimated" && (
                    <>
                      {" "}
                      <Tag tone="quiet">{t.estimated}</Tag>
                    </>
                  )}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}{" "}
      <div>
        <h3 className="text-xs font-medium tracking-wide text-mist uppercase">{t.manualTitle}</h3>{" "}
        {manual.length === 0 ? (
          <p className="mt-1 text-sm text-mist">{t.manualNone}</p>
        ) : (
          <ul className="mt-1 space-y-2 text-sm">
            {manual.map((window, index) => (
              <li
                key={manualKeys[index]}
                className="flex flex-wrap items-center justify-between gap-2"
              >
                <span className="font-mono break-words">{span(window)}</span>{" "}
                <Button isDisabled={busy} onPress={() => remove(index)}>
                  {t.remove}
                </Button>
              </li>
            ))}
          </ul>
        )}
      </div>{" "}
      <div className="grid items-end gap-3 sm:grid-cols-[1fr_1fr_auto]">
        <TextInput label={t.start} value={start} onChange={setStart} hint={t.localHint} />
        <TextInput label={t.end} value={end} onChange={setEnd} hint={t.localHint} />
        <Button isDisabled={busy} onPress={() => void add()}>
          {t.add}
        </Button>
      </div>
      {error !== undefined && <TextAlert>{error}</TextAlert>}
      <ProblemAlert problem={problem} />
      <p role="status" className="text-sm text-confirmed">
        {saved ? t.saved : ""}
      </p>
    </Section>
  );
}
