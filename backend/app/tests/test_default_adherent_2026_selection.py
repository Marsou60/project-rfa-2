"""
Le défaut 2026 ne doit pas dépendre de l'ordre SQL.

BatchContractResolver prenait le premier contrat avec level_baremes.
Une copie (Cergy) serait alors devenue le contrat de tous les adhérents
sans affectation. On fige : nom exact « Adhérents 2026 », puis is_default,
puis le plus petit id.
"""
from types import SimpleNamespace

from app.models import ContractScope
from app.services.contract_resolver import (
    ADHERENT_2026_NAME,
    select_default_adherent_2026,
)


LEVELS = '[{"id":"CLASSIQUE","minGlobal":25000,"tripartitesEnabled":false}]'


def _c(cid, name, *, is_default=False, level_baremes=None, is_active=True, scope=ContractScope.ADHERENT):
    return SimpleNamespace(
        id=cid,
        name=name,
        is_default=is_default,
        level_baremes=level_baremes,
        is_active=is_active,
        scope=scope,
    )


def test_exact_name_wins_over_lower_id_copy_and_over_is_default():
    standard = _c(34, ADHERENT_2026_NAME, level_baremes=LEVELS, is_default=False)
    # Copie créée après, mais renvoyée en premier par un SELECT sans ORDER BY.
    cergy = _c(
        90,
        "Adhérents 2026 – Cergy (M0041+M0306)",
        level_baremes=LEVELS,
        is_default=False,
    )
    # Un is_default accidentel sur une autre copie ne vole pas le nom exact.
    flagged = _c(12, "Copie 2026", level_baremes=LEVELS, is_default=True)
    chosen = select_default_adherent_2026([cergy, flagged, standard])
    assert chosen is standard
    # L'ordre inverse ne change rien.
    assert select_default_adherent_2026([standard, cergy, flagged]) is standard


def test_without_exact_name_is_default_then_lowest_id():
    low = _c(3, "Copie A", level_baremes=LEVELS, is_default=False)
    high_default = _c(40, "Copie B", level_baremes=LEVELS, is_default=True)
    assert select_default_adherent_2026([low, high_default]) is high_default

    other = _c(8, "Copie C", level_baremes=LEVELS, is_default=False)
    assert select_default_adherent_2026([other, low]) is low


def test_inactive_and_non_adherent_are_ignored():
    inactive = _c(1, ADHERENT_2026_NAME, level_baremes=LEVELS, is_active=False)
    union = _c(2, ADHERENT_2026_NAME, level_baremes=LEVELS, scope=ContractScope.UNION)
    fallback = _c(15, "Seul actif", level_baremes=LEVELS)
    assert select_default_adherent_2026([inactive, union, fallback]) is fallback
    assert select_default_adherent_2026([inactive, union]) is None
