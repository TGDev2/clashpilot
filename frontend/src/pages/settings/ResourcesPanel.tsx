import { useState } from "react";
import type { ApiProblem } from "../../api/client";
import type { PreferenceDocument } from "../../api/usePreferences";
import { CheckboxInput } from "../../components/forms";
import { ProblemAlert, Section } from "../../components/ui";
import { fr } from "../../i18n/fr";

/**
 * The resource mode of the base shown, saved at once as one of its preferences (E35): "on_demand"
 * when the player farms what each upgrade needs, else "tracked". The other preferences are kept.
 */
export function ResourcesPanel({ document }: { document: PreferenceDocument }) {
  const { preferences } = document;
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(false);
  const [problem, setProblem] = useState<ApiProblem | undefined>();

  async function toggle(onDemand: boolean) {
    setSaved(false);
    setProblem(undefined);
    setBusy(true);
    const outcome = await document.save({
      ...preferences,
      farm_mode: onDemand ? "on_demand" : "tracked",
    });
    setBusy(false);
    if (outcome.ok) {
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
        disabled={busy || document.loading}
        hint={fr.settings.resources.onDemandHint}
      />
      <p role="status" className="text-sm text-confirmed">
        {saved ? fr.settings.resources.saved : ""}
      </p>
      <ProblemAlert problem={problem} />
    </Section>
  );
}
