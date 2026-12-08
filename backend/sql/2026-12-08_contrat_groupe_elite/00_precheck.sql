-- État avant 01_apply.sql. Lecture seule, ne crée et ne modifie rien.
-- Le résultat attendu avant le premier passage : contrat_elite = 0,
-- tables_elite toutes fausses. Après passage, utiliser 03_verify.sql.

SELECT
    to_regclass('public.contract') IS NOT NULL AS contract,
    to_regclass('public.contractrule') IS NOT NULL AS contractrule,
    to_regclass('public.contractassignment') IS NOT NULL AS contractassignment,
    to_regclass('public.rfa_fusion') IS NOT NULL AS rfa_fusion,
    to_regclass('public.elite_groupe') IS NOT NULL AS elite_groupe,
    to_regclass('public.elite_groupe_member') IS NOT NULL AS elite_groupe_member,
    to_regclass('public.elite_platform') IS NOT NULL AS elite_platform,
    to_regclass('public.elite_platform_ca') IS NOT NULL AS elite_platform_ca;

SELECT count(*) AS contrat_elite
FROM contract
WHERE name = 'Contrat Groupe Élite 2026 (Groupement)';

SELECT count(*) AS contrats_adherents
FROM contract
WHERE scope::text = 'ADHERENT';
