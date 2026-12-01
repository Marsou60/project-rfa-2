"""Couleurs des régions sur la carte. Uniquement visuel.

Le lien région → commercial est un JSON dans AppSettings
(clé ``map_region_assignments``), la table de paramètres déjà partagée
entre les appareils. Rien n'est écrit sur les adhérents : pas de colonne
nouvelle, pas de changement de commercial, pas de RLS.

Les 13 codes sont ceux des régions métropolitaines (INSEE).
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Dict

from sqlmodel import Session, select

from app.models import AppSettings

MAP_REGION_KEY = "map_region_assignments"
MAP_DEPARTMENT_KEY = "map_department_assignments"
MAX_COMMERCIAL_NAME = 80

METRO_REGIONS: Dict[str, str] = {
    "11": "Île-de-France",
    "24": "Centre-Val de Loire",
    "27": "Bourgogne-Franche-Comté",
    "28": "Normandie",
    "32": "Hauts-de-France",
    "44": "Grand Est",
    "52": "Pays de la Loire",
    "53": "Bretagne",
    "75": "Nouvelle-Aquitaine",
    "76": "Occitanie",
    "84": "Auvergne-Rhône-Alpes",
    "93": "Provence-Alpes-Côte d'Azur",
    "94": "Corse",
}



# code département -> (nom, code région). 96 métropolitains, sans l'outre-mer.
METRO_DEPARTMENTS = {
    "01": ("Ain", "84"),
    "02": ("Aisne", "32"),
    "03": ("Allier", "84"),
    "04": ("Alpes-de-Haute-Provence", "93"),
    "05": ("Hautes-Alpes", "93"),
    "06": ("Alpes-Maritimes", "93"),
    "07": ("Ardèche", "84"),
    "08": ("Ardennes", "44"),
    "09": ("Ariège", "76"),
    "10": ("Aube", "44"),
    "11": ("Aude", "76"),
    "12": ("Aveyron", "76"),
    "13": ("Bouches-du-Rhône", "93"),
    "14": ("Calvados", "28"),
    "15": ("Cantal", "84"),
    "16": ("Charente", "75"),
    "17": ("Charente-Maritime", "75"),
    "18": ("Cher", "24"),
    "19": ("Corrèze", "75"),
    "2A": ("Corse-du-Sud", "94"),
    "2B": ("Haute-Corse", "94"),
    "21": ("Côte-d'Or", "27"),
    "22": ("Côtes-d'Armor", "53"),
    "23": ("Creuse", "75"),
    "24": ("Dordogne", "75"),
    "25": ("Doubs", "27"),
    "26": ("Drôme", "84"),
    "27": ("Eure", "28"),
    "28": ("Eure-et-Loir", "24"),
    "29": ("Finistère", "53"),
    "30": ("Gard", "76"),
    "31": ("Haute-Garonne", "76"),
    "32": ("Gers", "76"),
    "33": ("Gironde", "75"),
    "34": ("Hérault", "76"),
    "35": ("Ille-et-Vilaine", "53"),
    "36": ("Indre", "24"),
    "37": ("Indre-et-Loire", "24"),
    "38": ("Isère", "84"),
    "39": ("Jura", "27"),
    "40": ("Landes", "75"),
    "41": ("Loir-et-Cher", "24"),
    "42": ("Loire", "84"),
    "43": ("Haute-Loire", "84"),
    "44": ("Loire-Atlantique", "52"),
    "45": ("Loiret", "24"),
    "46": ("Lot", "76"),
    "47": ("Lot-et-Garonne", "75"),
    "48": ("Lozère", "76"),
    "49": ("Maine-et-Loire", "52"),
    "50": ("Manche", "28"),
    "51": ("Marne", "44"),
    "52": ("Haute-Marne", "44"),
    "53": ("Mayenne", "52"),
    "54": ("Meurthe-et-Moselle", "44"),
    "55": ("Meuse", "44"),
    "56": ("Morbihan", "53"),
    "57": ("Moselle", "44"),
    "58": ("Nièvre", "27"),
    "59": ("Nord", "32"),
    "60": ("Oise", "32"),
    "61": ("Orne", "28"),
    "62": ("Pas-de-Calais", "32"),
    "63": ("Puy-de-Dôme", "84"),
    "64": ("Pyrénées-Atlantiques", "75"),
    "65": ("Hautes-Pyrénées", "76"),
    "66": ("Pyrénées-Orientales", "76"),
    "67": ("Bas-Rhin", "44"),
    "68": ("Haut-Rhin", "44"),
    "69": ("Rhône", "84"),
    "70": ("Haute-Saône", "27"),
    "71": ("Saône-et-Loire", "27"),
    "72": ("Sarthe", "52"),
    "73": ("Savoie", "84"),
    "74": ("Haute-Savoie", "84"),
    "75": ("Paris", "11"),
    "76": ("Seine-Maritime", "28"),
    "77": ("Seine-et-Marne", "11"),
    "78": ("Yvelines", "11"),
    "79": ("Deux-Sèvres", "75"),
    "80": ("Somme", "32"),
    "81": ("Tarn", "76"),
    "82": ("Tarn-et-Garonne", "76"),
    "83": ("Var", "93"),
    "84": ("Vaucluse", "93"),
    "85": ("Vendée", "52"),
    "86": ("Vienne", "75"),
    "87": ("Haute-Vienne", "75"),
    "88": ("Vosges", "44"),
    "89": ("Yonne", "27"),
    "90": ("Territoire de Belfort", "27"),
    "91": ("Essonne", "11"),
    "92": ("Hauts-de-Seine", "11"),
    "93": ("Seine-Saint-Denis", "11"),
    "94": ("Val-de-Marne", "11"),
    "95": ("Val-d'Oise", "11"),
}


def canon_department(code: str) -> str | None:
    raw = str(code or "").strip().upper()
    if raw in {"2A", "2B"}:
        return raw
    if raw.isdigit():
        raw = raw.zfill(2)
    return raw if raw in METRO_DEPARTMENTS else None


def normalize_department_assignments(raw: Any) -> Dict[str, str]:
    """Garde un nom, ou une chaîne vide pour « Aucun ».

    Une clé absente veut dire : reprendre la couleur de la région.
    """
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise RegionAssignmentError("departments doit être un objet")
    cleaned: Dict[str, str] = {}
    for key, value in raw.items():
        code = canon_department(str(key))
        if not code:
            continue
        if value is None:
            continue
        if not isinstance(value, str):
            raise RegionAssignmentError("Le commercial doit être un texte")
        name = " ".join(value.split())
        if len(name) > MAX_COMMERCIAL_NAME:
            raise RegionAssignmentError("Nom de commercial trop long")
        cleaned[code] = name
    return cleaned

class RegionAssignmentError(ValueError):
    """Corps refusé. Les codes inconnus sont ignorés, pas cette erreur."""


def normalize_region_assignments(raw: Any) -> Dict[str, str]:
    """Ne garde que les régions métropolitaines et un nom de commercial court.

    ``None`` ou une chaîne vide retire la région. Un code inconnu est ignoré
    pour qu'un vieux client ne fasse pas échouer toute la carte.
    """
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise RegionAssignmentError("assignments doit être un objet")
    cleaned: Dict[str, str] = {}
    for key, value in raw.items():
        code = str(key).strip()
        if code not in METRO_REGIONS:
            continue
        if value is None:
            continue
        if not isinstance(value, str):
            raise RegionAssignmentError("Le commercial doit être un texte")
        name = " ".join(value.split())
        if not name:
            continue
        if len(name) > MAX_COMMERCIAL_NAME:
            raise RegionAssignmentError("Nom de commercial trop long")
        cleaned[code] = name
    return cleaned


def _parse_stored(value: str | None) -> Dict[str, str]:
    if not value:
        return {}
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError:
        return {}
    try:
        return normalize_region_assignments(parsed)
    except RegionAssignmentError:
        return {}


def read_region_assignments(session: Session) -> Dict[str, str]:
    setting = session.exec(select(AppSettings).where(AppSettings.key == MAP_REGION_KEY)).first()
    if not setting:
        return {}
    return _parse_stored(setting.value)


def write_region_assignments(session: Session, raw: Any) -> Dict[str, str]:
    """Remplace le JSON. N'ouvre aucune autre table."""
    cleaned = normalize_region_assignments(raw)
    payload = json.dumps(cleaned, ensure_ascii=False, sort_keys=True)
    setting = session.exec(select(AppSettings).where(AppSettings.key == MAP_REGION_KEY)).first()
    if setting:
        setting.value = payload
        setting.updated_at = datetime.now(timezone.utc)
    else:
        setting = AppSettings(key=MAP_REGION_KEY, value=payload, updated_at=datetime.now(timezone.utc))
    session.add(setting)
    session.commit()
    session.refresh(setting)
    return cleaned


