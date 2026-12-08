# Encart d'ouverture — à quoi sert Union

Script additif pour le projet Supabase partagé `groupement-union-rfa`.
Il n'est pas lancé par l'application, ni par Railway, ni par Vercel.
Ce dossier n'a pas été exécuté : Martial le lance lui-même dans l'éditeur SQL.

Le démarrage du backend ne crée pas ces tables : `init_db` les exclut de
`create_all`. Tant que ce script n'a pas été exécuté, l'endpoint
« dois-je afficher l'encart aujourd'hui » répond `show: false`. Personne
ne voit la pub tant qu'un encart n'est pas activé, et seulement les rôles
choisis dans `audience`.

## Ce que le script fait

- Crée `app_announcement` et `app_announcement_view`.
- La cible (`audience`) vaut `union` (équipe Union : admin et commercial), `adherents` ou `all`.
- N'insère aucune ligne. Aucune pub n'est active. La fermeture se fait par la croix après « Passer ».
- Active le RLS sur les deux tables, sans policy.
- Retire les droits de `PUBLIC`, `anon` et `authenticated`.
- Donne `SELECT/INSERT/UPDATE/DELETE` à `postgres` et `service_role`.

## Connexion du backend

Railway ouvre une connexion Postgres directe avec l'utilisateur de
`DATABASE_URL` (`app/database.py`, psycopg2). Ce rôle est `postgres`,
propriétaire des tables lorsqu'il exécute ce script. Il contourne le RLS
tant que `FORCE ROW LEVEL SECURITY` n'est pas posé — ce script ne le pose
pas. C'est le même accès que `login_events` et `adherent_positions`.
Le site et la PWA ne parlent pas à ces tables : ils passent par l'API.

## Ce qu'il ne fait pas

- Pas de colonne sur `nathalie_adherents`, ni sur aucune table existante.
- Pas de modification des politiques RLS déjà en place.
- Pas de `UPDATE` ni de `DELETE` sur les tables existantes.
- Pas d'encart actif, pas de vue, pas de changement des calculs RFA.

## Appliquer

1. Ouvrir le SQL editor du projet `groupement-union-rfa` (rôle `postgres`).
2. Lancer `00_precheck.sql`. Avant le premier passage : les deux tables sont absentes.
3. Lancer `01_apply.sql` en une fois. La transaction échoue entièrement si un garde-fou saute.
4. Lancer `03_verify.sql`. Il doit se terminer sans exception, avec 0 encart et 0 vue.

Un second passage de `01_apply.sql` ne réécrit pas les encarts déjà saisis.

Ensuite seulement : déployer le backend, puis le front web, puis la PWA.
Sans le front, les tables restent muettes. Sans le SQL, le front n'affiche rien.

## Annuler

`02_rollback.sql` supprime uniquement `app_announcement_view` puis
`app_announcement`, y compris les encarts et l'historique de vues.
Aucune autre table n'est touchée.
