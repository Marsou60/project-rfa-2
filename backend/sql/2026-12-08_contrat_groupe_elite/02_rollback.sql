-- Annule 01_apply.sql.
--
-- Supprime le contrat « Contrat Groupe Élite 2026 (Groupement) » (et ses règles) seulement
-- s'il n'est pas le défaut, sans affectation et sans fusion.
-- Supprime les tables elite_* seulement si elles ne contiennent aucun
-- groupe et aucun CA. Ne touche à aucun autre contrat.
--
-- Une copie du contrat créée ensuite dans l'écran Contrats n'est pas effacée.

BEGIN;

DO $$
DECLARE
    n integer;
BEGIN
    IF to_regclass('public.contract') IS NULL THEN
        RAISE EXCEPTION 'Table contract absente.';
    END IF;

    SELECT count(*) INTO n
    FROM contractassignment a
    JOIN contract c ON c.id = a.contract_id
    WHERE c.name = 'Contrat Groupe Élite 2026 (Groupement)';
    IF n <> 0 THEN
        RAISE EXCEPTION 'Affectations présentes sur le contrat Élite (%). Rollback interrompu.', n;
    END IF;

    IF to_regclass('public.rfa_fusion') IS NOT NULL THEN
        SELECT count(*) INTO n
        FROM rfa_fusion f
        JOIN contract c ON c.id = f.contract_id
        WHERE c.name = 'Contrat Groupe Élite 2026 (Groupement)';
        IF n <> 0 THEN
            RAISE EXCEPTION 'Une fusion pointe vers le contrat Élite. Rollback interrompu.';
        END IF;
    END IF;

    IF EXISTS (
        SELECT 1 FROM contract WHERE name = 'Contrat Groupe Élite 2026 (Groupement)' AND is_default IS TRUE
    ) THEN
        RAISE EXCEPTION 'Le contrat Élite est contrat par défaut. Retirer le défaut avant le rollback.';
    END IF;

    IF to_regclass('public.elite_groupe') IS NOT NULL THEN
        SELECT count(*) INTO n FROM public.elite_groupe;
        IF n <> 0 THEN
            RAISE EXCEPTION 'Des groupes Élite existent (%). Rollback interrompu.', n;
        END IF;
    END IF;

    IF to_regclass('public.elite_platform_ca') IS NOT NULL THEN
        SELECT count(*) INTO n FROM public.elite_platform_ca;
        IF n <> 0 THEN
            RAISE EXCEPTION 'Du CA plateforme Élite existe (%). Rollback interrompu.', n;
        END IF;
    END IF;
END $$;

DELETE FROM contractrule
WHERE contract_id IN (
    SELECT id FROM contract WHERE name = 'Contrat Groupe Élite 2026 (Groupement)'
);

DELETE FROM contract
WHERE name = 'Contrat Groupe Élite 2026 (Groupement)'
  AND is_default IS FALSE
  AND NOT EXISTS (
      SELECT 1 FROM contractassignment a WHERE a.contract_id = contract.id
  );

DROP TABLE IF EXISTS public.elite_platform_ca;
DROP TABLE IF EXISTS public.elite_groupe_member;
DROP TABLE IF EXISTS public.elite_platform;
DROP TABLE IF EXISTS public.elite_groupe;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM contract WHERE name = 'Contrat Groupe Élite 2026 (Groupement)') THEN
        RAISE EXCEPTION 'Le contrat Élite est encore présent.';
    END IF;
    IF to_regclass('public.elite_groupe') IS NOT NULL
       OR to_regclass('public.elite_groupe_member') IS NOT NULL
       OR to_regclass('public.elite_platform') IS NOT NULL
       OR to_regclass('public.elite_platform_ca') IS NOT NULL THEN
        RAISE EXCEPTION 'Une table Élite est encore présente.';
    END IF;
END $$;

COMMIT;
