import { type ReactNode, useState } from "react";
import { Link } from "react-aria-components";
import {
  type ActionOut,
  type ApiProblem,
  api,
  baseParams,
  type CriticalAlertOut,
  type FarmTargetsOut,
  type PlanOut,
  planBody,
  type RecommendationsOut,
  type ReplanOut,
  settle,
} from "../api/client";
import { useApi } from "../api/useApi";
import { useLatestPlan } from "../api/usePlan";
import { usePreferences } from "../api/usePreferences";
import { ProofLabel } from "../components/ProofLabel";
import { ActionControls } from "../components/replan/ActionControls";
import { ConsequenceMessages } from "../components/replan/ChangesPanel";
import { Banner, Button, PageTitle, ProblemAlert, Section, Tag } from "../components/ui";
import { fr } from "../i18n/fr";
import { formatCost, formatDuration, formatInZone, laneSubject } from "../lib/format";
import { uniqueKeys } from "../lib/keys";
import { heroesReservedUntil } from "../lib/wars";
import { useLabels, useVillage } from "../state/village";

type Explained = ActionOut["advantages"][number];

function Messages({ title, items }: { title?: string; items: Explained[] }) {
  if (items.length === 0) {
    return null;
  }
  const keys = uniqueKeys(items.map((item) => item.code));
  return (
    <div>
      {title !== undefined && (
        <h4 className="text-xs font-medium tracking-wide text-mist uppercase">{title}</h4>
      )}
      <ul className="mt-1 list-disc space-y-1 pl-5 text-sm">
        {items.map((item, index) => (
          <li key={keys[index]}>{item.message}</li>
        ))}
      </ul>
    </div>
  );
}

/**
 * What a start action (or an overdue one) weighs on the town hall date (critical, or its slack, and
 * the time it saves) and whether it researches a unit of the composition. Nothing for a wait.
 */
function ActionTags({ action, ownUnit }: { action: ActionOut; ownUnit: boolean }) {
  if (action.action === "wait") {
    return null;
  }
  const slack = action.float_s ?? null;
  const gain = action.date_gain_s ?? 0;
  return (
    <p className="flex flex-wrap gap-2">
      {action.critical === true ? (
        <Tag tone="critical">{fr.now.critical}</Tag>
      ) : (
        slack !== null && <Tag tone="quiet">{fr.now.slack(formatDuration(slack))}</Tag>
      )}{" "}
      {gain > 0 && <Tag tone="gain">{fr.now.dateGain(formatDuration(gain))}</Tag>}{" "}
      {ownUnit && <Tag tone="own">{fr.now.ownUnit}</Tag>}
    </p>
  );
}

/** A critical chain or lane standing idle, with the idle time the plan already holds. */
function StoppedAlert({ alert }: { alert: CriticalAlertOut }) {
  const t = useLabels();
  const subject =
    alert.code === "chain_stopped"
      ? alert.name
      : laneSubject(alert.lane, t.criticalPath.laneSubject);
  const sentence = t.now.stopped(
    subject.charAt(0).toUpperCase() + subject.slice(1),
    // "Les ouvriers" is the only plural lane name.
    alert.code === "lane_stopped" && alert.lane === "builder",
  );
  return (
    <div role="alert" className="rounded-lg border border-estimated/60 bg-estimated/10 p-3 text-sm">
      <p>
        {sentence}
        {alert.delay_s !== null && <> {fr.now.plannedDelay(formatDuration(alert.delay_s))}</>}
      </p>
    </div>
  );
}

function ActionCard({
  action,
  timezone,
  ownUnit,
  controls,
}: {
  action: ActionOut;
  timezone: string;
  ownUnit: boolean;
  controls?: ReactNode;
}) {
  const waiting = action.action === "wait";
  const overdue = action.action === "overdue";
  const level = action.reliability.level;
  // Only a plan farmed on demand prices its starts.
  const cost = formatCost(action.cost ?? {});
  return (
    <article className="space-y-3 rounded-lg border border-line/70 bg-ink p-4">
      <header className="space-y-1">
        <h3 className="font-display text-lg text-bone">{action.name}</h3>
        <p className="font-mono text-sm text-mist">
          {overdue ? (
            fr.now.overdue(formatInZone(action.overdue_since ?? action.at, timezone))
          ) : (
            <>
              {waiting ? fr.now.wait : fr.now.start} {formatInZone(action.at, timezone)}
            </>
          )}
          {action.end !== null && action.end !== undefined && (
            <>
              {" "}
              ({fr.now.until} {formatInZone(action.end, timezone)})
            </>
          )}{" "}
        </p>{" "}
        {!waiting && cost !== "" && (
          <p className="text-sm text-bone">
            {fr.now.cost} <span className="font-mono tabular-nums">{cost}</span>
          </p>
        )}{" "}
        <ActionTags action={action} ownUnit={ownUnit} />
      </header>{" "}
      <Messages title={fr.now.why} items={action.why.reasons} />{" "}
      <Messages title={fr.now.advantages} items={action.advantages} />{" "}
      <Messages title={fr.now.drawbacks} items={action.drawbacks} />{" "}
      <div>
        <h4 className="text-xs font-medium tracking-wide text-mist uppercase">
          {fr.now.reliability}
        </h4>
        <p className="mt-1 text-sm font-medium text-bone">{fr.now.level[level]}</p>
        <Messages items={action.reliability.factors} />
      </div>
      {controls}
    </article>
  );
}

