-- Contrat Groupe Élite 2026 — création additive.
--
-- À exécuter à la main sur le projet Supabase groupement-union-rfa,
-- en une fois, dans l'éditeur SQL (rôle postgres). Ne pas lancer depuis
-- l'application, ni au démarrage Railway.
--
-- Crée :
--   public.elite_groupe, elite_groupe_member, elite_platform, elite_platform_ca
--   un contrat « Contrat Groupe Élite 2026 (Groupement) » et ses 51 règles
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
        WHERE c.name = 'Contrat Groupe Élite 2026 (Groupement)'
    ) THEN
        RAISE EXCEPTION 'Le contrat Élite a déjà des affectations. Aucune écriture.';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM contract c
        JOIN rfa_fusion f ON f.contract_id = c.id
        WHERE c.name = 'Contrat Groupe Élite 2026 (Groupement)'
    ) THEN
        RAISE EXCEPTION 'Une fusion pointe déjà vers le contrat Élite. Aucune écriture.';
    END IF;

    IF EXISTS (
        SELECT 1 FROM contract
        WHERE name = 'Contrat Groupe Élite 2026 (Groupement)'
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
WHERE name IS DISTINCT FROM 'Contrat Groupe Élite 2026 (Groupement)';

CREATE TEMP TABLE _elite_rules_before AS
SELECT r.id, r.contract_id, r.key, r.scope::text AS scope, r.label,
       r.tiers_rfa, r.tiers_bonus, r.tiers, r.bonus_groups
FROM contractrule r
JOIN contract c ON c.id = r.contract_id
WHERE c.name IS DISTINCT FROM 'Contrat Groupe Élite 2026 (Groupement)';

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
    contract_name text NOT NULL DEFAULT 'Contrat Groupe Élite 2026 (Groupement)',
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
    ('DASIR', 'DASIR', 1, false),
    ('ALLIANCE', 'ALLIANCE', 2, false),
    ('DCA', 'DCA', 3, false),
    ('EXADIS', 'EXADIS', 4, false),
    ('ACR', 'ACR', 5, false),
    ('OTTOGO', 'OTTOGO', 6, false)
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
    'Contrat Groupe Élite 2026 (Groupement)',
    'Contrat Groupe Élite 2026, aucun groupe rattaché. CA consolidé du 01/01 au 31/12/2026 sur DASIR, ALLIANCE, DCA, EXADIS, ACR et OTTOGO. Seuil d''accès 500 000 € HT, taux unique dès le premier euro. Remplace RFA et Bonus Union des membres (non activé). Tripartites cumulables. Avoir unique à la tête de groupe au plus tard le 30/07/2027, au prorata du CA. Ne pas définir par défaut et ne pas affecter.',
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
  AND NOT EXISTS (SELECT 1 FROM contract WHERE name = 'Contrat Groupe Élite 2026 (Groupement)')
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
    ('ELITE_CONSOLIDATED', 'GLOBAL', 'CA consolidé — 6 plateformes (DASIR, ALLIANCE, DCA, EXADIS, ACR, OTTOGO)', '[{"min": 500000, "rate": 0.05}, {"min": 600000, "rate": 0.06}, {"min": 700000, "rate": 0.07}, {"min": 800000, "rate": 0.08}, {"min": 900000, "rate": 0.09}, {"min": 1000000, "rate": 0.1}, {"min": 1500000, "rate": 0.11}, {"min": 2000000, "rate": 0.12}]', '[]', NULL::text),
    ('ELITE_TRI_ALLIANCE_DELPHI_FREINAGE_VL', 'TRI', 'ALLIANCE – DELPHI Freinage VL (Premium)', NULL::text, NULL::text, '[{"min": 30000, "rate": 0.025}, {"min": 50000, "rate": 0.04}]'),
    ('ELITE_TRI_ALLIANCE_DELPHI_PSD', 'TRI', 'ALLIANCE – DELPHI PSD (Premium)', NULL::text, NULL::text, '[{"min": 30000, "rate": 0.025}, {"min": 50000, "rate": 0.04}]'),
    ('ELITE_TRI_ALLIANCE_BREMBO_FREINAGE_VL', 'TRI', 'ALLIANCE – BREMBO Freinage VL (Premium)', NULL::text, NULL::text, '[{"min": 30000, "rate": 0.025}, {"min": 50000, "rate": 0.04}]'),
    ('ELITE_TRI_ALLIANCE_SKF_DISTRIBUTION_VL', 'TRI', 'ALLIANCE – SKF Distribution VL (Premium)', NULL::text, NULL::text, '[{"min": 30000, "rate": 0.025}, {"min": 50000, "rate": 0.04}]'),
    ('ELITE_TRI_ALLIANCE_PURFLUX_FILTRATION_VL', 'TRI', 'ALLIANCE – PURFLUX Filtration VL (Premium)', NULL::text, NULL::text, '[{"min": 30000, "rate": 0.025}, {"min": 50000, "rate": 0.04}]'),
    ('ELITE_TRI_ALLIANCE_COOPERS_FIAAM_FILTRATION_VL', 'TRI', 'ALLIANCE – COOPERS FIAAM Filtration VL (Premium)', NULL::text, NULL::text, '[{"min": 30000, "rate": 0.025}, {"min": 50000, "rate": 0.04}]'),
    ('ELITE_TRI_ALLIANCE_GATES_DISTRIBUTION_VL', 'TRI', 'ALLIANCE – GATES Distribution VL (Premium)', NULL::text, NULL::text, '[{"min": 30000, "rate": 0.025}, {"min": 50000, "rate": 0.04}]'),
    ('ELITE_TRI_ALLIANCE_FEBI_PSD', 'TRI', 'ALLIANCE – FEBI PSD (Standard)', NULL::text, NULL::text, '[{"min": 30000, "rate": 0.01}, {"min": 50000, "rate": 0.025}]'),
    ('ELITE_TRI_ALLIANCE_KYB_AMORTISSEURS_VL', 'TRI', 'ALLIANCE – KYB Amortisseurs VL (Standard)', NULL::text, NULL::text, '[{"min": 30000, "rate": 0.01}, {"min": 50000, "rate": 0.025}]'),
    ('ELITE_TRI_ALLIANCE_LUK_EMBRAYAGE', 'TRI', 'ALLIANCE – LUK Embrayage (Standard)', NULL::text, NULL::text, '[{"min": 30000, "rate": 0.01}, {"min": 50000, "rate": 0.025}]'),
    ('ELITE_TRI_ALLIANCE_CEVAM_MT_TRANSMISSIONS', 'TRI', 'ALLIANCE – CEVAM MT / Transmissions (Standard)', NULL::text, NULL::text, '[{"min": 30000, "rate": 0.01}, {"min": 50000, "rate": 0.025}]'),
    ('ELITE_TRI_ALLIANCE_INA_DISTRIBUTION_VL', 'TRI', 'ALLIANCE – INA Distribution VL (Standard)', NULL::text, NULL::text, '[{"min": 30000, "rate": 0.01}, {"min": 50000, "rate": 0.025}]'),
    ('ELITE_TRI_ALLIANCE_MANN_FILTER_FILTRATION_VL', 'TRI', 'ALLIANCE – MANN FILTER Filtration VL (Standard)', NULL::text, NULL::text, '[{"min": 30000, "rate": 0.01}, {"min": 50000, "rate": 0.025}]'),
    ('ELITE_TRI_ALLIANCE_SNR_ROULEMENTS', 'TRI', 'ALLIANCE – SNR Roulements (Standard)', NULL::text, NULL::text, '[{"min": 30000, "rate": 0.01}, {"min": 50000, "rate": 0.025}]'),
    ('ELITE_TRI_ALLIANCE_VALEO_EMBRAYAGE', 'TRI', 'ALLIANCE – VALEO Embrayage (Standard)', NULL::text, NULL::text, '[{"min": 30000, "rate": 0.01}, {"min": 50000, "rate": 0.025}]'),
    ('ELITE_TRI_ALLIANCE_LTM_AMORTISSEURS_VL', 'TRI', 'ALLIANCE – LTM Amortisseurs VL (Standard)', NULL::text, NULL::text, '[{"min": 30000, "rate": 0.01}, {"min": 50000, "rate": 0.025}]'),
    ('ELITE_TRI_ALLIANCE_SASIC_PSD', 'TRI', 'ALLIANCE – SASIC PSD (Standard)', NULL::text, NULL::text, '[{"min": 30000, "rate": 0.01}, {"min": 50000, "rate": 0.025}]'),
    ('ELITE_TRI_ALLIANCE_BOSCH_MT_VL', 'TRI', 'ALLIANCE – BOSCH MT VL (Standard)', NULL::text, NULL::text, '[{"min": 30000, "rate": 0.01}, {"min": 50000, "rate": 0.025}]'),
    ('ELITE_TRI_ALLIANCE_SKF_ROULEMENTS', 'TRI', 'ALLIANCE – SKF Roulements (Basique)', NULL::text, NULL::text, '[{"min": 30000, "rate": 0.005}, {"min": 50000, "rate": 0.01}]'),
    ('ELITE_TRI_ALLIANCE_VALEO_MT_VL', 'TRI', 'ALLIANCE – VALEO MT VL (Basique)', NULL::text, NULL::text, '[{"min": 30000, "rate": 0.005}, {"min": 50000, "rate": 0.01}]'),
    ('ELITE_TRI_ALLIANCE_MECA_FILTER_FILTRATION_VL', 'TRI', 'ALLIANCE – MECA FILTER Filtration VL (Basique)', NULL::text, NULL::text, '[{"min": 30000, "rate": 0.005}, {"min": 50000, "rate": 0.01}]'),
    ('ELITE_TRI_EXADIS_BREMBO_FREINAGE_VL', 'TRI', 'EXADIS – BREMBO Freinage VL (Basique)', NULL::text, NULL::text, '[{"min": 30000, "rate": 0.005}, {"min": 50000, "rate": 0.01}]'),
    ('ELITE_TRI_EXADIS_FERODO_FREINAGE_VL', 'TRI', 'EXADIS – FERODO Freinage VL (Basique)', NULL::text, NULL::text, '[{"min": 30000, "rate": 0.005}, {"min": 50000, "rate": 0.01}]'),
    ('ELITE_TRI_EXADIS_TRW_FREINAGE_VL', 'TRI', 'EXADIS – TRW Freinage VL (Basique)', NULL::text, NULL::text, '[{"min": 30000, "rate": 0.005}, {"min": 50000, "rate": 0.01}]'),
    ('ELITE_TRI_EXADIS_BLUE_PRINT_FREINAGE_VL', 'TRI', 'EXADIS – BLUE PRINT Freinage VL (Basique)', NULL::text, NULL::text, '[{"min": 30000, "rate": 0.005}, {"min": 50000, "rate": 0.01}]'),
    ('ELITE_TRI_EXADIS_LPR_FREINAGE_VL', 'TRI', 'EXADIS – LPR Freinage VL (Basique)', NULL::text, NULL::text, '[{"min": 30000, "rate": 0.005}, {"min": 50000, "rate": 0.01}]'),
    ('ELITE_TRI_EXADIS_PURFLUX_FILTRATION_VL', 'TRI', 'EXADIS – PURFLUX Filtration VL (Basique)', NULL::text, NULL::text, '[{"min": 30000, "rate": 0.005}, {"min": 50000, "rate": 0.01}]'),
    ('ELITE_TRI_EXADIS_WIX_FILTRATION_VL', 'TRI', 'EXADIS – WIX Filtration VL (Basique)', NULL::text, NULL::text, '[{"min": 30000, "rate": 0.005}, {"min": 50000, "rate": 0.01}]'),
    ('ELITE_TRI_EXADIS_MANN_FILTRATION_VL', 'TRI', 'EXADIS – MANN Filtration VL (Basique)', NULL::text, NULL::text, '[{"min": 30000, "rate": 0.005}, {"min": 50000, "rate": 0.01}]'),
    ('ELITE_TRI_EXADIS_GATES_DISTRIBUTION_VL', 'TRI', 'EXADIS – GATES Distribution VL (Basique)', NULL::text, NULL::text, '[{"min": 30000, "rate": 0.005}, {"min": 50000, "rate": 0.01}]'),
    ('ELITE_TRI_EXADIS_HEPU_DISTRIBUTION_VL', 'TRI', 'EXADIS – HEPU Distribution VL (Basique)', NULL::text, NULL::text, '[{"min": 30000, "rate": 0.005}, {"min": 50000, "rate": 0.01}]'),
    ('ELITE_TRI_EXADIS_IPD_DISTRIBUTION_VL', 'TRI', 'EXADIS – IPD Distribution VL (Basique)', NULL::text, NULL::text, '[{"min": 30000, "rate": 0.005}, {"min": 50000, "rate": 0.01}]'),
    ('ELITE_TRI_EXADIS_SNR_DISTRIBUTION_VL', 'TRI', 'EXADIS – SNR Distribution VL (Basique)', NULL::text, NULL::text, '[{"min": 30000, "rate": 0.005}, {"min": 50000, "rate": 0.01}]'),
    ('ELITE_TRI_EXADIS_LUK_EMBRAYAGE', 'TRI', 'EXADIS – LUK Embrayage (Basique)', NULL::text, NULL::text, '[{"min": 30000, "rate": 0.005}, {"min": 50000, "rate": 0.01}]'),
    ('ELITE_TRI_EXADIS_SACHS_EMBRAYAGE', 'TRI', 'EXADIS – SACHS Embrayage (Basique)', NULL::text, NULL::text, '[{"min": 30000, "rate": 0.005}, {"min": 50000, "rate": 0.01}]'),
    ('ELITE_TRI_EXADIS_NRF_THERMIQUE', 'TRI', 'EXADIS – NRF Thermique (Basique)', NULL::text, NULL::text, '[{"min": 30000, "rate": 0.005}, {"min": 50000, "rate": 0.01}]'),
    ('ELITE_TRI_EXADIS_ELRING_ETANCHEITE_MOTEUR', 'TRI', 'EXADIS – ELRING Étanchéité moteur (Basique)', NULL::text, NULL::text, '[{"min": 30000, "rate": 0.005}, {"min": 50000, "rate": 0.01}]'),
    ('ELITE_TRI_ACR_BREMBO_FREINAGE_VL', 'TRI', 'ACR – BREMBO Freinage VL (Basique)', NULL::text, NULL::text, '[{"min": 30000, "rate": 0.005}, {"min": 50000, "rate": 0.01}]'),
    ('ELITE_TRI_ACR_LUK_EMBRAYAGE', 'TRI', 'ACR – LUK Embrayage (Basique)', NULL::text, NULL::text, '[{"min": 30000, "rate": 0.005}, {"min": 50000, "rate": 0.01}]'),
    ('ELITE_TRI_ACR_VALEO_EMBRAYAGE', 'TRI', 'ACR – VALEO Embrayage (Basique)', NULL::text, NULL::text, '[{"min": 30000, "rate": 0.005}, {"min": 50000, "rate": 0.01}]'),
    ('ELITE_TRI_ACR_BOSCH_FREINAGE_VL', 'TRI', 'ACR – BOSCH Freinage VL (Basique)', NULL::text, NULL::text, '[{"min": 30000, "rate": 0.005}, {"min": 50000, "rate": 0.01}]'),
    ('ELITE_TRI_ACR_ABS_FREINAGE_VL', 'TRI', 'ACR – ABS Freinage VL (Basique)', NULL::text, NULL::text, '[{"min": 30000, "rate": 0.005}, {"min": 50000, "rate": 0.01}]'),
    ('ELITE_TRI_ACR_CHAMPION_FREINAGE_VL', 'TRI', 'ACR – CHAMPION Freinage VL (Basique)', NULL::text, NULL::text, '[{"min": 30000, "rate": 0.005}, {"min": 50000, "rate": 0.01}]'),
    ('ELITE_TRI_ACR_FERODO_FREINAGE_VL', 'TRI', 'ACR – FERODO Freinage VL (Basique)', NULL::text, NULL::text, '[{"min": 30000, "rate": 0.005}, {"min": 50000, "rate": 0.01}]'),
    ('ELITE_TRI_ACR_TRW_FREINAGE_VL', 'TRI', 'ACR – TRW Freinage VL (Basique)', NULL::text, NULL::text, '[{"min": 30000, "rate": 0.005}, {"min": 50000, "rate": 0.01}]'),
    ('ELITE_TRI_ACR_BLUPRINT_EMBRAYAGE', 'TRI', 'ACR – BLUPRINT Embrayage (Basique)', NULL::text, NULL::text, '[{"min": 30000, "rate": 0.005}, {"min": 50000, "rate": 0.01}]'),
    ('ELITE_TRI_ACR_SACHS_EMBRAYAGE', 'TRI', 'ACR – SACHS Embrayage (Basique)', NULL::text, NULL::text, '[{"min": 30000, "rate": 0.005}, {"min": 50000, "rate": 0.01}]'),
    ('ELITE_TRI_DCA_NK_TOUTES_FAMILLES', 'TRI', 'DCA – NK toutes familles (Standard)', NULL::text, NULL::text, '[{"min": 30000, "rate": 0.01}, {"min": 50000, "rate": 0.025}]'),
    ('ELITE_TRI_DCA_SASIC_PSD', 'TRI', 'DCA – SASIC PSD (Basique)', NULL::text, NULL::text, '[{"min": 30000, "rate": 0.005}, {"min": 50000, "rate": 0.01}]'),
    ('ELITE_TRI_DCA_DAYCO_DISTRIB_VL', 'TRI', 'DCA – DAYCO Distrib. VL (Basique)', NULL::text, NULL::text, '[{"min": 30000, "rate": 0.005}, {"min": 50000, "rate": 0.01}]')
) AS v(key, scope_name, label, tiers_rfa, tiers_bonus, tiers)
    ON TRUE
