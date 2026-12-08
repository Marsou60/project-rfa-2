-- Encart d'ouverture — création additive.
--
-- À exécuter à la main sur le projet Supabase groupement-union-rfa,
-- en une fois, dans l'éditeur SQL (rôle postgres). Ne pas lancer depuis
-- l'application, ni au démarrage Railway.
--
-- Crée :
--   public.app_announcement
--   public.app_announcement_view
--
-- N'insère aucune ligne : aucun encart n'est actif.
-- N'ajoute aucune colonne ailleurs et ne modifie aucune politique RLS déjà en place.
--
-- Le backend Railway se connecte avec le rôle postgres de DATABASE_URL
-- (psycopg2, app/database.py). Ce rôle contourne le RLS. anon et
-- authenticated n'ont aucun droit, et aucune policy n'est créée.
--
-- Idempotent : un second passage ne supprime pas les encarts saisis ensuite.
-- Annulation : 02_rollback.sql

BEGIN;

CREATE TEMP TABLE _encart_counts (annonces bigint, vues bigint);

DO $$
DECLARE
    annonces bigint := 0;
    vues bigint := 0;
BEGIN
    IF to_regclass('public.app_announcement') IS NOT NULL THEN
        EXECUTE 'SELECT count(*) FROM public.app_announcement' INTO annonces;
    END IF;
    IF to_regclass('public.app_announcement_view') IS NOT NULL THEN
        EXECUTE 'SELECT count(*) FROM public.app_announcement_view' INTO vues;
    END IF;
    INSERT INTO _encart_counts VALUES (annonces, vues);
END $$;

CREATE TABLE IF NOT EXISTS public.app_announcement (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    title text NOT NULL,
    body text NOT NULL DEFAULT '',
    benefits jsonb NOT NULL DEFAULT '[]'::jsonb,
    image_url text,
    cta_label text,
    cta_url text,
    countdown_seconds integer NOT NULL DEFAULT 5,
    audience text NOT NULL DEFAULT 'adherents',
    is_active boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT app_announcement_title_len CHECK (char_length(btrim(title)) BETWEEN 1 AND 160),
    CONSTRAINT app_announcement_body_len CHECK (char_length(body) <= 4000),
    CONSTRAINT app_announcement_countdown_check CHECK (countdown_seconds BETWEEN 1 AND 60),
    CONSTRAINT app_announcement_audience_check CHECK (
        audience IN ('union', 'adherents', 'all')
    ),
    CONSTRAINT app_announcement_image_len CHECK (
        image_url IS NULL OR char_length(image_url) BETWEEN 1 AND 500
    ),
    CONSTRAINT app_announcement_cta_pair CHECK (
        (cta_label IS NULL AND cta_url IS NULL)
        OR (
            cta_label IS NOT NULL
            AND cta_url IS NOT NULL
            AND char_length(btrim(cta_label)) BETWEEN 1 AND 80
            AND char_length(btrim(cta_url)) BETWEEN 1 AND 500
        )
    ),
    CONSTRAINT app_announcement_benefits_check CHECK (
        jsonb_typeof(benefits) = 'array'
        AND jsonb_array_length(benefits) <= 4
    )
);

COMMENT ON TABLE public.app_announcement IS
    'Pub plein écran à l''ouverture, une fois par jour et par personne. Vide tant qu''aucune pub n''est saisie. is_active faux par défaut.';
COMMENT ON COLUMN public.app_announcement.audience IS
    'union = administrateurs et commerciaux, adherents = adhérents, all = les trois rôles.';
COMMENT ON COLUMN public.app_announcement.countdown_seconds IS
    'Secondes avant que « Passer » devienne la croix de fermeture.';

CREATE UNIQUE INDEX IF NOT EXISTS app_announcement_one_active_uidx
    ON public.app_announcement (is_active)
    WHERE is_active;

CREATE TABLE IF NOT EXISTS public.app_announcement_view (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    announcement_id bigint NOT NULL REFERENCES public.app_announcement (id) ON DELETE CASCADE,
    user_id integer NOT NULL,
    username text NOT NULL,
    display_name text,
    viewed_on date NOT NULL,
    viewed_at timestamptz,
    channel text NOT NULL,
    dismissed boolean NOT NULL DEFAULT false,
    cta_clicked boolean NOT NULL DEFAULT false,
    cta_clicked_at timestamptz,
    CONSTRAINT app_announcement_view_once_per_day UNIQUE (announcement_id, user_id, viewed_on),
    CONSTRAINT app_announcement_view_channel_check CHECK (channel IN ('web', 'mobile')),
    CONSTRAINT app_announcement_view_username_len CHECK (char_length(btrim(username)) BETWEEN 1 AND 80),
    CONSTRAINT app_announcement_view_display_len CHECK (
        display_name IS NULL OR char_length(display_name) <= 160
    ),
    CONSTRAINT app_announcement_view_dismiss_time CHECK (
        (dismissed IS TRUE AND viewed_at IS NOT NULL)
        OR dismissed IS FALSE
    ),
    CONSTRAINT app_announcement_view_cta_time CHECK (
        (cta_clicked IS TRUE AND cta_clicked_at IS NOT NULL)
        OR cta_clicked IS FALSE
    )
);

