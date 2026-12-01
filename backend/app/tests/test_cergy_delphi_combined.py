"""
Assiette Delphi Freinage + PSD (Cergy) et non-régression du contrat 34.

Le contrat standard continue de rémunérer Freinage et PSD séparément.
La clé combinée n'existe pas dans le récap Pure Data (sinon le CA tri
serait compté deux fois) et n'est émise que si le contrat a des paliers.
"""
import inspect
import json
from pathlib import Path
from types import SimpleNamespace

from app.core.fields import (
    COMBINED_TRI_BASES,
    get_editor_tri_fields,
    get_field_by_key,
    get_tri_fields,
    tri_ca_for_key,
)
from app.models import RuleScope
from app.services.contract_json_importer import import_contracts_from_json
from app.services.pure_data_rfa_parser import compute_recap_ca_from_rows
from app.services.rfa_calculator import calculate_rfa, superseded_legacy_tri_keys
from app.services.tier_engine import compute_tier

COMBINED_KEY = "TRI_ALLIANCE_DELPHI_FREINAGE_PSD"
FREINAGE = "TRI_ALLIANCE_DELPHI_FREINAGE"
PSD = "TRI_ALLIANCE_DELPHI_PSD"
LEGACY = "TRI_ALLIANCE_DELPHI"
CERGY_TIERS = [
    {"min": 20000, "rate": 0.04},
    {"min": 30000, "rate": 0.06},
    {"min": 40000, "rate": 0.08},
    {"min": 50000, "rate": 0.09},
]
CERGY_LABEL = "ALLIANCE – Delphi Freinage + PSD"

_JSON = Path(__file__).resolve().parents[2] / "contracts" / "contrat_adherent_2026.json"


def _rule(key, tiers, label=None):
    return SimpleNamespace(
        key=key,
        label=label or key,
        scope=RuleScope.TRI,
        tiers=json.dumps(tiers) if tiers else None,
        tiers_rfa=None,
        tiers_bonus=None,
    )


def _load_standard():
    data = json.loads(_JSON.read_text(encoding="utf-8"))
    contract_data = data["contracts"][0]
    contract = SimpleNamespace(
        id=34,
        name=contract_data["name"],
        use_combined_global_rate=False,
        level_baremes=json.dumps(contract_data["levelBaremes"]),
    )
    rules = {}
    for key, payload in contract_data["triRules"].items():
        rules[key] = _rule(key, payload.get("tiers") or [], key)
    # Règle 756 en production : Delphi toutes familles, vide, à ignorer.
    rules[LEGACY] = _rule(LEGACY, [], "ALLIANCE – Delphi")
    return contract, rules


def _recap(freinage, psd, **extra_tri):
    tri = {key: 0.0 for key in get_tri_fields()}
    tri[FREINAGE] = float(freinage)
    tri[PSD] = float(psd)
    tri[LEGACY] = float(freinage) + float(psd)
    tri.update(extra_tri)
    return {
        "global": {
            "GLOBAL_ACR": 80000.0,
            "GLOBAL_ALLIANCE": 120000.0,
            "GLOBAL_DCA": 30000.0,
            "GLOBAL_EXADIS": 20000.0,
        },
        "tri": tri,
    }


def _signature(result):
    tri = tuple(
        (key, row["ca"], row["rate"], row["value"], row["label"])
        for key, row in sorted(result["tri"].items())
    )
    glob = tuple(
        (
            key,
            row["ca"],
            row["rfa"]["rate"],
            row["rfa"]["value"],
            row["bonus"]["rate"],
            row["bonus"]["value"],
        )
        for key, row in sorted(result["global"].items())
    )
    return tri, glob, result["totals"]["tri_total"], result["totals"]["grand_total"]


def test_combined_key_is_not_a_pure_data_column():
    """L'import Adhérents 2026 ne doit pas créer cette règle sur le contrat 34."""
    assert COMBINED_KEY not in get_tri_fields()
    assert COMBINED_KEY in get_editor_tri_fields()
    assert get_field_by_key(COMBINED_KEY)[1] == CERGY_LABEL
    source = inspect.getsource(import_contracts_from_json)
    assert "for key in get_tri_fields()" in source
    assert "get_editor_tri_fields" not in source
    stored = json.loads(_JSON.read_text(encoding="utf-8"))
    assert COMBINED_KEY not in stored["contracts"][0]["triRules"]


def test_parser_does_not_store_combined_ca():
    rows = [
        {
            "fournisseur": "ALLIANCE",
            "marque": "DELPHI",
            "famille": "FREINAGE",
            "sous_famille": "PLAQUETTE",
            "ca": 18000,
        },
        {
            "fournisseur": "ALLIANCE",
            "marque": "DELPHI",
            "famille": "SUSPENSION ET DIRECTION",
            "sous_famille": "ROTULE",
            "ca": 12000,
        },
    ]
    recap = compute_recap_ca_from_rows(rows)
    assert COMBINED_KEY not in recap["tri"]
    assert recap["tri"][FREINAGE] == 18000.0
    assert recap["tri"][PSD] == 12000.0
    assert tri_ca_for_key(COMBINED_KEY, recap["tri"]) == 30000.0


