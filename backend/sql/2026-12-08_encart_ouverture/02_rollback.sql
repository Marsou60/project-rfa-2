-- Annule 01_apply.sql.
--
-- Supprime uniquement public.app_announcement_view puis public.app_announcement.
-- Les encarts et l'historique de vues de ces deux tables partent avec elles.
-- Aucune autre table n'est lue ni modifiée.

BEGIN;

DROP TABLE IF EXISTS public.app_announcement_view;
DROP TABLE IF EXISTS public.app_announcement;

DO $$
BEGIN
    IF to_regclass('public.app_announcement') IS NOT NULL
       OR to_regclass('public.app_announcement_view') IS NOT NULL THEN
        RAISE EXCEPTION 'Une table encart est encore présente.';
    END IF;
END $$;

COMMIT;
