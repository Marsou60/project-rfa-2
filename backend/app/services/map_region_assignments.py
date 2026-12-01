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
