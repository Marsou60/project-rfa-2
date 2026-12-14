# Journal fournisseurs et partenaires

Notes d'équipe sur les fournisseurs et les partenaires (pas les adhérents).
Le site admin et la PWA appellent les mêmes routes. L'assistant Pro Union
peut les appeler de la même façon, avec une clé d'API.

FastAPI publie la spec de toute l'API sur `GET /openapi.json` (tag `partenaires`).
L'extrait de ces routes est versionné dans `backend/docs/partner_notes_openapi.json`.

## Qui peut appeler

Seuls les comptes de Julien, Mourad, Malik, Martial et Vanessa.
Le rôle ADMIN ou COMMERCIAL ne suffit pas. Le login de Julien dans
l'application est `RYHAN` (nom affiché « Ryhan Julien ») : il est reconnu
parce que « Julien » est un mot de son nom.

Pour changer la liste sans modifier le code, sur Railway :

```
PARTNER_NOTES_ALLOWED_USERS=julien,mourad,malik,martial,vanessa
```

Comparer l'identifiant (partie avant `@`), un alias, ou un mot du nom affiché.
La valeur remplace la liste par défaut, elle ne s'y ajoute pas.

## Authentification

Session déjà ouverte (site, PWA) :

```
Authorization: Bearer <jeton de /api/auth/login>
```

Client machine (Pro Union) :

```
PARTNER_NOTES_API_KEY=<secret long, généré hors du dépôt>
```

Envoyer la clé dans `X-Api-Key`, ou dans `Authorization: Bearer <clé>`.
Pour créer, modifier ou supprimer, ajouter l'auteur. La note est enregistrée
à son nom, et lui seul peut la modifier ensuite :

```
X-Partner-Notes-Author: Martial
```

La valeur est l'identifiant (`martial`, `RYHAN`) ou le nom affiché
(`Martial`, `Ryhan Julien`). La personne doit déjà avoir un compte actif
et faire partie de la liste autorisée.

Une lecture (liste, recherche, relances) peut se faire avec la clé seule.

## Routes

Préfixe : `/api/partners`.

| Méthode | Chemin | Rôle |
| --- | --- | --- |
| GET | `/access` | `{allowed: true}` ou 403 |
| GET | `` | Liste des fournisseurs et partenaires |
| POST | `` | Créer un fournisseur ou un partenaire |
| GET | `/{key}` | Fiche + fil de notes |
| GET | `/notes` | Recherche |
| GET | `/notes/{id}` | Une note |
| POST | `/{key}/notes` | Créer une note |
| PATCH | `/notes/{id}` | Modifier (auteur seulement) |
| DELETE | `/notes/{id}` | Supprimer (auteur seulement) |
| POST | `/notes/{id}/attachment` | Pièce jointe (auteur seulement) |
| GET | `/follow-ups` | Relances dont la date est atteinte |

`key` est une clé stable : `ACR`, `ALLIANCE`, `FUCHS`. La casse et les
accents sont ignorés à l'écriture.

### Créer un partenaire

```json
POST /api/partners
{ "name": "Bosch", "kind": "partner" }
```

`kind` vaut `supplier` ou `partner`. `key` est facultative.

### Créer une note

```json
POST /api/partners/FUCHS/notes
{
  "noted_on": "2026-12-14",
  "note_type": "negociation",
  "body": "Point tarif 2027, ils reviennent vers nous en janvier.",
  "follow_up_on": "2027-01-15",
  "code_unions": ["M0024", "FX01"]
}
```

`note_type` : `rendez-vous`, `appel`, `negociation` (ou `négociation`), `litige`, `info`.
`noted_on` défaut : aujourd'hui. `follow_up_on` et `code_unions` sont facultatifs.
La note liée à un adhérent apparaît aussi sur sa fiche, pour les mêmes personnes.

### Recherche

`GET /api/partners/notes?party=ACR&code_union=M0024&note_type=appel&date_from=2026-01-01&date_to=2026-12-31&follow_up=open&q=tarif`

`follow_up=open` : une date de relance est posée et pas encore traitée.
`follow_up=due` : cette date est aujourd'hui ou dépassée. C'est ce que
`GET /api/partners/follow-ups` renvoie, et ce que les alertes affichent.

### Modifier

Seul l'auteur. Envoyer uniquement les champs à changer.

```json
PATCH /api/partners/notes/12
{ "follow_up_done": true }
```

`follow_up_on: null` retire la relance. `code_unions` remplace la liste entière.

### Pièce jointe

`POST /api/partners/notes/12/attachment` en `multipart/form-data`, champ `file`.
PDF, JPEG, PNG, WEBP ou GIF, 8 Mo maximum. Le fichier passe par le même
mécanisme que les autres images (`uploads`, bucket Supabase `uploads`,
dossier `partner-notes`).

Ce bucket est public : l'URL n'est pas devinable (nom aléatoire), mais
quiconque l'obtient peut télécharger le fichier. Le texte de la note, lui,
reste derrière l'authentification.

## Réponse d'une fiche

```json
{
  "key": "ACR",
  "name": "ACR",
  "kind": "supplier",
  "note_count": 2,
  "open_follow_ups": 1,
  "figures": {
    "ca": 1200000.0,
    "ca_year": 2026,
    "ca_source": "pure_data",
    "rfa": 48000.0,
    "rfa_source": "import"
  },
  "notes": []
}
```

`ca` vient du cumul Pure Data (ACR, DCA, EXADIS, Alliance), dernière année
importée. `rfa` vient de l'import RFA déjà chargé en mémoire sur le process.
Les deux sont `null` quand l'application n'a pas de chiffre (Fuchs, Total,
NPS, Peraline, Autopuzz, DASIR, Ottogo, ou un partenaire ajouté ensuite).

## Codes

| Code | Sens |
| --- | --- |
| 401 | Jeton ou clé absente / incorrecte |
| 403 | Compte hors liste, ou modification par quelqu'un d'autre que l'auteur |
| 400 | Champ invalide, ou clé d'API sans auteur sur une écriture |
| 404 | Fournisseur ou note inconnue |
| 409 | Clé déjà utilisée |
| 503 | Migration pas encore appliquée |

## Mise en service

1. Appliquer `backend/migrations/20261214_partner_notes.sql` sur Supabase
   `groupement-union-rfa` (nouvelles tables seulement, RLS déjà dans le script).
2. Poser `PARTNER_NOTES_API_KEY` sur le service Railway. La liste des personnes
   n'a pas besoin de variable si les cinq noms par défaut conviennent.
3. Déployer le backend Railway, puis le site Vercel `project-rfa-2`
   et la PWA Vercel construite depuis `mobile/`.

Le process Railway ne lance pas cette migration tout seul.