/**
 * What to farm before the session ends, for a plan farmed on demand: the totals by resource, then
 * each planned payment with its time.
 */
function FarmTargets({ targets, timezone }: { targets: FarmTargetsOut; timezone: string }) {
  const totals = formatCost(targets.totals);
  const keys = uniqueKeys(targets.payments.map((payment) => `${payment.task_id}-${payment.at}`));
  return (
    <Section title={fr.now.farmTitle}>
      <p className="text-bone">
        <strong>{fr.now.farmBefore(formatInZone(targets.session_end, timezone))}</strong>{" "}
        <span className="font-mono tabular-nums">
          {totals === "" ? fr.now.farmNothing : totals}
        </span>
      </p>{" "}
      {targets.payments.length > 0 && (
        <div>
          <h3 className="text-xs font-medium tracking-wide text-mist uppercase">
            {fr.now.farmPayments}
          </h3>{" "}
          <ul className="mt-1 space-y-1 text-sm break-words">
            {targets.payments.map((payment, index) => (
              <li key={keys[index]}>
                {`${formatInZone(payment.at, timezone)} – ${payment.name} : ${formatCost(payment.cost)}`}
              </li>
            ))}
          </ul>
        </div>
      )}
    </Section>
  );
}

function MissingInputAlert({ problem }: { problem: ApiProblem }) {
  const needsSchedule = problem.missing.includes("schedule_profile");
  const needsManual = problem.missing.some((name) => name !== "schedule_profile");
  return (
    <div role="alert" className="rounded-lg border border-unknown/60 bg-unknown/10 p-3 text-sm">
      <p>{fr.now.missingIntro}</p>
      <ul className="mt-2 list-disc space-y-1 pl-5 font-mono text-xs">
        {problem.missing.map((name) => (
          <li key={name}>{name}</li>
        ))}
      </ul>
      <p className="mt-2 flex flex-wrap gap-x-4">
        {needsManual && (
          <Link href="/importer#saisie" className="text-signal underline underline-offset-2">
            {fr.now.missingManual}
          </Link>
        )}
        {needsSchedule && (
          <Link href="/reglages" className="text-signal underline underline-offset-2">
            {fr.now.missingSchedule}
          </Link>
        )}
      </p>
    </div>
  );
}

