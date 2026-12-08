"""
Scripts SQL du Contrat Groupe Élite 2026.

Le texte généré est celui qui est versionné dans backend/sql/.
Aucune fonction de ce module ne se connecte à une base.
"""
from __future__ import annotations

import json
from typing import Optional

from app.services.elite_groupe import (
    ELITE_CONTRACT_NAME,
    ELITE_GROUP_TIERS,
    ELITE_PLATFORMS,
    elite_contract_payload,
    find_tri_rule,
    seed_contract_rules,
)

SQL_DIR_NOTE = "backend/sql/2026-12-08_contrat_groupe_elite"


def _sql_literal(value: Optional[str]) -> str:
    if value is None:
        return "NULL"
    return "'" + value.replace("'", "''") + "'"


def _json_text(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(", ", ": "))


def _json_literal(value) -> str:
    if value is None:
        return "NULL::text"
    return _sql_literal(_json_text(value))


def _rule_values_sql() -> str:
    lines = []
    for rule in seed_contract_rules():
        lines.append(
            "    ("
            + ", ".join(
                (
                    _sql_literal(rule["key"]),
                    _sql_literal(rule["scope"]),
                    _sql_literal(rule["label"]),
                    _json_literal(rule["tiers_rfa"]),
                    _json_literal(rule["tiers_bonus"]),
                    _json_literal(rule["tiers"]),
                )
            )
            + ")"
        )
    return ",\n".join(lines)


