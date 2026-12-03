import { api, type Base, baseParams, type Preferences, preferencesBody, settle } from "./client";
import { type ApiResource, useApi } from "./useApi";

/**
 * The stored preferences of a village and base (E35). `data` is `{}` when nothing is stored, and
 * stays `undefined` when the read failed: the pages then behave as without preference.
 */
export function usePreferences(villageId: string | null, base: Base): ApiResource<Preferences> {
  return useApi<Preferences>(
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
export function savePreferences(villageId: string, base: Base, preferences: Preferences) {
  return settle(() =>
    api().PUT("/api/villages/{village_id}/preferences", {
      params: { path: { village_id: villageId }, query: baseParams(base) },
      body: preferencesBody(preferences),
    }),
  );
}
