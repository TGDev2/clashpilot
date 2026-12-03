import { useEffect, useRef, useState } from "react";
import { Link } from "react-aria-components";
import {
  type ApiProblem,
  api,
  baseParams,
  type PlanBody,
  type Preferences,
  planBody,
  settle,
} from "../api/client";
import { useApi } from "../api/useApi";
import { savePreferences, usePreferences } from "../api/usePreferences";
import { CheckboxInput, TextInput } from "../components/forms";
import { ProblemNotice } from "../components/ProblemNotice";
import { Button, PageTitle, Section, TextAlert } from "../components/ui";
import { fr } from "../i18n/fr";
import { useLabels, useVillage } from "../state/village";
import { Troops } from "./strategy/Troops";

const CUSTOM_GOAL = "custom_goal";

/** Unit ids separated by commas or spaces; `undefined` when a token is not a whole number. */
function parseComposition(text: string): number[] | undefined {
  const tokens = text.split(/[\s,;]+/).filter((token) => token !== "");
  const ids = tokens.map((token) => (/^\d+$/.test(token) ? Number(token) : Number.NaN));
  return ids.every(Number.isSafeInteger) ? ids : undefined;
}

function positiveInteger(text: string): number | undefined {
  return /^\d+$/.test(text.trim()) && Number(text) >= 1 ? Number(text) : undefined;
}