def build_apply_sql() -> str:
    name = ELITE_CONTRACT_NAME
    description = elite_contract_payload()["description"]
    name_sql = _sql_literal(name)
    platforms = ",\n".join(
        f"    ({_sql_literal(code)}, {_sql_literal(code)}, {index}, false)"
        for index, code in enumerate(ELITE_PLATFORMS, start=1)
    )
    rule_count = len(seed_contract_rules())
    consolidated_json = _sql_literal(_json_text(ELITE_GROUP_TIERS))
    luk = find_tri_rule("EXADIS", "LUK", "Embrayage")
    luk_json = _sql_literal(_json_text(luk.tiers()))
    return f"""-- Contrat Groupe Élite 2026 — création additive.
--
-- À exécuter à la main sur le projet Supabase groupement-union-rfa,
-- en une fois, dans l'éditeur SQL (rôle postgres). Ne pas lancer depuis
-- l'application, ni au démarrage Railway.
--
-- Crée :
--   public.elite_groupe, elite_groupe_member, elite_platform, elite_platform_ca
--   un contrat « {name} » et ses {rule_count} règles
--   6 plateformes (DASIR, ALLIANCE, DCA, EXADIS, ACR, OTTOGO), CA non branché
--
-- N'insère aucun groupe, aucun membre, aucune affectation, aucune fusion.
-- Ne modifie pas les contrats, règles, affectations ou fusions existants.
-- N'ajoute aucune colonne ailleurs et ne modifie aucune politique RLS déjà en place.
--
-- Idempotent : un second passage ne réécrit pas le contrat s'il est déjà isolé
-- (non défaut, sans level_baremes, sans taux combiné, scope ADHERENT).
-- Annulation : 02_rollback.sql

BEGIN;

DO $$
BEGIN
    IF to_regclass('public.contract') IS NULL
       OR to_regclass('public.contractrule') IS NULL
       OR to_regclass('public.contractassignment') IS NULL
       OR to_regclass('public.rfa_fusion') IS NULL THEN
        RAISE EXCEPTION 'Tables contrat / fusion introuvables. Aucune écriture.';
    END IF;

    IF NOT EXISTS (SELECT 1 FROM contract WHERE scope::text = 'ADHERENT') THEN
        RAISE EXCEPTION 'Aucun contrat ADHERENT pour recopier le type scope. Aucune écriture.';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM contractrule WHERE scope::text = 'GLOBAL') THEN
        RAISE EXCEPTION 'Aucune règle GLOBAL pour recopier le type scope. Aucune écriture.';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM contractrule WHERE scope::text = 'TRI') THEN
        RAISE EXCEPTION 'Aucune règle TRI pour recopier le type scope. Aucune écriture.';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM contract c
        JOIN contractassignment a ON a.contract_id = c.id
        WHERE c.name = {name_sql}
    ) THEN
        RAISE EXCEPTION 'Le contrat Élite a déjà des affectations. Aucune écriture.';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM contract c
        JOIN rfa_fusion f ON f.contract_id = c.id
        WHERE c.name = {name_sql}
    ) THEN
        RAISE EXCEPTION 'Une fusion pointe déjà vers le contrat Élite. Aucune écriture.';
    END IF;

    IF EXISTS (
        SELECT 1 FROM contract
        WHERE name = {name_sql}
          AND (
                is_default IS TRUE
                OR level_baremes IS NOT NULL
                OR use_combined_global_rate IS TRUE
                OR scope::text <> 'ADHERENT'
                OR is_active IS NOT TRUE
              )
    ) THEN
        RAISE EXCEPTION 'Le contrat Élite existe mais n''est plus isolé. Aucune écriture.';
    END IF;
END $$;

CREATE TEMP TABLE _elite_contracts_before AS
SELECT id, name, description, scope::text AS scope, is_default, is_active,
       use_combined_global_rate, level_baremes, marketing_rules
FROM contract
WHERE name IS DISTINCT FROM {name_sql};

CREATE TEMP TABLE _elite_rules_before AS
SELECT r.id, r.contract_id, r.key, r.scope::text AS scope, r.label,
       r.tiers_rfa, r.tiers_bonus, r.tiers, r.bonus_groups
FROM contractrule r
JOIN contract c ON c.id = r.contract_id
WHERE c.name IS DISTINCT FROM {name_sql};

CREATE TEMP TABLE _elite_assign_before AS
SELECT id, contract_id, target_type::text AS target_type, target_value, priority
FROM contractassignment;

CREATE TEMP TABLE _elite_fusion_before AS
SELECT id, contract_id FROM rfa_fusion;

CREATE TEMP TABLE _elite_counts_before (ca bigint, groupes bigint);

DO $$
DECLARE
    ca bigint := 0;
    groupes bigint := 0;
BEGIN
    IF to_regclass('public.elite_platform_ca') IS NOT NULL THEN
        EXECUTE 'SELECT count(*) FROM public.elite_platform_ca' INTO ca;
    END IF;
    IF to_regclass('public.elite_groupe') IS NOT NULL THEN
        EXECUTE 'SELECT count(*) FROM public.elite_groupe' INTO groupes;
    END IF;
    INSERT INTO _elite_counts_before VALUES (ca, groupes);
END $$;

CREATE TABLE IF NOT EXISTS public.elite_groupe (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name text NOT NULL,
    year integer NOT NULL,
    head_code_union text,
    head_raison_sociale text,
    contract_name text NOT NULL DEFAULT {name_sql},
    period_start date NOT NULL,
    period_end date NOT NULL,
    settlement_due date NOT NULL,
    replaces_individual_rfa boolean NOT NULL DEFAULT true,
    activated boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT elite_groupe_name_year_unique UNIQUE (name, year),
    CONSTRAINT elite_groupe_year_check CHECK (year >= 2026 AND year <= 2100),
    CONSTRAINT elite_groupe_period_check CHECK (
        period_start = make_date(year, 1, 1)
        AND period_end = make_date(year, 12, 31)
    ),
    CONSTRAINT elite_groupe_settlement_check CHECK (
        settlement_due = make_date(year + 1, 7, 30)
    ),
    CONSTRAINT elite_groupe_head_code_len CHECK (
        head_code_union IS NULL OR char_length(btrim(head_code_union)) BETWEEN 1 AND 32
    )
);

CREATE INDEX IF NOT EXISTS elite_groupe_year_idx ON public.elite_groupe (year);

COMMENT ON TABLE public.elite_groupe IS
    'Groupes du Contrat Groupe Élite. Vide tant qu''aucun groupe n''est rattaché. Ne remplace pas rfa_fusion.';
COMMENT ON COLUMN public.elite_groupe.activated IS
    'Faux tant que le non-cumul (remplacement des RFA et Bonus individuels) n''est pas décidé. Le script ne passe jamais cette colonne à vrai.';
COMMENT ON COLUMN public.elite_groupe.replaces_individual_rfa IS
    'Le contrat remplace RFA + Bonus Union des membres. Non appliqué tant qu''activated est faux et qu''il n''y a aucun membre.';

CREATE TABLE IF NOT EXISTS public.elite_groupe_member (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    groupe_id bigint NOT NULL REFERENCES public.elite_groupe (id) ON DELETE CASCADE,
    year integer NOT NULL,
    code_union text,
    raison_sociale text,
    ville text,
    siret text,
    is_head boolean NOT NULL DEFAULT false,
    sort_order integer NOT NULL DEFAULT 0,
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT elite_groupe_member_year_check CHECK (year >= 2026 AND year <= 2100),
    CONSTRAINT elite_groupe_member_code_len CHECK (
        code_union IS NULL OR char_length(btrim(code_union)) BETWEEN 1 AND 32
    )
);

CREATE INDEX IF NOT EXISTS elite_groupe_member_groupe_id_idx
    ON public.elite_groupe_member (groupe_id);

CREATE UNIQUE INDEX IF NOT EXISTS elite_groupe_member_code_year_uidx
    ON public.elite_groupe_member (year, upper(btrim(code_union)))
    WHERE code_union IS NOT NULL;

CREATE UNIQUE INDEX IF NOT EXISTS elite_groupe_member_one_head_uidx
    ON public.elite_groupe_member (groupe_id)
    WHERE is_head;

COMMENT ON TABLE public.elite_groupe_member IS
    'Magasins d''un groupe Élite, dont la tête de groupe. Aucune ligne n''est insérée par ce script.';

CREATE TABLE IF NOT EXISTS public.elite_platform (
    code text PRIMARY KEY,
    label text NOT NULL,
    sort_order integer NOT NULL,
    ca_connected boolean NOT NULL DEFAULT false,
    CONSTRAINT elite_platform_code_check CHECK (
        code IN ('DASIR', 'ALLIANCE', 'DCA', 'EXADIS', 'ACR', 'OTTOGO')
    )
);

COMMENT ON TABLE public.elite_platform IS
    'Les 6 plateformes du Contrat Groupe Élite. ca_connected reste faux : aucun CA n''est lu, y compris DASIR et OTTOGO.';

INSERT INTO public.elite_platform (code, label, sort_order, ca_connected)
SELECT v.code, v.label, v.sort_order, v.ca_connected
FROM (
    VALUES
{platforms}
) AS v(code, label, sort_order, ca_connected)
WHERE NOT EXISTS (
    SELECT 1 FROM public.elite_platform p WHERE p.code = v.code
);

CREATE TABLE IF NOT EXISTS public.elite_platform_ca (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    member_id bigint NOT NULL REFERENCES public.elite_groupe_member (id) ON DELETE CASCADE,
    platform text NOT NULL,
    year integer NOT NULL,
    ca_ht numeric(14, 2) NOT NULL DEFAULT 0,
    source text NOT NULL DEFAULT 'external',
    CONSTRAINT elite_platform_ca_member_platform_year UNIQUE (member_id, platform, year),
    CONSTRAINT elite_platform_ca_platform_check CHECK (
        platform IN ('DASIR', 'ALLIANCE', 'DCA', 'EXADIS', 'ACR', 'OTTOGO')
    ),
    CONSTRAINT elite_platform_ca_year_check CHECK (year >= 2026 AND year <= 2100),
    CONSTRAINT elite_platform_ca_nonneg CHECK (ca_ht >= 0),
    CONSTRAINT elite_platform_ca_source_len CHECK (char_length(source) BETWEEN 1 AND 40)
);

COMMENT ON TABLE public.elite_platform_ca IS
    'CA externe par magasin et par plateforme pour le Contrat Groupe Élite. Table laissée vide : DASIR et OTTOGO n''ont pas de chiffre, et les quatre autres ne sont pas repris des contrats existants.';

ALTER TABLE public.elite_groupe ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.elite_groupe_member ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.elite_platform ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.elite_platform_ca ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON TABLE public.elite_groupe FROM PUBLIC;
REVOKE ALL ON TABLE public.elite_groupe FROM anon;
REVOKE ALL ON TABLE public.elite_groupe FROM authenticated;
REVOKE ALL ON TABLE public.elite_groupe_member FROM PUBLIC;
REVOKE ALL ON TABLE public.elite_groupe_member FROM anon;
REVOKE ALL ON TABLE public.elite_groupe_member FROM authenticated;
REVOKE ALL ON TABLE public.elite_platform FROM PUBLIC;
REVOKE ALL ON TABLE public.elite_platform FROM anon;
REVOKE ALL ON TABLE public.elite_platform FROM authenticated;
REVOKE ALL ON TABLE public.elite_platform_ca FROM PUBLIC;
REVOKE ALL ON TABLE public.elite_platform_ca FROM anon;
REVOKE ALL ON TABLE public.elite_platform_ca FROM authenticated;

GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.elite_groupe TO service_role;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.elite_groupe TO postgres;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.elite_groupe_member TO service_role;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.elite_groupe_member TO postgres;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.elite_platform TO service_role;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.elite_platform TO postgres;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.elite_platform_ca TO service_role;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.elite_platform_ca TO postgres;

REVOKE ALL ON SEQUENCE public.elite_groupe_id_seq FROM PUBLIC;
REVOKE ALL ON SEQUENCE public.elite_groupe_id_seq FROM anon;
REVOKE ALL ON SEQUENCE public.elite_groupe_id_seq FROM authenticated;
REVOKE ALL ON SEQUENCE public.elite_groupe_member_id_seq FROM PUBLIC;
REVOKE ALL ON SEQUENCE public.elite_groupe_member_id_seq FROM anon;
REVOKE ALL ON SEQUENCE public.elite_groupe_member_id_seq FROM authenticated;
REVOKE ALL ON SEQUENCE public.elite_platform_ca_id_seq FROM PUBLIC;
REVOKE ALL ON SEQUENCE public.elite_platform_ca_id_seq FROM anon;
REVOKE ALL ON SEQUENCE public.elite_platform_ca_id_seq FROM authenticated;

GRANT USAGE, SELECT ON SEQUENCE public.elite_groupe_id_seq TO service_role;
GRANT USAGE, SELECT ON SEQUENCE public.elite_groupe_id_seq TO postgres;
GRANT USAGE, SELECT ON SEQUENCE public.elite_groupe_member_id_seq TO service_role;
GRANT USAGE, SELECT ON SEQUENCE public.elite_groupe_member_id_seq TO postgres;
GRANT USAGE, SELECT ON SEQUENCE public.elite_platform_ca_id_seq TO service_role;
GRANT USAGE, SELECT ON SEQUENCE public.elite_platform_ca_id_seq TO postgres;

DO $$
BEGIN
    IF pg_get_serial_sequence('contract', 'id') IS NOT NULL THEN
        PERFORM setval(
            pg_get_serial_sequence('contract', 'id'),
            GREATEST((SELECT MAX(id) FROM contract), 1)
        );
    END IF;
    IF pg_get_serial_sequence('contractrule', 'id') IS NOT NULL THEN
        PERFORM setval(
            pg_get_serial_sequence('contractrule', 'id'),
            GREATEST((SELECT MAX(id) FROM contractrule), 1)
        );
    END IF;
END $$;

INSERT INTO contract (
    name, description, scope, is_default, is_active,
    use_combined_global_rate, level_baremes, marketing_rules,
    created_at, updated_at
)
SELECT
    {name_sql},
    {_sql_literal(description)},
    scope,
    false,
    true,
    false,
    NULL,
    NULL,
    now(),
    now()
FROM contract
WHERE scope::text = 'ADHERENT'
  AND NOT EXISTS (SELECT 1 FROM contract WHERE name = {name_sql})
LIMIT 1;

INSERT INTO contractrule (
    contract_id, key, scope, label, tiers_rfa, tiers_bonus, tiers, created_at, updated_at
)
SELECT
    c.id,
    v.key,
    CASE WHEN v.scope_name = 'GLOBAL' THEN g.scope ELSE t.scope END,
    v.label,
    v.tiers_rfa,
    v.tiers_bonus,
    v.tiers,
    now(),
    now()
FROM contract c
CROSS JOIN (SELECT scope FROM contractrule WHERE scope::text = 'GLOBAL' LIMIT 1) g
CROSS JOIN (SELECT scope FROM contractrule WHERE scope::text = 'TRI' LIMIT 1) t
JOIN (
    VALUES
{_rule_values_sql()}
) AS v(key, scope_name, label, tiers_rfa, tiers_bonus, tiers)
    ON TRUE
WHERE c.name = {name_sql}
  AND NOT EXISTS (
      SELECT 1 FROM contractrule cr
      WHERE cr.contract_id = c.id AND cr.key = v.key
  );

DO $$
DECLARE
    n integer;
    elite_id integer;
BEGIN
    SELECT count(*) INTO n FROM contract WHERE name = {name_sql};
    IF n <> 1 THEN
        RAISE EXCEPTION 'Contrat Élite : % ligne(s), 1 attendue.', n;
    END IF;

    SELECT id INTO elite_id FROM contract WHERE name = {name_sql};

    IF EXISTS (
        SELECT 1 FROM contract
        WHERE id = elite_id
          AND (
                is_default IS TRUE
                OR is_active IS NOT TRUE
                OR use_combined_global_rate IS TRUE
                OR level_baremes IS NOT NULL
                OR scope::text <> 'ADHERENT'
              )
    ) THEN
        RAISE EXCEPTION 'Le contrat Élite n''est pas isolé (défaut, niveaux, taux combiné ou scope).';
    END IF;

    SELECT count(*) INTO n FROM contractrule WHERE contract_id = elite_id;
    IF n <> {rule_count} THEN
        RAISE EXCEPTION 'Règles Élite : % au lieu de {rule_count}.', n;
    END IF;

    SELECT count(*) INTO n FROM contractrule
    WHERE contract_id = elite_id
      AND key = 'ELITE_CONSOLIDATED'
      AND scope::text = 'GLOBAL'
      AND tiers_rfa::jsonb = {consolidated_json}::jsonb
      AND COALESCE(tiers_bonus::jsonb, '[]'::jsonb) = '[]'::jsonb;
    IF n <> 1 THEN
        RAISE EXCEPTION 'Le palier consolidé Élite est incorrect.';
    END IF;

    SELECT count(*) INTO n
    FROM contractrule
    WHERE contract_id = elite_id
      AND key = 'ELITE_TRI_EXADIS_LUK_EMBRAYAGE'
      AND tiers::jsonb = {luk_json}::jsonb;
    IF n <> 1 THEN
        RAISE EXCEPTION 'La tripartite LUK Exadis est incorrecte.';
    END IF;

    SELECT count(*) INTO n FROM contractassignment WHERE contract_id = elite_id;
    IF n <> 0 THEN
        RAISE EXCEPTION 'Le contrat Élite a des affectations.';
    END IF;

    SELECT count(*) INTO n FROM rfa_fusion WHERE contract_id = elite_id;
    IF n <> 0 THEN
        RAISE EXCEPTION 'Une fusion pointe vers le contrat Élite.';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM _elite_contracts_before b
        JOIN contract c ON c.id = b.id
        WHERE c.name IS DISTINCT FROM b.name
           OR c.description IS DISTINCT FROM b.description
           OR c.scope::text IS DISTINCT FROM b.scope
           OR c.is_default IS DISTINCT FROM b.is_default
           OR c.is_active IS DISTINCT FROM b.is_active
           OR c.use_combined_global_rate IS DISTINCT FROM b.use_combined_global_rate
           OR c.level_baremes IS DISTINCT FROM b.level_baremes
           OR c.marketing_rules IS DISTINCT FROM b.marketing_rules
    ) THEN
        RAISE EXCEPTION 'Un contrat existant a été modifié.';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM _elite_rules_before b
        JOIN contractrule r ON r.id = b.id
        WHERE r.contract_id IS DISTINCT FROM b.contract_id
           OR r.key IS DISTINCT FROM b.key
           OR r.scope::text IS DISTINCT FROM b.scope
           OR r.label IS DISTINCT FROM b.label
           OR r.tiers_rfa IS DISTINCT FROM b.tiers_rfa
           OR r.tiers_bonus IS DISTINCT FROM b.tiers_bonus
           OR r.tiers IS DISTINCT FROM b.tiers
           OR r.bonus_groups IS DISTINCT FROM b.bonus_groups
    ) THEN
        RAISE EXCEPTION 'Une règle existante a été modifiée.';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM _elite_assign_before b
        JOIN contractassignment a ON a.id = b.id
        WHERE a.contract_id IS DISTINCT FROM b.contract_id
           OR a.target_type::text IS DISTINCT FROM b.target_type
           OR a.target_value IS DISTINCT FROM b.target_value
           OR a.priority IS DISTINCT FROM b.priority
    ) OR (SELECT count(*) FROM contractassignment) <> (SELECT count(*) FROM _elite_assign_before) THEN
        RAISE EXCEPTION 'Une affectation a changé.';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM _elite_fusion_before b
        JOIN rfa_fusion f ON f.id = b.id
        WHERE f.contract_id IS DISTINCT FROM b.contract_id
    ) OR (SELECT count(*) FROM rfa_fusion) <> (SELECT count(*) FROM _elite_fusion_before) THEN
        RAISE EXCEPTION 'Une fusion a changé.';
    END IF;

    IF (SELECT count(*) FROM public.elite_platform) <> 6
       OR (SELECT count(*) FROM public.elite_platform WHERE ca_connected IS TRUE) <> 0
       OR (SELECT count(*) FROM public.elite_platform
           WHERE code IN ('DASIR', 'ALLIANCE', 'DCA', 'EXADIS', 'ACR', 'OTTOGO')) <> 6 THEN
        RAISE EXCEPTION 'Les 6 plateformes Élite ne sont pas en place, ou un CA est marqué branché.';
    END IF;

    IF (SELECT count(*) FROM public.elite_groupe) <> (SELECT groupes FROM _elite_counts_before)
       OR (SELECT count(*) FROM public.elite_platform_ca) <> (SELECT ca FROM _elite_counts_before) THEN
        RAISE EXCEPTION 'Le script a inséré un groupe ou du CA.';
    END IF;

    IF (SELECT count(*) FROM public.elite_groupe_member) <> 0
       AND (SELECT groupes FROM _elite_counts_before) = 0 THEN
        RAISE EXCEPTION 'Le script a inséré des membres.';
    END IF;
END $$;

COMMIT;
"""


