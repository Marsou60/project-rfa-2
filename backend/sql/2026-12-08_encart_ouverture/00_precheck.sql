-- État avant 01_apply.sql. Lecture seule, ne crée et ne modifie rien.
-- Avant le premier passage : les deux tables sont absentes.
-- Après passage, utiliser 03_verify.sql.

SELECT
    to_regclass('public.app_announcement') IS NOT NULL AS app_announcement,
    to_regclass('public.app_announcement_view') IS NOT NULL AS app_announcement_view;