WHERE c.name = 'Contrat Groupe Élite 2026 (Groupement)'
  AND NOT EXISTS (
      SELECT 1 FROM contractrule cr
      WHERE cr.contract_id = c.id AND cr.key = v.key
  );

DO $$
DECLARE
    n integer;
    elite_id integer;
BEGIN
    SELECT count(*) INTO n FROM contract WHERE name = 'Contrat Groupe Élite 2026 (Groupement)';
    IF n <> 1 THEN
        RAISE EXCEPTION 'Contrat Élite : % ligne(s), 1 attendue.', n;
    END IF;

    SELECT id INTO elite_id FROM contract WHERE name = 'Contrat Groupe Élite 2026 (Groupement)';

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
    IF n <> 51 THEN
        RAISE EXCEPTION 'Règles Élite : % au lieu de 51.', n;
    END IF;

    SELECT count(*) INTO n FROM contractrule
    WHERE contract_id = elite_id
      AND key = 'ELITE_CONSOLIDATED'
      AND scope::text = 'GLOBAL'
      AND tiers_rfa::jsonb = '[{"min": 500000, "rate": 0.05}, {"min": 600000, "rate": 0.06}, {"min": 700000, "rate": 0.07}, {"min": 800000, "rate": 0.08}, {"min": 900000, "rate": 0.09}, {"min": 1000000, "rate": 0.1}, {"min": 1500000, "rate": 0.11}, {"min": 2000000, "rate": 0.12}]'::jsonb
      AND COALESCE(tiers_bonus::jsonb, '[]'::jsonb) = '[]'::jsonb;
    IF n <> 1 THEN
        RAISE EXCEPTION 'Le palier consolidé Élite est incorrect.';
    END IF;

    SELECT count(*) INTO n
    FROM contractrule
    WHERE contract_id = elite_id
      AND key = 'ELITE_TRI_EXADIS_LUK_EMBRAYAGE'
      AND tiers::jsonb = '[{"min": 30000, "rate": 0.005}, {"min": 50000, "rate": 0.01}]'::jsonb;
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
