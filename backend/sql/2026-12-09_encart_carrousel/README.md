# Carrousel de pubs d'ouverture

Migration additive, uniquement sur `public.app_announcement` :

- ajoute `position integer NOT NULL DEFAULT 0` (0 à 9999), numérotée 1, 2, ... dans l'ordre de création ;
- retire l'index unique `app_announcement_one_active_uidx` (« une seule pub active »).

À appliquer AVANT de déployer le backend qui lit `position`.
L'ancien backend reste compatible (il ignore la colonne).

Fichiers : `01_apply.sql` (idempotent), `02_rollback.sql` (exige au plus une pub active), `03_verify.sql` (lecture seule).
Aucune règle RLS, aucune autre table, rien sur les tables de contrats ou d'adhérents.
