-- Cergy — contrôle AVANT application. Lecture seule : aucun INSERT, UPDATE, DELETE.
-- À lancer à la main sur la base de production (pas au déploiement).
-- Toutes les lignes doivent avoir ok = true avant 01_apply.sql.
--
-- Attendu (Martial, 1/12/2026) :
--   contrat 34 « Adhérents 2026 », 73 règles
--   règle 762 Delphi Freinage et 763 Delphi PSD inchangées
--     [{min:15000, rate:0.025}, {min:25000, rate:0.04}]
--   règle 756 Delphi toutes familles, vide
--   fusion 1 (Centrale Pièce Auto Cergy) sur le contrat 34, membres M0041 + M0306
--   affectation 35 = M0041 → 34
--   M0306 sans affectation
--   le nom de la copie n'existe pas encore

SELECT check_name, ok, detail
FROM (
    SELECT
        'contract_34_adherents_2026' AS check_name,
        (SELECT count(*) FROM contract WHERE id = 34 AND name = 'Adhérents 2026' AND is_active IS TRUE) = 1 AS ok,
        (SELECT name || ' actif=' || is_active::text || ' defaut=' || is_default::text FROM contract WHERE id = 34) AS detail
    UNION ALL
    SELECT
        'contract_34_has_73_rules',
        (SELECT count(*) FROM contractrule WHERE contract_id = 34) = 73,
        (SELECT count(*)::text FROM contractrule WHERE contract_id = 34)
    UNION ALL
    SELECT
        'rule_762_delphi_freinage',
        (
            SELECT count(*) FROM contractrule
            WHERE id = 762
              AND contract_id = 34
              AND key = 'TRI_ALLIANCE_DELPHI_FREINAGE'
              AND tiers::jsonb = '[{"min": 15000, "rate": 0.025}, {"min": 25000, "rate": 0.04}]'::jsonb
        ) = 1,
        (SELECT key || ' ' || COALESCE(tiers, 'NULL') FROM contractrule WHERE id = 762)
    UNION ALL
    SELECT
        'rule_763_delphi_psd',
        (
            SELECT count(*) FROM contractrule
            WHERE id = 763
              AND contract_id = 34
              AND key = 'TRI_ALLIANCE_DELPHI_PSD'
              AND tiers::jsonb = '[{"min": 15000, "rate": 0.025}, {"min": 25000, "rate": 0.04}]'::jsonb
        ) = 1,
        (SELECT key || ' ' || COALESCE(tiers, 'NULL') FROM contractrule WHERE id = 763)
    UNION ALL
    SELECT
        'rule_756_delphi_all_families_empty',
        (
            SELECT count(*) FROM contractrule
            WHERE id = 756
              AND contract_id = 34
              AND key = 'TRI_ALLIANCE_DELPHI'
              AND (
                    tiers IS NULL
                    OR btrim(tiers) IN ('', 'null')
                    OR replace(btrim(tiers), ' ', '') = '[]'
                  )
        ) = 1,
        (SELECT key || ' tiers=' || COALESCE(tiers, 'NULL') FROM contractrule WHERE id = 756)
    UNION ALL
    SELECT
        'fusion_1_on_contract_34',
        (SELECT count(*) FROM rfa_fusion WHERE id = 1 AND contract_id = 34) = 1,
        (SELECT label || ' contrat=' || contract_id::text FROM rfa_fusion WHERE id = 1)
    UNION ALL
    SELECT
        'fusion_1_members_m0041_m0306',
        (SELECT count(*) FROM rfa_fusion_member WHERE fusion_id = 1) = 2
        AND (SELECT count(*) FROM rfa_fusion_member WHERE fusion_id = 1 AND upper(btrim(code_union)) IN ('M0041', 'M0306')) = 2,
        (SELECT string_agg(code_union, ', ' ORDER BY code_union) FROM rfa_fusion_member WHERE fusion_id = 1)
    UNION ALL
    SELECT
        'assignment_35_m0041_to_34',
        (
            SELECT count(*) FROM contractassignment
            WHERE id = 35
              AND contract_id = 34
              AND upper(btrim(target_type::text)) = 'CODE_UNION'
              AND upper(btrim(target_value)) = 'M0041'
        ) = 1,
        (SELECT target_type::text || ' ' || target_value || ' → ' || contract_id::text FROM contractassignment WHERE id = 35)
    UNION ALL
    SELECT
        'm0306_unassigned',
        (SELECT count(*) FROM contractassignment WHERE upper(btrim(target_value)) = 'M0306') = 0,
        (SELECT count(*)::text FROM contractassignment WHERE upper(btrim(target_value)) = 'M0306')
    UNION ALL
    SELECT
        'cergy_copy_name_absent',
        (SELECT count(*) FROM contract WHERE name = 'Adhérents 2026 – Cergy (M0041+M0306)') = 0,
        (SELECT count(*)::text FROM contract WHERE name = 'Adhérents 2026 – Cergy (M0041+M0306)')
) checks
ORDER BY check_name;
