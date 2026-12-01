-- Cergy — retour arrière SANS suppression.
--
-- Remet la fusion 1 et l'affectation 35 (M0041) sur le contrat 34.
-- Pointe l'affectation M0306 vers le contrat 34 (la ligne reste).
-- Désactive la copie (is_active = false). Les règles copiées restent en base.
--
-- Une transaction. Si l'état n'est pas celui laissé par 01_apply.sql, rien n'est écrit.

BEGIN;

DO $$
DECLARE
    copy_id integer;
    n integer;
BEGIN
    SELECT count(*) INTO n FROM contract WHERE id = 34 AND name = 'Adhérents 2026';
    IF n <> 1 THEN
        RAISE EXCEPTION 'Contrat 34 « Adhérents 2026 » introuvable. Aucune écriture.';
    END IF;

    SELECT count(*) INTO n FROM contract
    WHERE name = 'Adhérents 2026 – Cergy (M0041+M0306)' AND id <> 34;
    IF n <> 1 THEN
        RAISE EXCEPTION 'Copie Cergy introuvable ou dupliquée (%). Aucune écriture.', n;
    END IF;

    SELECT id INTO copy_id FROM contract
    WHERE name = 'Adhérents 2026 – Cergy (M0041+M0306)' AND id <> 34;

    SELECT count(*) INTO n FROM rfa_fusion WHERE id = 1 AND contract_id = copy_id;
    IF n <> 1 THEN
        RAISE EXCEPTION 'La fusion 1 ne pointe pas vers la copie Cergy. Aucune écriture.';
    END IF;

    SELECT count(*) INTO n FROM contractassignment
    WHERE id = 35 AND contract_id = copy_id AND upper(btrim(target_value)) = 'M0041';
    IF n <> 1 THEN
        RAISE EXCEPTION 'L''affectation 35 ne pointe pas vers la copie. Aucune écriture.';
    END IF;

    SELECT count(*) INTO n FROM contractassignment
    WHERE upper(btrim(target_value)) = 'M0306' AND contract_id = copy_id;
    IF n <> 1 THEN
        RAISE EXCEPTION 'L''affectation M0306 ne pointe pas vers la copie. Aucune écriture.';
    END IF;

    UPDATE rfa_fusion SET contract_id = 34 WHERE id = 1 AND contract_id = copy_id;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Fusion 1 non réaffectée.';
    END IF;

    UPDATE contractassignment
    SET contract_id = 34
    WHERE id = 35 AND contract_id = copy_id AND upper(btrim(target_value)) = 'M0041';
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Affectation 35 non réaffectée.';
    END IF;

    UPDATE contractassignment
    SET contract_id = 34
    WHERE upper(btrim(target_value)) = 'M0306' AND contract_id = copy_id;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Affectation M0306 non réaffectée.';
    END IF;

    UPDATE contract
    SET is_active = false, updated_at = now()
    WHERE id = copy_id AND name = 'Adhérents 2026 – Cergy (M0041+M0306)';
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Copie Cergy non désactivée.';
    END IF;

    IF (SELECT contract_id FROM rfa_fusion WHERE id = 1) <> 34 THEN
        RAISE EXCEPTION 'La fusion 1 n''est pas revenue sur 34.';
    END IF;
    IF (SELECT contract_id FROM contractassignment WHERE id = 35) <> 34 THEN
        RAISE EXCEPTION 'L''affectation 35 n''est pas revenue sur 34.';
    END IF;
    IF (SELECT contract_id FROM contractassignment WHERE upper(btrim(target_value)) = 'M0306') <> 34 THEN
        RAISE EXCEPTION 'M0306 n''est pas revenu sur 34.';
    END IF;
    IF (SELECT is_active FROM contract WHERE id = copy_id) IS DISTINCT FROM false THEN
        RAISE EXCEPTION 'La copie Cergy est encore active.';
    END IF;
    IF (SELECT count(*) FROM contractrule WHERE contract_id = 34) <> 73 THEN
        RAISE EXCEPTION 'Le contrat 34 n''a plus 73 règles.';
    END IF;
END $$;

COMMIT;
