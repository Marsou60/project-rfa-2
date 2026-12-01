-- Cergy — réactivation APRÈS le déploiement du code qui connaît
-- TRI_ALLIANCE_DELPHI_FREINAGE_PSD.
--
-- Inverse de 02_rollback.sql. Aucun DELETE.
-- Le contrat 38 doit déjà exister (créé par 01_apply.sql) et être inactif.
-- Ne pas lancer ce script tant que ce code n'est pas en production :
-- sans lui, l'ancien algorithme efface la ligne Delphi Freinage
-- (le nom de la clé combinée commence par TRI_ALLIANCE_DELPHI_FREINAGE_).
--
-- Une transaction. Si l'état n'est pas celui laissé par 02_rollback.sql, rien n'est écrit.

BEGIN;

DO $$
DECLARE
    copy_id integer;
    n integer;
BEGIN
    SELECT count(*) INTO n FROM contract WHERE id = 34 AND name = 'Adhérents 2026' AND is_active IS TRUE;
    IF n <> 1 THEN
        RAISE EXCEPTION 'Contrat 34 actif introuvable. Aucune écriture.';
    END IF;

    SELECT count(*) INTO n FROM contractrule WHERE contract_id = 34;
    IF n <> 73 THEN
        RAISE EXCEPTION 'Le contrat 34 n''a pas 73 règles (%). Aucune écriture.', n;
    END IF;

    SELECT count(*) INTO n FROM contract
    WHERE id = 38 AND name = 'Adhérents 2026 – Cergy (M0041+M0306)' AND is_active IS FALSE;
    IF n <> 1 THEN
        RAISE EXCEPTION 'Le contrat 38 inactif est introuvable. Aucune écriture.';
    END IF;
    copy_id := 38;

    SELECT count(*) INTO n FROM contractrule
    WHERE contract_id = copy_id
      AND key = 'TRI_ALLIANCE_DELPHI_FREINAGE_PSD'
      AND tiers::jsonb = '[{"min": 20000, "rate": 0.04}, {"min": 30000, "rate": 0.06}, {"min": 40000, "rate": 0.08}, {"min": 50000, "rate": 0.09}]'::jsonb;
    IF n <> 1 THEN
        RAISE EXCEPTION 'Le barème Delphi combiné est absent du contrat 38. Aucune écriture.';
    END IF;

    SELECT count(*) INTO n FROM contractrule
    WHERE contract_id = copy_id
      AND key IN ('TRI_ALLIANCE_DELPHI_FREINAGE', 'TRI_ALLIANCE_DELPHI_PSD')
      AND tiers IS NULL;
    IF n <> 2 THEN
        RAISE EXCEPTION 'Freinage ou PSD n''est pas vide sur le contrat 38. Aucune écriture.';
    END IF;

    SELECT count(*) INTO n FROM rfa_fusion WHERE id = 1 AND contract_id = 34;
    IF n <> 1 THEN
        RAISE EXCEPTION 'La fusion 1 n''est pas sur le contrat 34. Aucune écriture.';
    END IF;

    SELECT count(*) INTO n FROM contractassignment
    WHERE id = 35 AND contract_id = 34 AND upper(btrim(target_value)) = 'M0041';
    IF n <> 1 THEN
        RAISE EXCEPTION 'L''affectation 35 n''est pas M0041 → 34. Aucune écriture.';
    END IF;

    SELECT count(*) INTO n FROM contractassignment
    WHERE upper(btrim(target_value)) = 'M0306' AND contract_id = 34;
    IF n <> 1 THEN
        RAISE EXCEPTION 'M0306 n''est pas affecté au contrat 34. Aucune écriture.';
    END IF;

    UPDATE contract
    SET is_active = true, updated_at = now()
    WHERE id = copy_id AND is_active IS FALSE;

    UPDATE rfa_fusion SET contract_id = copy_id WHERE id = 1 AND contract_id = 34;
    UPDATE contractassignment
    SET contract_id = copy_id
    WHERE id = 35 AND contract_id = 34 AND upper(btrim(target_value)) = 'M0041';
    UPDATE contractassignment
    SET contract_id = copy_id
    WHERE upper(btrim(target_value)) = 'M0306' AND contract_id = 34;

    IF (SELECT is_active FROM contract WHERE id = copy_id) IS DISTINCT FROM true THEN
        RAISE EXCEPTION 'Le contrat 38 n''est pas réactivé.';
    END IF;
    IF (SELECT is_default FROM contract WHERE id = copy_id) IS DISTINCT FROM false THEN
        RAISE EXCEPTION 'Le contrat 38 ne doit pas être le contrat par défaut.';
    END IF;
    IF (SELECT contract_id FROM rfa_fusion WHERE id = 1) <> copy_id THEN
        RAISE EXCEPTION 'La fusion 1 ne pointe pas vers 38.';
    END IF;
    IF (SELECT contract_id FROM contractassignment WHERE id = 35) <> copy_id THEN
        RAISE EXCEPTION 'M0041 ne pointe pas vers 38.';
    END IF;
    IF (SELECT contract_id FROM contractassignment WHERE upper(btrim(target_value)) = 'M0306') <> copy_id THEN
        RAISE EXCEPTION 'M0306 ne pointe pas vers 38.';
    END IF;
    IF (SELECT count(*) FROM contractrule WHERE contract_id = 34) <> 73 THEN
        RAISE EXCEPTION 'Le contrat 34 a été modifié.';
    END IF;
END $$;

COMMIT;
