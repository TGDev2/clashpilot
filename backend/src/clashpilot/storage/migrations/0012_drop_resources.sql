-- destructive
-- The planner reads no resource any more (T06 to T09, ADR-T1): the stored documents lose their
-- resource keys and the stock history goes (SPEC annex A). The runner copies the database to
-- clashpilot.before-0012_drop_resources.db before this file runs (SPEC 4.4). Documents that are not
-- JSON of the expected type are left as they are.

DROP TABLE manual_history;

-- Manual input: no stock, farm rate, storage override nor free gold pass; no cost cut on events.
UPDATE village_manual
SET body_json = json_remove(body_json, '$.resources', '$.farm_rate', '$.storage_override', '$.gold_pass')
WHERE CASE WHEN json_valid(body_json) THEN json_type(body_json) = 'object' ELSE 0 END
  AND (json_type(body_json, '$.resources') IS NOT NULL
    OR json_type(body_json, '$.farm_rate') IS NOT NULL
    OR json_type(body_json, '$.storage_override') IS NOT NULL
    OR json_type(body_json, '$.gold_pass') IS NOT NULL);

UPDATE village_manual
SET body_json = json_set(body_json, '$.events', json((
    SELECT json_group_array(json(event))
    FROM (
        SELECT json_remove(item.value, '$.cost_pct') AS event
        FROM json_each(village_manual.body_json, '$.events') AS item
        ORDER BY item.key
    )
)))
WHERE CASE WHEN json_valid(body_json) THEN json_type(body_json, '$.events') = 'array' ELSE 0 END
  AND EXISTS (
    SELECT 1 FROM json_each(village_manual.body_json, '$.events') AS item
    WHERE item.type = 'object' AND json_type(item.value, '$.cost_pct') IS NOT NULL
  );

-- Preferences: no farm mode.
UPDATE village_preferences
SET body_json = json_remove(body_json, '$.farm_mode')
WHERE CASE WHEN json_valid(body_json) THEN json_type(body_json, '$.farm_mode') IS NOT NULL ELSE 0 END;

-- Plans: no farm mode in the params, no farm mode nor costs in the body.
UPDATE plans
SET params = json_remove(params, '$.farm_mode')
WHERE CASE WHEN json_valid(params) THEN json_type(params, '$.farm_mode') IS NOT NULL ELSE 0 END;

UPDATE plans
SET body = json_remove(body, '$.farm_mode', '$.costs')
WHERE CASE WHEN json_valid(body)
    THEN json_type(body, '$.farm_mode') IS NOT NULL OR json_type(body, '$.costs') IS NOT NULL
    ELSE 0 END;

-- Plans: no `no_farm_rate` warning, in the column nor in the body.
UPDATE plans
SET warnings = json((
    SELECT json_group_array(warning)
    FROM (
        SELECT item.value AS warning
        FROM json_each(plans.warnings) AS item
        WHERE item.value IS NOT 'no_farm_rate'
        ORDER BY item.key
    )
))
WHERE CASE WHEN json_valid(warnings) THEN json_type(warnings) = 'array' ELSE 0 END
  AND EXISTS (SELECT 1 FROM json_each(plans.warnings) AS item WHERE item.value = 'no_farm_rate');

UPDATE plans
SET body = json_set(body, '$.warnings', json((
    SELECT json_group_array(warning)
    FROM (
        SELECT item.value AS warning
        FROM json_each(plans.body, '$.warnings') AS item
        WHERE item.value IS NOT 'no_farm_rate'
        ORDER BY item.key
    )
)))
WHERE CASE WHEN json_valid(body) THEN json_type(body, '$.warnings') = 'array' ELSE 0 END
  AND EXISTS (
    SELECT 1 FROM json_each(plans.body, '$.warnings') AS item WHERE item.value = 'no_farm_rate'
  );

-- Plans: no resource reliability factor. The level is read again from the factors left, as the
-- planner of the time did: low with a fictional pack, medium with any other factor, else high.
UPDATE plans
SET reliability = json_set(
    reliability,
    '$.level',
    CASE
        WHEN EXISTS (
            SELECT 1 FROM json_each(plans.reliability, '$.factors') AS item
            WHERE json_extract(item.value, '$.code') = 'fictional_pack'
        ) THEN 'low'
        WHEN EXISTS (
            SELECT 1 FROM json_each(plans.reliability, '$.factors') AS item
            WHERE json_extract(item.value, '$.code')
                NOT IN ('estimated_resource', 'stale_resource', 'aging_resource')
        ) THEN 'medium'
        ELSE 'high'
    END,
    '$.factors',
    json((
        SELECT json_group_array(json(factor))
        FROM (
            SELECT item.value AS factor
            FROM json_each(plans.reliability, '$.factors') AS item
            WHERE json_extract(item.value, '$.code') IS NULL
               OR json_extract(item.value, '$.code')
                NOT IN ('estimated_resource', 'stale_resource', 'aging_resource')
            ORDER BY item.key
        )
    ))
)
WHERE CASE WHEN json_valid(reliability) THEN json_type(reliability, '$.factors') = 'array' ELSE 0 END
  AND EXISTS (
    SELECT 1 FROM json_each(plans.reliability, '$.factors') AS item
    WHERE json_extract(item.value, '$.code')
        IN ('estimated_resource', 'stale_resource', 'aging_resource')
  );

-- Journal: no stock correction nor rune; no cost on a start, no spill weight on a priority change.
-- No table references a journal row, so a deleted row breaks no foreign key.
DELETE FROM journal
WHERE type = 'resources_corrected'
   OR (type = 'item_used'
       AND CASE WHEN json_valid(payload) THEN json_extract(payload, '$.effect') = 'rune' ELSE 0 END);

UPDATE journal
SET payload = json_remove(payload, '$.cost')
WHERE type = 'task_started'
  AND CASE WHEN json_valid(payload) THEN json_type(payload, '$.cost') IS NOT NULL ELSE 0 END;

UPDATE journal
SET payload = json_remove(payload, '$.objective.spill')
WHERE type = 'priority_changed'
  AND CASE WHEN json_valid(payload) THEN json_type(payload, '$.objective.spill') IS NOT NULL ELSE 0 END;

-- Scenarios: no remaining cost among the compared figures.
UPDATE scenarios
SET body = json_remove(body, '$.figures.remaining_cost')
WHERE CASE WHEN json_valid(body) THEN json_type(body, '$.figures.remaining_cost') IS NOT NULL ELSE 0 END;