def test_contract_34_results_unchanged_on_fixture():
    """
    Résultat du barème Adhérents 2026 (contrat 34) sur un jeu fixé.
    Freinage et PSD restent séparés ; la clé combinée n'apparaît pas.
    """
    contract, rules = _load_standard()
    recap = _recap(18000, 12000, TRI_ALLIANCE_BREMBO_FREINAGE=26000)
    result = calculate_rfa(recap, contract=contract, contract_rules=rules, year=2026)

    assert COMBINED_KEY not in result["tri"]
    assert LEGACY not in result["tri"]
    assert result["contract_level"]["id"] == "SILVER"

    freinage = result["tri"][FREINAGE]
    assert freinage["ca"] == 18000.0
    assert freinage["rate"] == 0.025
    assert freinage["value"] == 450.0
    psd = result["tri"][PSD]
    assert psd["ca"] == 12000.0
    assert psd["rate"] == 0.0
    assert psd["value"] == 0.0
    brembo = result["tri"]["TRI_ALLIANCE_BREMBO_FREINAGE"]
    assert brembo["rate"] == 0.04
    assert brembo["value"] == round(26000 * 0.04, 2)

    # Chaque ligne = palier de SA propre assiette (pas la somme Freinage+PSD).
    for key, rule in rules.items():
        if key in (LEGACY,):
            continue
        tiers = json.loads(rule.tiers) if rule.tiers else []
        own = compute_tier(recap["tri"].get(key, 0.0), tiers)
        assert result["tri"][key]["ca"] == recap["tri"].get(key, 0.0)
        assert result["tri"][key]["rate"] == own["rate"]
        assert result["tri"][key]["value"] == own["value"]

    alliance = result["global"]["GLOBAL_ALLIANCE"]
    assert alliance["rfa"]["rate"] == 0.035
    assert alliance["bonus"]["rate"] == 0.02
    assert alliance["rfa"]["value"] == round(120000 * 0.035, 2)
    assert result["global"]["GLOBAL_EXADIS"]["rfa"]["rate"] == 0.0

    # Deux passages : signature stable (pas de clé fantôme).
    again = calculate_rfa(recap, contract=contract, contract_rules=rules, year=2026)
    assert _signature(result) == _signature(again)
    assert result["totals"]["tri_total"] == round(
        sum(row["value"] for row in result["tri"].values()), 2
    )


def _cergy_rules(base_rules):
    rules = dict(base_rules)
    rules[FREINAGE] = _rule(FREINAGE, [], "ALLIANCE – Delphi Freinage")
    rules[PSD] = _rule(PSD, [], "ALLIANCE – Delphi PSD")
    rules[LEGACY] = _rule(LEGACY, [], "ALLIANCE – Delphi")
    rules[COMBINED_KEY] = _rule(COMBINED_KEY, CERGY_TIERS, CERGY_LABEL)
    return rules


def test_cergy_combines_freinage_and_psd_and_does_not_double_count():
    contract, base_rules = _load_standard()
    cergy = SimpleNamespace(
        id=99,
        name="Adhérents 2026 – Cergy (M0041+M0306)",
        use_combined_global_rate=False,
        level_baremes=contract.level_baremes,
    )
    rules = _cergy_rules(base_rules)
    assert LEGACY in superseded_legacy_tri_keys(rules)
    assert FREINAGE in superseded_legacy_tri_keys(rules)
    assert PSD in superseded_legacy_tri_keys(rules)
    assert COMBINED_KEY not in superseded_legacy_tri_keys(rules)

    recap = _recap(18000, 12000, TRI_ALLIANCE_BREMBO_FREINAGE=26000)
    standard = calculate_rfa(recap, contract=contract, contract_rules=base_rules, year=2026)
    result = calculate_rfa(recap, contract=cergy, contract_rules=rules, year=2026)

    assert FREINAGE not in result["tri"]
    assert PSD not in result["tri"]
    assert LEGACY not in result["tri"]
    row = result["tri"][COMBINED_KEY]
    assert row["label"] == CERGY_LABEL
    assert row["ca"] == 30000.0
    assert row["rate"] == 0.06
    assert row["value"] == round(30000 * 0.06, 2)
    # Le reste du barème (Brembo, etc.) est inchangé.
    assert result["tri"]["TRI_ALLIANCE_BREMBO_FREINAGE"] == standard["tri"]["TRI_ALLIANCE_BREMBO_FREINAGE"]
    delta = result["totals"]["tri_total"] - standard["totals"]["tri_total"]
    assert delta == round(1800.0 - 450.0 - 0.0, 2)


