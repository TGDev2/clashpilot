import { useState } from "react";
import type { ApiProblem, Preferences } from "../../api/client";
import { savePreferences, usePreferences } from "../../api/usePreferences";
import { CheckboxInput } from "../../components/forms";
import { ProblemAlert, Section } from "../../components/ui";
import { fr } from "../../i18n/fr";
import { useVillage } from "../../state/village";

/**
 * The resource mode of the base shown, saved at once as one of its preferences (E35): "on_demand"
 * when the player farms what each upgrade needs, else "tracked". The other preferences are kept.
 */
export function ResourcesPanel({ villageId }: { villageId: string }) {
  const { base } = useVillage();
  const stored = usePreferences(villageId, base);
  // What this panel last saved, over what was read.
  const [current, setCurrent] = useState<Preferences | undefined>();
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(false);
  const [problem, setProblem] = useState<ApiProblem | undefined>();
  const preferences = current ?? stored.data ?? {};

  async function toggle(onDemand: boolean) {
    setSaved(false);
    setProblem(undefined);
    setBusy(true);
    const next: Preferences = { ...preferences, farm_mode: onDemand ? "on_demand" : "tracked" };
    const outcome = await savePreferences(villageId, base, next);
    setBusy(false);
    if (outcome.ok) {
      setCurrent(outcome.data);
      setSaved(true);
    } else {
      setProblem(outcome.problem);
    }
  }

  return (
    <Section title={fr.settings.resources.title}>
      <CheckboxInput
        label={fr.settings.resources.onDemand}
        checked={preferences.farm_mode === "on_demand"}
        onChange={(onDemand) => void toggle(onDemand)}
        disabled={busy || stored.loading}
        hint={fr.settings.resources.onDemandHint}
      />
      <p role="status" className="text-sm text-confirmed">
        {saved ? fr.settings.resources.saved : ""}
      </p>
      <ProblemAlert problem={problem} />
    </Section>
  );
}
