-- Cergy — contrôle APRÈS application. Lecture seule.
-- Liste les règles Delphi de la copie et les affectations M0041 / M0306 / fusion 1.
-- Attendu : Freinage et PSD vides, une règle combinée 4/6/8/9 %,
-- fusion 1 + M0041 + M0306 sur la copie, copie is_default = false.
-- Le contrat 34 reste à 73 règles, avec 762/763 inchangées.

SELECT 'copy_delphi_rules' AS section,
       c.id AS contract_id,
       c.name,
       c.is_default,
       c.is_active,
       r.key,
       r.label,
       r.tiers
FROM contract c
JOIN contractrule r ON r.contract_id = c.id
WHERE c.name = 'Adhérents 2026 – Cergy (M0041+M0306)'
  AND r.key LIKE 'TRI_ALLIANCE_DELPHI%'
ORDER BY r.key;

SELECT 'assignments' AS section,
       a.id,
       a.target_type::text AS target_type,
       a.target_value,
       a.priority,
       a.contract_id,
       c.name AS contract_name,
       c.is_active
FROM contractassignment a
JOIN contract c ON c.id = a.contract_id
WHERE upper(btrim(a.target_value)) IN ('M0041', 'M0306')
ORDER BY a.target_value;

SELECT 'fusion_1' AS section,
       f.id,
       f.label,
       f.contract_id,
       c.name AS contract_name,
       c.is_default,
       c.is_active,
       (SELECT string_agg(m.code_union, ', ' ORDER BY m.code_union)
        FROM rfa_fusion_member m WHERE m.fusion_id = f.id) AS members
FROM rfa_fusion f
LEFT JOIN contract c ON c.id = f.contract_id
WHERE f.id = 1;

SELECT 'contract_34_unchanged' AS section,
       (SELECT count(*) FROM contractrule WHERE contract_id = 34) AS rules_34,
       (SELECT tiers FROM contractrule WHERE id = 762) AS tiers_762,
       (SELECT tiers FROM contractrule WHERE id = 763) AS tiers_763,
       (SELECT tiers FROM contractrule WHERE id = 756) AS tiers_756;
