-- Notes fournisseurs et partenaires (journal d'équipe).
--
-- NE PAS appliquer tant que Martial n'a pas validé cette migration.
-- Le démarrage Railway ne l'exécute pas. Aucune table existante n'est modifiée.
-- En particulier : aucune table adhérent existante, ni les policies déjà en place.
--
-- Nouvelles tables seulement :
--   public.partner_parties
--   public.partner_notes
--   public.partner_note_adherents
--
-- RLS activé. anon et authenticated n'ont aucun droit, et une policy
-- restrictive USING (false) refuse les lignes même si un GRANT est ajouté plus tard.
-- Le backend Railway (rôle postgres) écrit par sa connexion habituelle.
--
-- Retour arrière (efface les notes) :
--   DROP TABLE IF EXISTS public.partner_note_adherents;
--   DROP TABLE IF EXISTS public.partner_notes;
--   DROP TABLE IF EXISTS public.partner_parties;

CREATE TABLE IF NOT EXISTS public.partner_parties (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    party_key text NOT NULL,
    name text NOT NULL,
    kind text NOT NULL,
    created_by_user_id integer,
    created_by_name text,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT partner_parties_key_unique UNIQUE (party_key),
    CONSTRAINT partner_parties_key_check CHECK (party_key ~ '^[A-Z0-9][A-Z0-9_]{0,39}$'),
    CONSTRAINT partner_parties_name_len CHECK (char_length(name) BETWEEN 1 AND 120),
    CONSTRAINT partner_parties_kind_check CHECK (kind IN ('supplier', 'partner'))
);

COMMENT ON TABLE public.partner_parties IS
    'Fournisseurs et partenaires du journal d''équipe. Pas les adhérents.';

CREATE TABLE IF NOT EXISTS public.partner_notes (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    party_id bigint NOT NULL REFERENCES public.partner_parties (id) ON DELETE CASCADE,
    noted_on date NOT NULL,
    author_user_id integer NOT NULL,
    author_name text NOT NULL,
    note_type text NOT NULL,
    body text NOT NULL,
    attachment_url text,
    attachment_name text,
    follow_up_on date,
    follow_up_done boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT partner_notes_type_check CHECK (
        note_type IN ('rendez-vous', 'appel', 'negociation', 'litige', 'info')
    ),
    CONSTRAINT partner_notes_body_len CHECK (char_length(body) BETWEEN 1 AND 8000),
    CONSTRAINT partner_notes_author_len CHECK (char_length(author_name) BETWEEN 1 AND 120),
    CONSTRAINT partner_notes_attachment_len CHECK (
        attachment_url IS NULL OR char_length(attachment_url) <= 500
    )
);

COMMENT ON TABLE public.partner_notes IS
    'Notes d''équipe sur un fournisseur ou un partenaire. L''auteur seul peut modifier ou supprimer.';

CREATE TABLE IF NOT EXISTS public.partner_note_adherents (
    note_id bigint NOT NULL REFERENCES public.partner_notes (id) ON DELETE CASCADE,
    code_union text NOT NULL,
    PRIMARY KEY (note_id, code_union),
    CONSTRAINT partner_note_adherents_code_check CHECK (char_length(code_union) BETWEEN 1 AND 32)
);

COMMENT ON TABLE public.partner_note_adherents IS
    'Codes Union cités par une note. Aucune clé étrangère vers les tables adhérents existantes.';

CREATE INDEX IF NOT EXISTS partner_notes_party_noted_on_idx
    ON public.partner_notes (party_id, noted_on DESC, id DESC);

CREATE INDEX IF NOT EXISTS partner_notes_open_follow_up_idx
    ON public.partner_notes (follow_up_on)
    WHERE follow_up_done = false AND follow_up_on IS NOT NULL;

CREATE INDEX IF NOT EXISTS partner_note_adherents_code_idx
    ON public.partner_note_adherents (code_union);

ALTER TABLE public.partner_parties ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.partner_notes ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.partner_note_adherents ENABLE ROW LEVEL SECURITY;

-- Pas de FORCE : le backend Railway se connecte comme propriétaire de la table
-- (rôle postgres), comme pour login_events. anon et authenticated restent soumis
-- au RLS. Une policy restrictive leur refuse toute ligne.

DROP POLICY IF EXISTS partner_parties_no_api ON public.partner_parties;
CREATE POLICY partner_parties_no_api ON public.partner_parties
    AS RESTRICTIVE
    FOR ALL
    TO anon, authenticated
    USING (false)
    WITH CHECK (false);

DROP POLICY IF EXISTS partner_notes_no_api ON public.partner_notes;
CREATE POLICY partner_notes_no_api ON public.partner_notes
    AS RESTRICTIVE
    FOR ALL
    TO anon, authenticated
    USING (false)
    WITH CHECK (false);

DROP POLICY IF EXISTS partner_note_adherents_no_api ON public.partner_note_adherents;
CREATE POLICY partner_note_adherents_no_api ON public.partner_note_adherents
    AS RESTRICTIVE
    FOR ALL
    TO anon, authenticated
    USING (false)
    WITH CHECK (false);

REVOKE ALL ON TABLE public.partner_parties FROM PUBLIC;
REVOKE ALL ON TABLE public.partner_parties FROM anon;
REVOKE ALL ON TABLE public.partner_parties FROM authenticated;
REVOKE ALL ON TABLE public.partner_notes FROM PUBLIC;
REVOKE ALL ON TABLE public.partner_notes FROM anon;
REVOKE ALL ON TABLE public.partner_notes FROM authenticated;
REVOKE ALL ON TABLE public.partner_note_adherents FROM PUBLIC;
REVOKE ALL ON TABLE public.partner_note_adherents FROM anon;
REVOKE ALL ON TABLE public.partner_note_adherents FROM authenticated;

GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.partner_parties TO service_role;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.partner_parties TO postgres;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.partner_notes TO service_role;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.partner_notes TO postgres;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.partner_note_adherents TO service_role;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.partner_note_adherents TO postgres;

REVOKE ALL ON SEQUENCE public.partner_parties_id_seq FROM PUBLIC;
REVOKE ALL ON SEQUENCE public.partner_parties_id_seq FROM anon;
REVOKE ALL ON SEQUENCE public.partner_parties_id_seq FROM authenticated;
REVOKE ALL ON SEQUENCE public.partner_notes_id_seq FROM PUBLIC;
REVOKE ALL ON SEQUENCE public.partner_notes_id_seq FROM anon;
REVOKE ALL ON SEQUENCE public.partner_notes_id_seq FROM authenticated;

GRANT USAGE, SELECT ON SEQUENCE public.partner_parties_id_seq TO service_role;
GRANT USAGE, SELECT ON SEQUENCE public.partner_parties_id_seq TO postgres;
GRANT USAGE, SELECT ON SEQUENCE public.partner_notes_id_seq TO service_role;
GRANT USAGE, SELECT ON SEQUENCE public.partner_notes_id_seq TO postgres;

-- Catalogue initial. Les ajouts suivants passent par POST /api/partners.
INSERT INTO public.partner_parties (party_key, name, kind)
VALUES
    ('ACR', 'ACR', 'supplier'),
    ('DCA', 'DCA', 'supplier'),
    ('EXADIS', 'EXADIS', 'supplier'),
    ('ALLIANCE', 'Alliance', 'supplier'),
    ('DASIR', 'DASIR', 'supplier'),
    ('OTTOGO', 'Ottogo', 'supplier'),
    ('FUCHS', 'Fuchs', 'supplier'),
    ('TOTAL', 'Total', 'supplier'),
    ('NPS', 'NPS', 'supplier'),
    ('PERALINE', 'Peraline', 'supplier'),
    ('AUTOPUZZ', 'Autopuzz', 'supplier')
ON CONFLICT (party_key) DO NOTHING;