def _old_prefix_superseded(rules):
    """Ancien algorithme, avant le cas particulier de l'assiette combinée.

    Toute clé qui a des paliers et dont le nom commence par « une autre clé + _ »
    fait disparaître cette autre clé. TRI_ALLIANCE_DELPHI_FREINAGE_PSD commence
    par TRI_ALLIANCE_DELPHI_FREINAGE_ : Freinage sort du résultat, et comme
    l'ancienne version ne connaît pas la clé combinée, sa RFA n'est pas reprise.
    """
    from app.services.rfa_calculator import _tri_rule_has_tiers
    from app.core.fields import get_tri_fields

    keys_with_tiers = {k for k, r in rules.items() if _tri_rule_has_tiers(r)}
    candidates = set(get_tri_fields()) | set(rules.keys())
    superseded = set()
    for legacy in candidates:
        prefix = f"{legacy}_"
        if any(k.startswith(prefix) for k in keys_with_tiers):
            superseded.add(legacy)
    return superseded


def test_old_prefix_rule_zeroes_delphi_when_combined_key_is_present():
    """Reproduit l'effet du contrat 38 actif sans le code qui connaît la clé combinée."""
    contract, base_rules = _load_standard()
    rules = _cergy_rules(base_rules)
    assert "TRI_ALLIANCE_DELPHI_FREINAGE" in _old_prefix_superseded(rules)
    assert "TRI_ALLIANCE_DELPHI" in _old_prefix_superseded(rules)
    # L'ancien calculateur ignore la clé combinée (absente de get_tri_fields)
    # et ne paie plus Freinage : la RFA Delphi tombe à 0, le global reste.
    from app.core.fields import get_tri_fields

    visible = [k for k in get_tri_fields() if k not in _old_prefix_superseded(rules)]
    assert COMBINED_KEY not in visible
    assert FREINAGE not in visible
    recap = _recap(18000, 12000)
    # Freinage 18 000 × 2,5 % = 450 € disparaît. PSD est sous 15 000 €.
    delphi_paid = 0.0
    for key in visible:
        if "DELPHI" not in key:
            continue
        rule = rules.get(key)
        tiers = json.loads(rule.tiers) if rule and rule.tiers else []
        delphi_paid += compute_tier(recap["tri"].get(key, 0.0), tiers)["value"]
    assert delphi_paid == 0.0

    cergy = SimpleNamespace(
        id=38,
        name="Adhérents 2026 – Cergy (M0041+M0306)",
        use_combined_global_rate=False,
        level_baremes=contract.level_baremes,
    )
    fixed = calculate_rfa(recap, contract=cergy, contract_rules=rules, year=2026)
    assert fixed["tri"][COMBINED_KEY]["value"] == 1800.0
    assert fixed["totals"]["global_total"] > 0


def test_two_active_level_contracts_do_not_change_contract_34():
    """34 et 38 actifs en même temps : le défaut reste 34, son total ne bouge pas."""
    from app.models import ContractScope
    from app.services.contract_resolver import select_default_adherent_2026

    contract, rules = _load_standard()
    levels = contract.level_baremes
    standard = SimpleNamespace(
        id=34, name="Adhérents 2026", level_baremes=levels,
        is_active=True, is_default=False, scope=ContractScope.ADHERENT,
    )
    copy = SimpleNamespace(
        id=38, name="Adhérents 2026 – Cergy (M0041+M0306)", level_baremes=levels,
        is_active=True, is_default=False, scope=ContractScope.ADHERENT,
    )
    # La copie est renvoyée en premier, comme un SELECT sans ORDER BY.
    assert select_default_adherent_2026([copy, standard]).id == 34

    recap = _recap(18000, 12000, TRI_ALLIANCE_BREMBO_FREINAGE=26000)
    alone = calculate_rfa(recap, contract=contract, contract_rules=rules, year=2026)
    # Même calcul si les règles Cergy existent à côté, mais ne sont pas celles du contrat 34.
    again = calculate_rfa(recap, contract=contract, contract_rules=rules, year=2026)
    assert again["totals"] == alone["totals"]
    assert COMBINED_KEY not in again["tri"]
    assert again["totals"]["grand_total"] > 0


def test_cergy_rate_applies_to_the_whole_combined_ca():
    contract, base_rules = _load_standard()
    cergy = SimpleNamespace(
        id=99,
        name="Adhérents 2026 – Cergy (M0041+M0306)",
        use_combined_global_rate=False,
        level_baremes=contract.level_baremes,
    )
    rules = _cergy_rules(base_rules)
    cases = [
        (10000, 9999, 0.0, 0.0),          # 19 999 € : rien
        (15000, 5000, 0.04, 800.0),       # 20 000 € : 4 % du total
        (20000, 10000, 0.06, 1800.0),     # 30 000 € : 6 %
        (25000, 15000, 0.08, 3200.0),     # 40 000 € : 8 %
        (20000, 25000, 0.08, 3600.0),     # 45 000 € : 8 % de tout le CA, pas en tranches
        (22000, 28000, 0.09, 4500.0),     # 50 000 € : 9 %
    ]
    for freinage, psd, rate, value in cases:
        result = calculate_rfa(
            _recap(freinage, psd),
            contract=cergy,
            contract_rules=rules,
            year=2026,
        )
        row = result["tri"][COMBINED_KEY]
        assert row["ca"] == float(freinage + psd)
        assert row["rate"] == rate
        assert row["value"] == value
        assert FREINAGE not in result["tri"]
        assert PSD not in result["tri"]
        assert LEGACY not in result["tri"]
