-- Contrôle après 01_apply.sql. Lecture seule : échoue sans rien écrire
-- si le contrat n'est pas isolé. Ne modifie aucune table.

DO $$
DECLARE
    n integer;
    elite_id integer;
BEGIN
    SELECT count(*) INTO n FROM contract WHERE name = 'Contrat Groupe Élite 2026 (Groupement)';
    IF n <> 1 THEN
        RAISE EXCEPTION 'Contrat Élite introuvable ou dupliqué (%).', n;
    END IF;
    SELECT id INTO elite_id FROM contract WHERE name = 'Contrat Groupe Élite 2026 (Groupement)';

    IF EXISTS (
        SELECT 1 FROM contract
        WHERE id = elite_id
          AND (
                is_default IS TRUE
                OR use_combined_global_rate IS TRUE
                OR level_baremes IS NOT NULL
                OR scope::text <> 'ADHERENT'
              )
    ) THEN
        RAISE EXCEPTION 'Le contrat Élite n''est plus isolé.';
    END IF;

    SELECT count(*) INTO n FROM contractrule WHERE contract_id = elite_id;
    IF n <> 51 THEN
        RAISE EXCEPTION 'Règles Élite : % au lieu de 51.', n;
    END IF;

    SELECT count(*) INTO n FROM contractassignment WHERE contract_id = elite_id;
    IF n <> 0 THEN
        RAISE EXCEPTION 'Affectations Élite : %.', n;
    END IF;

    SELECT count(*) INTO n FROM rfa_fusion WHERE contract_id = elite_id;
    IF n <> 0 THEN
        RAISE EXCEPTION 'Fusions Élite : %.', n;
    END IF;

    SELECT count(*) INTO n FROM public.elite_groupe;
    IF n <> 0 THEN
        RAISE EXCEPTION 'Des groupes sont rattachés (%).', n;
    END IF;

    SELECT count(*) INTO n FROM public.elite_groupe_member;
    IF n <> 0 THEN
        RAISE EXCEPTION 'Des membres sont rattachés (%).', n;
    END IF;

    SELECT count(*) INTO n FROM public.elite_platform_ca;
    IF n <> 0 THEN
        RAISE EXCEPTION 'Du CA plateforme est chargé (%).', n;
    END IF;

    SELECT count(*) INTO n FROM public.elite_platform
    WHERE ca_connected IS FALSE
      AND code IN ('DASIR', 'ALLIANCE', 'DCA', 'EXADIS', 'ACR', 'OTTOGO');
    IF n <> 6 THEN
        RAISE EXCEPTION 'Plateformes Élite : % sur 6 sans CA.', n;
    END IF;
END $$;

SELECT c.id, c.name, c.scope::text AS scope, c.is_default, c.is_active,
       c.use_combined_global_rate,
       (c.level_baremes IS NULL) AS sans_niveaux,
       (SELECT count(*) FROM contractrule r WHERE r.contract_id = c.id) AS regles,
       (SELECT count(*) FROM contractassignment a WHERE a.contract_id = c.id) AS affectations
FROM contract c
WHERE c.name = 'Contrat Groupe Élite 2026 (Groupement)';

SELECT code, ca_connected FROM public.elite_platform ORDER BY sort_order;

SELECT
    (SELECT count(*) FROM public.elite_groupe) AS groupes,
    (SELECT count(*) FROM public.elite_groupe_member) AS membres,
    (SELECT count(*) FROM public.elite_platform_ca) AS lignes_ca;
