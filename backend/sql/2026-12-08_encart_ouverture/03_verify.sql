-- Contrôle après 01_apply.sql. Lecture seule : échoue sans rien écrire
-- si les tables ne sont pas isolées. Ne modifie aucune table.
-- Attendu juste après le premier passage : 0 encart, 0 vue, RLS sans policy.

DO $$
DECLARE
    n integer;
BEGIN
    IF to_regclass('public.app_announcement') IS NULL
       OR to_regclass('public.app_announcement_view') IS NULL THEN
        RAISE EXCEPTION 'Tables encart introuvables.';
    END IF;

    SELECT count(*) INTO n
    FROM pg_class c
    JOIN pg_namespace ns ON ns.oid = c.relnamespace
    WHERE ns.nspname = 'public'
      AND c.relname IN ('app_announcement', 'app_announcement_view')
      AND c.relrowsecurity;
    IF n <> 2 THEN
        RAISE EXCEPTION 'RLS non actif sur les deux tables encart.';
    END IF;

    SELECT count(*) INTO n
    FROM pg_policies
    WHERE schemaname = 'public'
      AND tablename IN ('app_announcement', 'app_announcement_view');
    IF n <> 0 THEN
        RAISE EXCEPTION 'Une policy RLS existe sur les tables encart.';
    END IF;

    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        IF has_table_privilege('anon', 'public.app_announcement', 'SELECT')
           OR has_table_privilege('anon', 'public.app_announcement_view', 'SELECT') THEN
            RAISE EXCEPTION 'anon peut lire les tables encart.';
        END IF;
    END IF;

    SELECT count(*) INTO n FROM public.app_announcement WHERE is_active IS TRUE;
    IF n <> 0 THEN
        RAISE EXCEPTION 'Un encart est déjà actif (%).', n;
    END IF;

    SELECT count(*) INTO n FROM public.app_announcement_view;
    IF n <> 0 THEN
        RAISE EXCEPTION 'Des vues sont déjà enregistrées (%).', n;
    END IF;
END $$;

SELECT
    (SELECT count(*) FROM public.app_announcement) AS encarts,
    (SELECT count(*) FROM public.app_announcement WHERE is_active IS TRUE) AS encarts_actifs,
    (SELECT count(*) FROM public.app_announcement_view) AS vues;

SELECT c.relname, c.relrowsecurity
FROM pg_class c
JOIN pg_namespace ns ON ns.oid = c.relnamespace
WHERE ns.nspname = 'public'
  AND c.relname IN ('app_announcement', 'app_announcement_view')
ORDER BY c.relname;
