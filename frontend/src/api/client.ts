import createClient from "openapi-fetch";
import { fr } from "../i18n/fr";
import type { components, paths } from "./schema";

export type VillageState = components["schemas"]["VillageState"];
export type Provenance = components["schemas"]["Provenance"];
export type PackSummary = components["schemas"]["PackSummary"];
export type DiffOut = components["schemas"]["DiffOut"];
export type SyncOut = components["schemas"]["SyncOut"];
export type ManualOut = components["schemas"]["ManualOut"];
export type ScheduleProfile = components["schemas"]["ScheduleProfile"];
export type WeeklyWindow = components["schemas"]["WeeklyWindow"];
export type PlanOut = components["schemas"]["PlanOut"];
export type RecommendationsOut = components["schemas"]["RecommendationsOut"];
export type ReplanOut = components["schemas"]["ReplanOut"];
export type ChangeOut = components["schemas"]["ChangeOut"];
export type JournalEntryOut = components["schemas"]["JournalEntryOut"];
export type ActionOut = components["schemas"]["ActionOut"];
export type ProofOut = components["schemas"]["ProofOut"];
export type AssignmentOut = components["schemas"]["AssignmentOut"];
export type CriticalPathOut = components["schemas"]["CriticalPathOut"];
export type EstimateOut = components["schemas"]["Estimate"];
export type CriticalAlertOut = RecommendationsOut["critical_alerts"][number];
export type FarmTargetsOut = components["schemas"]["FarmTargetsOut"];
type PreviewSchema = components["schemas"]["SchedulePreview"];
/** As the client hands it over: each window is a `[start, end]` pair of UTC epochs, typed loosely. */
export type SchedulePreview = {
  [K in keyof PreviewSchema]: PreviewSchema[K] extends [number, number][]
    ? number[][]
    : PreviewSchema[K];
};

/** The home village or the builder base: the API computes and reads one of them at a time. */
export type Base = components["schemas"]["PlanRequest"]["base"];

/**
 * What a query or a body adds for `base`: nothing for the home village, the server default, so its
 * requests carry no `base` at all. `critical-path` and `town-hall/compare` accept the field although
 * their OpenAPI documents leave it out: spread it there, the typed client does not declare it.
 */
export function baseParams(base: Base): { base?: "builder" } {
  return base === "builder" ? { base } : {};
}

type PlanRequest = components["schemas"]["PlanRequest"];
/**
 * The options of `POST .../plans` that take a server default: false, the home village, and the
 * tracked resource mode.
 */
type PlanFlags = "critical_path" | "composition_first" | "base" | "farm_mode";
/**
 * A `POST .../plans` body. The server gives `critical_path` and `composition_first` their default
 * (false), `base` the home village and `farm_mode` "tracked" when they are left out, although the
 * generated type marks them required: openapi-typescript drops the `?` of any field with a default.
 */
export type PlanBody = Omit<PlanRequest, PlanFlags> & Partial<Pick<PlanRequest, PlanFlags>>;

/** `body` as the typed client expects it; the fields left out take their server defaults. */
export function planBody(body: PlanBody): PlanRequest {
  return body as PlanRequest;
}

type VillagePreferences = components["schemas"]["VillagePreferences"];
type PreferenceFlags = "critical_path" | "composition_first" | "farm_mode" | "war_auto";
/**
 * A preferences document of `GET/PUT .../preferences`, as stored: a key left out takes its server
 * default (the generated type marks the keys with a default required, as in `PlanBody`).
 */
export type Preferences = Omit<VillagePreferences, PreferenceFlags> &
  Partial<Pick<VillagePreferences, PreferenceFlags>>;

export type DetectedWarWindow = components["schemas"]["DetectedWarWindow"];
export type WarWindow = components["schemas"]["WarWindow"];
/**
 * A preferences document as `GET .../preferences` answers it: the stored keys, plus the windows
 * detected for the latest home plan while `war_auto` is on (an answer only, never sent back).
 */
export type ReadPreferences = Preferences & { detected_war_windows?: DetectedWarWindow[] };

/**
 * `body` as the typed client expects it; the keys left out take their server defaults. The
 * detected windows are dropped: the server refuses any key it does not store.
 */
export function preferencesBody(body: ReadPreferences): VillagePreferences {
  const { detected_war_windows: _detected, ...stored } = body;
  return stored as VillagePreferences;
}

type ManualRequest = NonNullable<
  paths["/api/villages/{village_id}/manual"]["put"]["requestBody"]
>["content"]["application/json"];
type ManualEvent = components["schemas"]["ManualEvent"];
/**
 * A `PUT .../manual` body. The server gives an event without `base` the home village, although
 * the generated type marks `base` required (a field with a default, as in `PlanBody`).
 */
export type ManualBody = Omit<ManualRequest, "events"> & {
  events?: (Omit<ManualEvent, "base"> & Partial<Pick<ManualEvent, "base">>)[];
};

/** `body` as the typed client expects it; an event left without `base` is the home village's. */
export function manualBody(body: ManualBody): ManualRequest {
  return body as ManualRequest;
}

let client: ReturnType<typeof createClient<paths>> | undefined;

/**
 * The typed client. `fetch` is looked up at call time (tests replace it) and the base URL is
 * the page origin: the SPA and the API are served by the same process.
 */
export function api(): ReturnType<typeof createClient<paths>> {
  client ??= createClient<paths>({
    baseUrl: window.location.origin,
    fetch: (request) => globalThis.fetch(request),
  });
  return client;
}

/** What the user is told when a call fails: the API's own French message when it sent one. */
/** `missing` names the inputs of a 409 `missing_input`. */
export type ApiProblem = {
  code: string;
  message: string;
  errors: string[];
  missing: string[];
};

export function problemOf(error: unknown, status: number): ApiProblem {
  const detail = (error as { detail?: unknown } | null | undefined)?.detail;
  if (detail !== null && typeof detail === "object") {
    const { code, message, errors, missing } = detail as {
      code?: unknown;
      message?: unknown;
      errors?: unknown;
      missing?: unknown;
    };
    if (typeof message === "string") {
      return {
        code: typeof code === "string" ? code : "error",
        message,
        errors: Array.isArray(errors)
          ? errors.filter((e): e is string => typeof e === "string")
          : [],
        missing: Array.isArray(missing)
          ? missing.filter((m): m is string => typeof m === "string")
          : [],
      };
    }
  }
  return { code: "error", message: fr.common.genericError(status), errors: [], missing: [] };
}

export const networkProblem: ApiProblem = {
  code: "network",
  message: fr.common.networkError,
  errors: [],
  missing: [],
};

export type Outcome<T> = { ok: true; data: T } | { ok: false; problem: ApiProblem };

/** Run a client call and fold its result, thrown network failures included, into an Outcome. */
export async function settle<T>(
  call: () => Promise<{ data?: T; error?: unknown; response: Response }>,
): Promise<Outcome<T>> {
  try {
    const { data, error, response } = await call();
    if (response.ok && data !== undefined) {
      return { ok: true, data };
    }
    return { ok: false, problem: problemOf(error, response.status) };
  } catch {
    return { ok: false, problem: networkProblem };
  }
}
