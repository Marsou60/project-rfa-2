# Contrat Groupe Élite 2026

Script additif pour le projet Supabase partagé `groupement-union-rfa`.
Il n'est pas lancé par l'application, ni par Railway, ni par Vercel.

Le démarrage du backend ne crée pas ces tables : `init_db` les exclut de
`create_all`. Tant que ce script n'a pas été exécuté, l'écran
**Groupe Élite 2026** affiche quand même le barème et « Aucun groupe rattaché ».

## Ce que le script fait

- Crée `elite_groupe`, `elite_groupe_member`, `elite_platform`, `elite_platform_ca`.
- Insère les 6 plateformes (DASIR, ALLIANCE, DCA, EXADIS, ACR, OTTOGO) avec `ca_connected = false`.
- Insère le contrat `Contrat Groupe Élite 2026 (Groupement)`, scope adhérent, non défaut, sans `level_baremes`, et ses 51 règles.
- N'insère aucun groupe, aucun membre, aucun CA, aucune affectation, aucune fusion.
- Active le RLS sur les nouvelles tables, sans policy, et retire les droits de `anon` et `authenticated`.
- Vérifie qu'aucun contrat, aucune règle, aucune affectation et aucune fusion existants n'ont changé.

## Ce qu'il ne fait pas

- Pas de colonne sur `nathalie_adherents`.
- Pas de modification des politiques RLS déjà en place.
- Pas de `UPDATE` ni de `DELETE` sur les tables existantes.
- Pas de changement de `GLOBAL_PLATFORMS` (ACR, Alliance, DCA, Exadis).

## Appliquer

1. Ouvrir le SQL editor du projet `groupement-union-rfa` (rôle `postgres`).
2. Lancer `00_precheck.sql`. Avant le premier passage : `contrat_elite = 0` et tables Élite absentes.
3. Lancer `01_apply.sql` en une fois. La transaction échoue entièrement si un garde-fou saute.
4. Lancer `03_verify.sql`. Il doit se terminer sans exception, avec 0 groupe, 0 membre, 0 ligne de CA, 6 plateformes, 0 affectation.

Un second passage de `01_apply.sql` ne réécrit pas le contrat s'il est toujours isolé.

Ne pas cliquer « Définir par défaut » et ne pas créer d'affectation.
Le backend de cette branche refuse les deux, et le résolveur ignore ce contrat même s'il était lié.
Si le script est appliqué avant ce backend, l'ancienne API accepterait encore l'étoile ou une affectation : ne pas le faire. Sans ce clic, aucun résultat existant ne change.

## Annuler

`02_rollback.sql` supprime ce contrat et ses règles, puis les quatre tables, seulement si :

- le contrat n'est pas le défaut ;
- il n'a ni affectation ni fusion ;
- les tables ne contiennent ni groupe ni CA.

Les autres contrats ne sont pas touchés. Une copie créée ensuite dans l'écran Contrats n'est pas effacée.
