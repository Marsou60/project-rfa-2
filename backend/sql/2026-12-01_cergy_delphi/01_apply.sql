-- Cergy — création du contrat « Adhérents 2026 – Cergy (M0041+M0306) ».
--
-- UNE transaction. Si un garde-fou échoue, rien n'est écrit.
-- Ne pas lancer depuis l'application : exécution manuelle, après le déploiement
-- du code qui sait calculer TRI_ALLIANCE_DELPHI_FREINAGE_PSD.
--
-- Fait :
--   copie du contrat 34 (is_default = false), 73 règles recopiées
--   Delphi Freinage et Delphi PSD vidés sur la copie (pas de double compte)
--   ajout du barème combiné Freinage + PSD
--     20 000 € = 4 %, 30 000 € = 6 %, 40 000 € = 8 %, 50 000 € = 9 %
--   fusion 1, affectation 35 (M0041) et nouvelle affectation M0306 (priorité 100)
--     pointent vers la copie
-- Ne fait pas : DELETE, ni modification des règles 762/763, ni des autres contrats.
-- Annulation : 02_rollback.sql (désactive la copie, ne supprime rien).

BEGIN;

DO $$
DECLARE
    n integer;
BEGIN
    SELECT count(*) INTO n FROM contract
    WHERE id = 34 AND name = 'Adhérents 2026' AND is_active IS TRUE;
    IF n <> 1 THEN
        RAISE EXCEPTION 'Contrat 34 « Adhérents 2026 » actif introuvable (%). Aucune écriture.', n;
    END IF;

    SELECT count(*) INTO n FROM contractrule WHERE contract_id = 34;
    IF n <> 73 THEN
        RAISE EXCEPTION 'Le contrat 34 a % règles, 73 attendues. Aucune écriture.', n;
    END IF;

    SELECT count(*) INTO n FROM contractrule
    WHERE id = 762 AND contract_id = 34 AND key = 'TRI_ALLIANCE_DELPHI_FREINAGE'
      AND tiers::jsonb = '[{"min": 15000, "rate": 0.025}, {"min": 25000, "rate": 0.04}]'::jsonb;
    IF n <> 1 THEN
        RAISE EXCEPTION 'Règle 762 Delphi Freinage inattendue. Aucune écriture.';
    END IF;

    SELECT count(*) INTO n FROM contractrule
    WHERE id = 763 AND contract_id = 34 AND key = 'TRI_ALLIANCE_DELPHI_PSD'
      AND tiers::jsonb = '[{"min": 15000, "rate": 0.025}, {"min": 25000, "rate": 0.04}]'::jsonb;
    IF n <> 1 THEN
        RAISE EXCEPTION 'Règle 763 Delphi PSD inattendue. Aucune écriture.';
    END IF;

    SELECT count(*) INTO n FROM contractrule
    WHERE id = 756 AND contract_id = 34 AND key = 'TRI_ALLIANCE_DELPHI'
      AND (
            tiers IS NULL
            OR btrim(tiers) IN ('', 'null')
            OR replace(btrim(tiers), ' ', '') = '[]'
          );
    IF n <> 1 THEN
        RAISE EXCEPTION 'Règle 756 Delphi toutes familles non vide. Aucune écriture.';
    END IF;

    SELECT count(*) INTO n FROM rfa_fusion WHERE id = 1 AND contract_id = 34;
    IF n <> 1 THEN
        RAISE EXCEPTION 'La fusion 1 n''est pas sur le contrat 34. Aucune écriture.';
    END IF;

    SELECT count(*) INTO n FROM rfa_fusion_member WHERE fusion_id = 1;
    IF n <> 2 THEN
        RAISE EXCEPTION 'La fusion 1 n''a pas exactement 2 membres (%). Aucune écriture.', n;
    END IF;

    SELECT count(*) INTO n FROM rfa_fusion_member
    WHERE fusion_id = 1 AND upper(btrim(code_union)) IN ('M0041', 'M0306');
    IF n <> 2 THEN
        RAISE EXCEPTION 'La fusion 1 n''est pas M0041 + M0306. Aucune écriture.';
    END IF;

    SELECT count(*) INTO n FROM contractassignment
    WHERE id = 35 AND contract_id = 34
      AND upper(btrim(target_type::text)) = 'CODE_UNION'
      AND upper(btrim(target_value)) = 'M0041';
    IF n <> 1 THEN
        RAISE EXCEPTION 'L''affectation 35 n''est pas M0041 → 34. Aucune écriture.';
    END IF;

    SELECT count(*) INTO n FROM contractassignment WHERE upper(btrim(target_value)) = 'M0306';
    IF n <> 0 THEN
        RAISE EXCEPTION 'M0306 a déjà une affectation (%). Aucune écriture.', n;
    END IF;

    SELECT count(*) INTO n FROM contract
    WHERE name = 'Adhérents 2026 – Cergy (M0041+M0306)';
    IF n <> 0 THEN
        RAISE EXCEPTION 'La copie Cergy existe déjà. Aucune écriture.';
    END IF;
