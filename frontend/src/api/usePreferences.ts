import { useState } from "react";
import {
  api,
  type Base,
  baseParams,
  type Outcome,
  preferencesBody,
  type ReadPreferences,
  settle,
} from "./client";
import { type ApiResource, useApi } from "./useApi";

/**
 * The stored preferences of a village and base (E35). `data` is `{}` when nothing is stored, and
 * stays `undefined` when the read failed: the pages then behave as without preference.
 */
export function usePreferences(villageId: string | null, base: Base): ApiResource<ReadPreferences> {
  return useApi<ReadPreferences>(
    () =>
      settle(() =>
        api().GET("/api/villages/{village_id}/preferences", {
          params: { path: { village_id: villageId ?? "" }, query: baseParams(base) },
        }),
      ),
    villageId === null ? null : `${villageId}:${base}:preferences`,
  );
}

/** Replaces the stored preferences of a village and base with `preferences`. */
export function savePreferences(villageId: string, base: Base, preferences: ReadPreferences) {
  return settle(() =>
    api().PUT("/api/villages/{village_id}/preferences", {
      params: { path: { village_id: villageId }, query: baseParams(base) },
      body: preferencesBody(preferences),
    }),
  );
}

export type PreferenceDocument = {
  /** What was last saved, else what was read (`{}` while unknown). */
  preferences: ReadPreferences;
  loading: boolean;
  /** Replaces the whole document; on success `preferences` becomes the saved one. */
  save: (next: ReadPreferences) => Promise<Outcome<ReadPreferences>>;
};

/**
 * One preferences document shared by the panels of a page, so a key one panel saves is kept by
 * the next save of another. The detected windows (not stored, so absent from a PUT answer) stay
 * those read while `war_auto` stays on.
 */
export function usePreferenceDocument(villageId: string, base: Base): PreferenceDocument {
  const stored = usePreferences(villageId, base);
  const [current, setCurrent] = useState<ReadPreferences | undefined>();
  const preferences = current ?? stored.data ?? {};

  async function save(next: ReadPreferences): Promise<Outcome<ReadPreferences>> {
    const outcome = await savePreferences(villageId, base, next);
    if (outcome.ok) {
      const saved: ReadPreferences = outcome.data;
      const detected = preferences.detected_war_windows;
      setCurrent(
        saved.war_auto === true && saved.detected_war_windows === undefined && detected
          ? { ...saved, detected_war_windows: detected }
          : saved,
      );
    }
    return outcome;
  }

  return { preferences, loading: stored.loading, save };
}