def _parse_departments(value: str | None) -> Dict[str, str]:
    if not value:
        return {}
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError:
        return {}
    try:
        return normalize_department_assignments(parsed)
    except RegionAssignmentError:
        return {}


def read_department_assignments(session: Session) -> Dict[str, str]:
    setting = session.exec(select(AppSettings).where(AppSettings.key == MAP_DEPARTMENT_KEY)).first()
    if not setting:
        return {}
    return _parse_departments(setting.value)


def write_department_assignments(session: Session, raw: Any) -> Dict[str, str]:
    """Remplace seulement la clé des départements. Ne touche pas aux régions."""
    cleaned = normalize_department_assignments(raw)
    payload = json.dumps(cleaned, ensure_ascii=False, sort_keys=True)
    setting = session.exec(select(AppSettings).where(AppSettings.key == MAP_DEPARTMENT_KEY)).first()
    if setting:
        setting.value = payload
        setting.updated_at = datetime.now(timezone.utc)
    else:
        setting = AppSettings(key=MAP_DEPARTMENT_KEY, value=payload, updated_at=datetime.now(timezone.utc))
    session.add(setting)
    session.commit()
    session.refresh(setting)
    return cleaned


def apply_map_colors(session: Session, payload: Any) -> Dict[str, Any]:
    """Met à jour les clés présentes. Une clé absente laisse la valeur déjà en base.

    L'application déjà en production n'envoie que ``assignments``.
    """
    if not isinstance(payload, dict):
        raise RegionAssignmentError("corps invalide")
    if "assignments" not in payload and "departments" not in payload:
        raise RegionAssignmentError("assignments ou departments requis")
    if "assignments" in payload:
        regions = write_region_assignments(session, payload.get("assignments"))
    else:
        regions = read_region_assignments(session)
    if "departments" in payload:
        departments = write_department_assignments(session, payload.get("departments"))
    else:
        departments = read_department_assignments(session)
    return {"assignments": regions, "departments": departments, "visual_only": True}