/** The next actions of the latest plan, and the button that computes a new plan. */
export function NowPage() {
  const { villageId, base } = useVillage();
  const reco = useApi<RecommendationsOut>(
    () =>
      settle(() =>
        api().GET("/api/villages/{village_id}/recommendations/now", {
          params: { path: { village_id: villageId ?? "" }, query: baseParams(base) },
        }),
      ),
    villageId === null ? null : `${villageId}:${base}`,
  );
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const [lastPlan, setLastPlan] = useState<PlanOut | undefined>();
  const [problem, setProblem] = useState<ApiProblem | undefined>();
  const [applied, setApplied] = useState<ReplanOut | undefined>();
  // The composition of the latest plan, read again when the recommendations move to a new plan.
  const latest = useLatestPlan(villageId, base, String(reco.data?.plan_id ?? ""));
  // The hero windows of a home plan: its own (war_cwl), the ones typed and the ones detected.
  const home = base === "home";
  const wars = usePreferences(home ? villageId : null, "home");
  const heroWindows = home
    ? [
        ...(latest.data?.war_windows ?? []),
        ...(wars.data?.war_windows ?? []),
        ...(wars.data?.war_auto === true ? (wars.data.detected_war_windows ?? []) : []),
      ]
    : [];
  const reservedUntil = heroesReservedUntil(heroWindows, Math.floor(Date.now() / 1000));
  const composition = new Set(latest.data?.composition ?? []);
  const ownTasks = new Set(
    (latest.data?.assignments ?? [])
      .filter((assignment) => composition.has(assignment.data_id))
      .map((assignment) => assignment.task_id),
  );

  async function compute() {
    if (villageId === null) {
      return;
    }
    setBusy(true);
    setDone(false);
    setApplied(undefined);
    setProblem(undefined);
    // No engine and no profile: the server's defaults apply (auto when it exists, profile fast).
    const outcome = await settle(() =>
      api().POST("/api/villages/{village_id}/plans", {
        params: { path: { village_id: villageId } },
        body: planBody(baseParams(base)),
      }),
    );
    setBusy(false);
    if (outcome.ok) {
      setLastPlan(outcome.data);
      setDone(true);
      reco.reload();
    } else {
      setProblem(outcome.problem);
    }
  }

  const answer = reco.data;
  const proof = lastPlan?.proof ?? answer?.proof;
  const fictional = answer?.fictional === true || lastPlan?.pack.fictional === true;
  const noPlan = reco.problem?.code === "no_plan";
  const loadProblem = noPlan ? undefined : reco.problem;
  const actionKeys = uniqueKeys(
    (answer?.actions ?? []).map((a) => `${a.task_id ?? "wait"}-${a.at}`),
  );
  const announcement = busy ? fr.now.computing : done ? fr.now.computed : "";

  return (
    <>
      <PageTitle>{fr.now.title}</PageTitle>
      <div className="space-y-6">
        {fictional && <Banner>{fr.dashboard.fictionalBanner}</Banner>}
        {villageId === null && (
          <p className="text-mist">
            {fr.now.needVillage}{" "}
            <Link href="/importer" className="text-signal underline underline-offset-2">
              {fr.dashboard.noVillageLink}
            </Link>
          </p>
        )}
        <div className="flex flex-wrap items-center gap-4">
          <Button isDisabled={villageId === null || busy} onPress={() => void compute()}>
            {fr.now.compute}
          </Button>
          <p aria-live="polite" className="text-sm text-mist">
            {announcement}
          </p>
        </div>
        {problem?.code === "missing_input" ? (
          <MissingInputAlert problem={problem} />
        ) : (
          <ProblemAlert problem={problem} />
        )}
        <ProblemAlert problem={loadProblem} />
        {proof !== undefined && (
          <p className="text-sm">
            <ProofLabel proof={proof} />
            {lastPlan?.reproducible === false && (
              <>
                {" "}
                <span className="text-mist">{fr.proof.fastResult}</span>
              </>
            )}
          </p>
        )}
        {applied !== undefined && (
          <Section title={fr.replan.consequences}>
            <ConsequenceMessages report={applied} />
          </Section>
        )}
        {noPlan && lastPlan === undefined && <p className="text-mist">{fr.now.noPlan}</p>}
        {(latest.data?.warnings ?? []).includes("export_boost_active") && (
          <div
            role="alert"
            className="rounded-lg border border-estimated/60 bg-estimated/10 p-3 text-sm"
          >
            <p>{fr.now.boostActive}</p>
          </div>
        )}
        {(answer?.critical_alerts ?? []).map((alert) => (
          <StoppedAlert
            key={alert.code === "chain_stopped" ? alert.task_id : alert.lane}
            alert={alert}
          />
        ))}
        {answer !== undefined && reservedUntil !== null && (
          <p className="rounded-lg border border-estimated/60 bg-estimated/10 p-3 text-sm">
            {fr.now.heroesReserved(formatInZone(reservedUntil, answer.timezone))}
          </p>
        )}
        {answer?.farm_targets != null && (
          <FarmTargets targets={answer.farm_targets} timezone={answer.timezone} />
        )}
        {answer !== undefined && (
          <Section title={fr.now.actions}>
            <p className="text-xs text-mist">{fr.now.timeIn(answer.timezone)}</p>
            {answer.actions.length === 0 ? (
              <p className="text-mist">{fr.now.noActions}</p>
            ) : (
              <div className="space-y-4">
                {answer.actions.map((action, index) => (
                  <ActionCard
                    key={actionKeys[index]}
                    action={action}
                    timezone={answer.timezone}
                    ownUnit={action.task_id !== null && ownTasks.has(action.task_id)}
                    controls={
                      villageId !== null && action.action !== "wait" ? (
                        <ActionControls
                          villageId={villageId}
                          planId={answer.plan_id}
                          action={action}
                          now={answer.now}
                          timezone={answer.timezone}
                          onApplied={(report) => {
                            setApplied(report);
                            reco.reload();
                          }}
                        />
                      ) : undefined
                    }
                  />
                ))}
              </div>
            )}
          </Section>
        )}
      </div>
    </>
  );
}
