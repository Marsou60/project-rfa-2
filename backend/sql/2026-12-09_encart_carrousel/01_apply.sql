-- Carrousel de pubs d'ouverture — migration additive.
--
-- Ne touche que public.app_announcement, table créée pour cette fonctionnalité.
-- Aucune autre table, aucune règle de sécurité (RLS) modifiée.
--
-- 1. Ajoute l'ordre d'affichage `position` (les pubs existantes gardent 1, 2, ...
--    dans l'ordre de leur création).
-- 2. Retire l'index unique « une seule pub active » : plusieurs pubs actives
--    forment le carrousel.
--
-- Compatible avec l'ancien backend : il ignore la colonne, et son code qui
-- désactive les autres pubs reste valable. Idempotent.
-- Annulation : 02_rollback.sql

BEGIN;

ALTER TABLE public.app_announcement
    ADD COLUMN IF NOT EXISTS position integer NOT NULL DEFAULT 0;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'public.app_announcement'::regclass
          AND conname = 'app_announcement_position_check'
    ) THEN
        ALTER TABLE public.app_announcement
            ADD CONSTRAINT app_announcement_position_check CHECK (position BETWEEN 0 AND 9999);
    END IF;
END $$;

COMMENT ON COLUMN public.app_announcement.position IS
    'Ordre dans le carrousel d''ouverture, croissant ; à égalité, date de création.';

-- Numérote les pubs déjà présentes (une seule fois : seulement celles à 0).
WITH ranked AS (
    SELECT id, row_number() OVER (ORDER BY created_at, id) AS n
    FROM public.app_announcement
)
UPDATE public.app_announcement a
SET position = ranked.n
FROM ranked
WHERE a.id = ranked.id
  AND a.position = 0;

DROP INDEX IF EXISTS public.app_announcement_one_active_uidx;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = 'app_announcement' AND column_name = 'position'
    ) THEN
        RAISE EXCEPTION 'Colonne position absente.';
    END IF;
    IF EXISTS (
        SELECT 1 FROM pg_indexes
        WHERE schemaname = 'public' AND indexname = 'app_announcement_one_active_uidx'
    ) THEN
        RAISE EXCEPTION 'L''index « une seule pub active » existe encore.';
    END IF;
    IF NOT (SELECT relrowsecurity FROM pg_class WHERE oid = 'public.app_announcement'::regclass) THEN
        RAISE EXCEPTION 'RLS désactivé sur app_announcement.';
    END IF;
END $$;

COMMIT;