COMMENT ON TABLE public.app_announcement_view IS
    'Vue journalière (Europe/Paris) par utilisateur. dismissed = croix après « Passer ». Pas de clé étrangère vers public.user.';

CREATE INDEX IF NOT EXISTS app_announcement_view_announcement_idx
    ON public.app_announcement_view (announcement_id, viewed_on);

ALTER TABLE public.app_announcement ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.app_announcement_view ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON TABLE public.app_announcement FROM PUBLIC;
REVOKE ALL ON TABLE public.app_announcement FROM anon;
REVOKE ALL ON TABLE public.app_announcement FROM authenticated;
REVOKE ALL ON TABLE public.app_announcement_view FROM PUBLIC;
REVOKE ALL ON TABLE public.app_announcement_view FROM anon;
REVOKE ALL ON TABLE public.app_announcement_view FROM authenticated;

GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.app_announcement TO service_role;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.app_announcement TO postgres;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.app_announcement_view TO service_role;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.app_announcement_view TO postgres;

REVOKE ALL ON SEQUENCE public.app_announcement_id_seq FROM PUBLIC;
REVOKE ALL ON SEQUENCE public.app_announcement_id_seq FROM anon;
REVOKE ALL ON SEQUENCE public.app_announcement_id_seq FROM authenticated;
REVOKE ALL ON SEQUENCE public.app_announcement_view_id_seq FROM PUBLIC;
REVOKE ALL ON SEQUENCE public.app_announcement_view_id_seq FROM anon;
REVOKE ALL ON SEQUENCE public.app_announcement_view_id_seq FROM authenticated;

GRANT USAGE, SELECT ON SEQUENCE public.app_announcement_id_seq TO service_role;
GRANT USAGE, SELECT ON SEQUENCE public.app_announcement_id_seq TO postgres;
GRANT USAGE, SELECT ON SEQUENCE public.app_announcement_view_id_seq TO service_role;
GRANT USAGE, SELECT ON SEQUENCE public.app_announcement_view_id_seq TO postgres;

DO $$
DECLARE
    n integer;
BEGIN
    IF to_regclass('public.app_announcement') IS NULL
       OR to_regclass('public.app_announcement_view') IS NULL THEN
        RAISE EXCEPTION 'Les tables encart sont absentes.';
    END IF;

    SELECT count(*) INTO n
    FROM pg_class c
    JOIN pg_namespace ns ON ns.oid = c.relnamespace
    WHERE ns.nspname = 'public'
      AND c.relname IN ('app_announcement', 'app_announcement_view')
      AND c.relrowsecurity;
    IF n <> 2 THEN
        RAISE EXCEPTION 'RLS non actif sur les deux tables encart.';
    END IF;

    SELECT count(*) INTO n
    FROM pg_policies
    WHERE schemaname = 'public'
      AND tablename IN ('app_announcement', 'app_announcement_view');
    IF n <> 0 THEN
        RAISE EXCEPTION 'Une policy RLS a été créée sur les tables encart.';
    END IF;

    IF (SELECT count(*) FROM public.app_announcement) <> (SELECT annonces FROM _encart_counts)
       OR (SELECT count(*) FROM public.app_announcement_view) <> (SELECT vues FROM _encart_counts) THEN
        RAISE EXCEPTION 'Le script a inséré ou supprimé un encart ou une vue.';
    END IF;

    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        IF has_table_privilege('anon', 'public.app_announcement', 'SELECT')
           OR has_table_privilege('anon', 'public.app_announcement_view', 'SELECT') THEN
            RAISE EXCEPTION 'Le rôle anon peut encore lire les tables encart.';
        END IF;
    END IF;

    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        IF has_table_privilege('authenticated', 'public.app_announcement', 'SELECT')
           OR has_table_privilege('authenticated', 'public.app_announcement_view', 'SELECT') THEN
            RAISE EXCEPTION 'Le rôle authenticated peut encore lire les tables encart.';
        END IF;
    END IF;
END $$;

COMMIT;