END $$;

-- Réaligne les séquences sur MAX(id) pour éviter un UniqueViolation.
-- setval n'est pas annulé par un ROLLBACK ; le caler sur MAX(id) reste sûr.
SELECT setval(pg_get_serial_sequence('contract', 'id'), GREATEST((SELECT MAX(id) FROM contract), 1));
SELECT setval(pg_get_serial_sequence('contractrule', 'id'), GREATEST((SELECT MAX(id) FROM contractrule), 1));
SELECT setval(pg_get_serial_sequence('contractassignment', 'id'), GREATEST((SELECT MAX(id) FROM contractassignment), 1));

CREATE TEMP TABLE _cergy_rules34 AS
SELECT id, contract_id, key, scope::text AS scope, label, tiers_rfa, tiers_bonus, tiers, bonus_groups
FROM contractrule
WHERE contract_id = 34;

CREATE TEMP TABLE _cergy_contract34 AS
SELECT id, name, description, scope::text AS scope, is_default, is_active,
       use_combined_global_rate, level_baremes, marketing_rules
FROM contract
WHERE id = 34;

CREATE TEMP TABLE _cergy_assign_before AS
SELECT id, contract_id, target_type::text AS target_type, target_value, priority
FROM contractassignment;

CREATE TEMP TABLE _cergy_fusion_before AS
SELECT id, contract_id FROM rfa_fusion;

CREATE TEMP TABLE _cergy_new (id integer);

WITH inserted AS (
    INSERT INTO contract (
        name, description, scope, is_default, is_active,
        use_combined_global_rate, level_baremes, marketing_rules,
        created_at, updated_at
    )
    SELECT
        'Adhérents 2026 – Cergy (M0041+M0306)',
        description,
        scope,
        false,
        true,
        use_combined_global_rate,
        level_baremes,
        marketing_rules,
        now(),
        now()
    FROM contract
    WHERE id = 34
    RETURNING id
)
INSERT INTO _cergy_new SELECT id FROM inserted;

INSERT INTO contractrule (
    contract_id, key, scope, label,
    tiers_rfa, tiers_bonus, tiers, bonus_groups,
    created_at, updated_at
)
SELECT
    (SELECT id FROM _cergy_new),
    key,
    scope,
    label,
    tiers_rfa,
    tiers_bonus,
    CASE
        WHEN key IN ('TRI_ALLIANCE_DELPHI_FREINAGE', 'TRI_ALLIANCE_DELPHI_PSD') THEN NULL
        ELSE tiers
    END,
    bonus_groups,
    now(),
    now()
FROM contractrule
WHERE contract_id = 34;

INSERT INTO contractrule (
    contract_id, key, scope, label, tiers, created_at, updated_at
)
SELECT
    (SELECT id FROM _cergy_new),
    'TRI_ALLIANCE_DELPHI_FREINAGE_PSD',
    scope,
    'ALLIANCE – Delphi Freinage + PSD',
    '[{"min": 20000, "rate": 0.04}, {"min": 30000, "rate": 0.06}, {"min": 40000, "rate": 0.08}, {"min": 50000, "rate": 0.09}]',
    now(),
    now()
FROM contractrule
WHERE id = 762;

UPDATE rfa_fusion
SET contract_id = (SELECT id FROM _cergy_new)
WHERE id = 1 AND contract_id = 34;

UPDATE contractassignment
SET contract_id = (SELECT id FROM _cergy_new)
WHERE id = 35
  AND contract_id = 34
  AND upper(btrim(target_value)) = 'M0041';

INSERT INTO contractassignment (contract_id, target_type, target_value, priority, created_at)
SELECT (SELECT id FROM _cergy_new), target_type, 'M0306', 100, now()
FROM contractassignment
WHERE id = 35;

DO $$
DECLARE
    new_id integer;
    n integer;
