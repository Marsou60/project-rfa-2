-- Retour en arrière du carrousel. À n'utiliser que s'il y a au plus UNE pub active
-- (sinon la création de l'index échoue : désactiver les autres d'abord).
BEGIN;
CREATE UNIQUE INDEX IF NOT EXISTS app_announcement_one_active_uidx
    ON public.app_announcement (is_active)
    WHERE is_active;
ALTER TABLE public.app_announcement DROP CONSTRAINT IF EXISTS app_announcement_position_check;
ALTER TABLE public.app_announcement DROP COLUMN IF EXISTS position;
COMMIT;