/** Choose a progression strategy, a composition and, for `custom_goal`, a goal; compute the plan. */
export function Strategy() {
  const { villageId, base } = useVillage();
  const t = useLabels();
  const strategies = useApi(() => settle(() => api().GET("/api/meta/strategies")), "strategies");
  const [chosen, setChosen] = useState<string | undefined>();
  const [composition, setComposition] = useState("");
  const [goalId, setGoalId] = useState("");
  const [goalLevel, setGoalLevel] = useState("");
  const [criticalPath, setCriticalPath] = useState(false);
  const [skipLab, setSkipLab] = useState(false);
  const [compositionFirst, setCompositionFirst] = useState(false);
  // The composition can only come first once it names at least one unit.
  const hasUnits = (parseComposition(composition)?.length ?? 0) > 0;
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const [notSaved, setNotSaved] = useState(false);
  const [localError, setLocalError] = useState<string | undefined>();
  const [problem, setProblem] = useState<ApiProblem | undefined>();
  const stored = usePreferences(villageId, base);
  // What this page last saved, over what was read.
  const [savedPreferences, setSavedPreferences] = useState<Preferences | undefined>();
  const preferences = savedPreferences ?? stored.data ?? {};
  const touched = useRef(false);

  /** A change made by the player: the stored preferences no longer fill the page. */
  function edit<T>(set: (value: T) => void): (value: T) => void {
    return (value) => {
      touched.current = true;
      set(value);
    };
  }

  // Fill the page once with the stored preferences, unless the player has started choosing.
  useEffect(() => {
    const data = stored.data;
    if (data === undefined || touched.current) {
      return;
    }
    setChosen(data.strategy ?? undefined);
    setComposition((data.composition ?? []).join(", "));
    setCriticalPath(data.critical_path === true);
    setSkipLab((data.town_hall_skip_lanes ?? []).includes("lab"));
    setCompositionFirst(data.composition_first === true);
  }, [stored.data]);

  /**
   * The page's choices as preferences: the stored farm mode, war settings and other skipped lanes
   * are kept.
   */
  function preferencesOf(units: number[]): Preferences {
    const next: Preferences = {};
    if (preferences.farm_mode !== undefined) {
      next.farm_mode = preferences.farm_mode;
    }
    if (preferences.war_auto !== undefined) {
      next.war_auto = preferences.war_auto;
    }
    if (preferences.war_windows !== undefined) {
      next.war_windows = preferences.war_windows;
    }
    if (chosen !== undefined) {
      next.strategy = chosen;
    }
    if (units.length > 0) {
      next.composition = units;
    }
    if (criticalPath) {
      next.critical_path = true;
    }
    const lanes = (preferences.town_hall_skip_lanes ?? []).filter((lane) => lane !== "lab");
    if (skipLab) {
      lanes.push("lab");
    }
    if (lanes.length > 0) {
      next.town_hall_skip_lanes = lanes;
    }
    if (compositionFirst && units.length > 0) {
      next.composition_first = true;
    }
    return next;
  }

  async function compute() {
    if (villageId === null) {
      return;
    }
    setDone(false);
    setNotSaved(false);
    setProblem(undefined);
    setLocalError(undefined);
    // An option left unchecked sends no key: the server's default applies.
    const body: PlanBody = baseParams(base);
    if (chosen !== undefined) {
      body.strategy = chosen;
    }
    const units = parseComposition(composition);
    if (units === undefined) {
      setLocalError(fr.strategy.invalidComposition);
      return;
    }
    if (units.length > 0) {
      body.composition = units;
    }
    if (chosen === CUSTOM_GOAL) {
      const dataId = positiveInteger(goalId);
      const level = positiveInteger(goalLevel);
      if (dataId === undefined || level === undefined) {
        setLocalError(fr.strategy.invalidGoal);
        return;
      }
      body.goal = { data_id: dataId, level };
    }
    if (criticalPath) {
      body.critical_path = true;
    }
    if (skipLab) {
      body.town_hall_skip_lanes = ["lab"];
    }
    if (compositionFirst && hasUnits) {
      body.composition_first = true;
    }
    setBusy(true);
    // The choices become the village's preferences first, so that every later plan (the {} of
    // "Calculer mon plan" included) gets them; the plan is computed even when that save fails.
    const save = await savePreferences(villageId, base, preferencesOf(units));
    if (save.ok) {
      setSavedPreferences(save.data);
    } else {
      setNotSaved(true);
    }
    const outcome = await settle(() =>
      api().POST("/api/villages/{village_id}/plans", {
        params: { path: { village_id: villageId } },
        body: planBody(body),
      }),
    );
    setBusy(false);
    if (outcome.ok) {
      setDone(true);
    } else {
      setProblem(outcome.problem);
    }
  }

  return (
    <>
      <PageTitle>{fr.strategy.title}</PageTitle>
      <div className="space-y-6">
        {villageId === null && (
          <p className="text-mist">
            {fr.strategy.needVillage}{" "}
            <Link href="/importer" className="text-signal underline underline-offset-2">
              {fr.dashboard.noVillageLink}
            </Link>
          </p>
        )}
        <Section title={fr.strategy.chooseTitle}>
          <p className="text-sm text-mist">{fr.strategy.chooseHint}</p>
          {strategies.problem !== undefined && <TextAlert>{fr.strategy.loadFailed}</TextAlert>}
          <div role="radiogroup" aria-label={fr.strategy.chooseTitle} className="space-y-1">
            {strategies.data?.strategies.map((strategy) => (
              <label
                key={strategy.key}
                className="flex cursor-pointer items-center gap-3 rounded-md px-2 py-2 text-sm hover:bg-deck-hi"
              >
                <input
                  type="radio"
                  name="strategy"
                  value={strategy.key}
                  checked={chosen === strategy.key}
                  onChange={() => edit(setChosen)(strategy.key)}
                  className="accent-signal"
                />
                {(t.strategy.labels as Record<string, string>)[strategy.key] ?? strategy.label}
              </label>
            ))}
          </div>
        </Section>
        <Section title={fr.strategy.unitsTitle}>
          <TextInput
            label={fr.strategy.composition}
            hint={fr.strategy.compositionHint}
            value={composition}
            onChange={edit(setComposition)}
          />
          <CheckboxInput
            label={t.strategy.compositionFirst}
            checked={compositionFirst && hasUnits}
            onChange={edit(setCompositionFirst)}
            disabled={!hasUnits}
            hint={hasUnits ? undefined : t.strategy.compositionFirstHint}
          />
          {villageId !== null && <Troops villageId={villageId} />}
          {chosen === CUSTOM_GOAL && (
            <div className="grid gap-4 sm:grid-cols-2">
              <TextInput
                label={fr.strategy.goalId}
                type="number"
                min={1}
                value={goalId}
                onChange={edit(setGoalId)}
              />
              <TextInput
                label={fr.strategy.goalLevel}
                type="number"
                min={1}
                value={goalLevel}
                onChange={edit(setGoalLevel)}
              />
            </div>
          )}
        </Section>
        <Section title={t.strategy.townHallTitle}>
          <CheckboxInput
            label={t.strategy.criticalPath}
            checked={criticalPath}
            onChange={edit(setCriticalPath)}
          />
          <CheckboxInput label={t.strategy.skipLab} checked={skipLab} onChange={edit(setSkipLab)} />
        </Section>
        <div className="space-y-3">
          <Button onPress={() => void compute()} isDisabled={busy || villageId === null}>
            {fr.now.compute}
          </Button>
          {busy && <p className="text-sm text-mist">{fr.now.computing}</p>}
          {done && (
            <p role="status" className="text-sm text-confirmed">
              {fr.now.computed}
            </p>
          )}
          {notSaved && <p className="text-sm text-mist">{fr.strategy.preferencesNotSaved}</p>}
          {localError !== undefined && <TextAlert>{localError}</TextAlert>}
          <ProblemNotice problem={problem} />
        </div>
      </div>
    </>
  );
}