BEGIN
    SELECT id INTO new_id FROM _cergy_new;
    IF new_id IS NULL OR new_id = 34 THEN
        RAISE EXCEPTION 'Identifiant de la copie Cergy invalide.';
    END IF;

    SELECT count(*) INTO n FROM contract
    WHERE id = new_id
      AND name = 'Adhérents 2026 – Cergy (M0041+M0306)'
      AND is_default IS FALSE
      AND is_active IS TRUE
      AND level_baremes IS NOT DISTINCT FROM (SELECT level_baremes FROM _cergy_contract34)
      AND use_combined_global_rate IS NOT DISTINCT FROM (SELECT use_combined_global_rate FROM _cergy_contract34);
    IF n <> 1 THEN
        RAISE EXCEPTION 'La copie Cergy n''est pas conforme (défaut, barème de niveaux).';
    END IF;

    SELECT count(*) INTO n FROM contractrule WHERE contract_id = new_id;
    IF n <> 74 THEN
        RAISE EXCEPTION 'La copie a % règles, 74 attendues (73 + Delphi combiné).', n;
    END IF;

    SELECT count(*) INTO n FROM contractrule
    WHERE contract_id = new_id
      AND key IN ('TRI_ALLIANCE_DELPHI_FREINAGE', 'TRI_ALLIANCE_DELPHI_PSD')
      AND tiers IS NULL;
    IF n <> 2 THEN
        RAISE EXCEPTION 'Freinage et PSD n''ont pas été vidés sur la copie.';
    END IF;

    SELECT count(*) INTO n FROM contractrule
    WHERE contract_id = new_id
      AND key = 'TRI_ALLIANCE_DELPHI_FREINAGE_PSD'
      AND label = 'ALLIANCE – Delphi Freinage + PSD'
      AND tiers::jsonb = '[{"min": 20000, "rate": 0.04}, {"min": 30000, "rate": 0.06}, {"min": 40000, "rate": 0.08}, {"min": 50000, "rate": 0.09}]'::jsonb;
    IF n <> 1 THEN
        RAISE EXCEPTION 'Le barème Delphi combiné de la copie est incorrect.';
    END IF;

    SELECT count(*) INTO n FROM contractrule WHERE contract_id = 34;
    IF n <> 73 THEN
        RAISE EXCEPTION 'Le contrat 34 n''a plus 73 règles.';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM _cergy_rules34 b
        JOIN contractrule r ON r.id = b.id
        WHERE r.contract_id IS DISTINCT FROM b.contract_id
           OR r.key IS DISTINCT FROM b.key
           OR r.tiers IS DISTINCT FROM b.tiers
           OR r.tiers_rfa IS DISTINCT FROM b.tiers_rfa
           OR r.tiers_bonus IS DISTINCT FROM b.tiers_bonus
           OR r.label IS DISTINCT FROM b.label
    ) THEN
        RAISE EXCEPTION 'Une règle du contrat 34 a changé (762/763 compris).';
    END IF;

    IF EXISTS (
        SELECT 1 FROM contract c
        JOIN _cergy_contract34 b ON b.id = c.id
        WHERE c.name IS DISTINCT FROM b.name
           OR c.is_default IS DISTINCT FROM b.is_default
           OR c.is_active IS DISTINCT FROM b.is_active
           OR c.level_baremes IS DISTINCT FROM b.level_baremes
           OR c.description IS DISTINCT FROM b.description
    ) THEN
        RAISE EXCEPTION 'Le contrat 34 a été modifié.';
    END IF;

    SELECT count(*) INTO n FROM rfa_fusion WHERE id = 1 AND contract_id = new_id;
    IF n <> 1 THEN
        RAISE EXCEPTION 'La fusion 1 ne pointe pas vers la copie.';
    END IF;

    IF EXISTS (
        SELECT 1 FROM rfa_fusion f
        JOIN _cergy_fusion_before b ON b.id = f.id
        WHERE f.id <> 1 AND f.contract_id IS DISTINCT FROM b.contract_id
    ) THEN
        RAISE EXCEPTION 'Une autre fusion a changé de contrat.';
    END IF;

    SELECT count(*) INTO n FROM contractassignment
    WHERE id = 35 AND contract_id = new_id AND upper(btrim(target_value)) = 'M0041';
    IF n <> 1 THEN
        RAISE EXCEPTION 'L''affectation 35 ne pointe pas vers la copie.';
    END IF;

    SELECT count(*) INTO n FROM contractassignment
    WHERE upper(btrim(target_value)) = 'M0306'
      AND contract_id = new_id
      AND priority = 100
      AND upper(btrim(target_type::text)) = 'CODE_UNION';
    IF n <> 1 THEN
        RAISE EXCEPTION 'L''affectation M0306 est absente ou incorrecte.';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM _cergy_assign_before b
        JOIN contractassignment a ON a.id = b.id
        WHERE a.id <> 35
          AND a.contract_id IS DISTINCT FROM b.contract_id
    ) THEN
        RAISE EXCEPTION 'Une affectation autre que M0041 a été déplacée.';
    END IF;

    SELECT count(*) INTO n FROM contractassignment WHERE contract_id = new_id;
    IF n <> 2 THEN
        RAISE EXCEPTION 'La copie a % affectations, 2 attendues (M0041 et M0306).', n;
    END IF;
END $$;

COMMIT;