def build_rollback_sql() -> str:
    name = _sql_literal(ELITE_CONTRACT_NAME)
    return f"""-- Annule 01_apply.sql.
--
-- Supprime le contrat « {ELITE_CONTRACT_NAME} » (et ses règles) seulement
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
    WHERE c.name = {name};
    IF n <> 0 THEN
        RAISE EXCEPTION 'Affectations présentes sur le contrat Élite (%). Rollback interrompu.', n;
    END IF;

    IF to_regclass('public.rfa_fusion') IS NOT NULL THEN
        SELECT count(*) INTO n
        FROM rfa_fusion f
        JOIN contract c ON c.id = f.contract_id
        WHERE c.name = {name};
        IF n <> 0 THEN
            RAISE EXCEPTION 'Une fusion pointe vers le contrat Élite. Rollback interrompu.';
        END IF;
    END IF;

    IF EXISTS (
        SELECT 1 FROM contract WHERE name = {name} AND is_default IS TRUE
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
    SELECT id FROM contract WHERE name = {name}
);

DELETE FROM contract
WHERE name = {name}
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
    IF EXISTS (SELECT 1 FROM contract WHERE name = {name}) THEN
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
"""


def build_verify_sql() -> str:
    name = _sql_literal(ELITE_CONTRACT_NAME)
    rule_count = len(seed_contract_rules())
    return f"""-- Contrôle après 01_apply.sql. Lecture seule : échoue sans rien écrire
-- si le contrat n'est pas isolé. Ne modifie aucune table.

DO $$
DECLARE
    n integer;
    elite_id integer;
BEGIN
    SELECT count(*) INTO n FROM contract WHERE name = {name};
    IF n <> 1 THEN
        RAISE EXCEPTION 'Contrat Élite introuvable ou dupliqué (%).', n;
    END IF;
    SELECT id INTO elite_id FROM contract WHERE name = {name};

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
    IF n <> {rule_count} THEN
        RAISE EXCEPTION 'Règles Élite : % au lieu de {rule_count}.', n;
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
WHERE c.name = {name};

SELECT code, ca_connected FROM public.elite_platform ORDER BY sort_order;

SELECT
    (SELECT count(*) FROM public.elite_groupe) AS groupes,
    (SELECT count(*) FROM public.elite_groupe_member) AS membres,
    (SELECT count(*) FROM public.elite_platform_ca) AS lignes_ca;
"""


def build_precheck_sql() -> str:
    name = _sql_literal(ELITE_CONTRACT_NAME)
    return f"""-- État avant 01_apply.sql. Lecture seule, ne crée et ne modifie rien.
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
WHERE name = {name};

SELECT count(*) AS contrats_adherents
FROM contract
WHERE scope::text = 'ADHERENT';
"""
