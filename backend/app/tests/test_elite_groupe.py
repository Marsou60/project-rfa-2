"""Contrat Groupe Élite 2026 : barème, isolation, non-régression."""
import json
import re
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from sqlmodel import Session, SQLModel, create_engine

from app.core.global_tiers import GLOBAL_PLATFORMS, GLOBAL_TIERS_BONUS, GLOBAL_TIERS_RFA
from app.database import ELITE_TABLES_EXCLUDED_FROM_CREATE_ALL
from app.models import Contract, ContractAssignment, ContractScope, TargetType
from app.services.contract_resolver import (
    _find_legacy_default,
    _resolve_raw_assignment,
    apply_year_contract_policy,
    is_adherent_2026_contract,
    is_special_kept_in_2026,
    is_year_2026_only_contract,
)
from app.services.elite_groupe import (
    ELITE_CONTRACT_NAME,
    ELITE_GROUP_TIERS,
    ELITE_PLATFORMS,
    ELITE_TRI_RULES,
    PDF_FOUR_STORES,
    calculate_elite_groupe,
    elite_tripartite_line,
    find_tri_rule,
    is_elite_groupe_contract,
    pdf_simulations,
    seed_contract_rules,
)
from app.services.elite_groupe_sql import (
    build_apply_sql,
    build_precheck_sql,
    build_rollback_sql,
    build_verify_sql,
)
from app.services.elite_groupe_store import build_overview
from app.services.rfa_calculator import calculate_rfa
from app.services.tier_engine import compute_tier

SQL_DIR = Path(__file__).resolve().parents[2] / "sql" / "2026-12-08_contrat_groupe_elite"


def _member(label, ca):
    return {"label": label, "ca_by_platform": {"ALLIANCE": ca}}


def test_platforms_are_separate_from_global_platforms():
    assert list(GLOBAL_PLATFORMS) == [
        "GLOBAL_ACR",
        "GLOBAL_ALLIANCE",
        "GLOBAL_DCA",
        "GLOBAL_EXADIS",
    ]
    assert "DASIR" not in GLOBAL_PLATFORMS
    assert "OTTOGO" not in GLOBAL_PLATFORMS
    assert ELITE_PLATFORMS == ("DASIR", "ALLIANCE", "DCA", "EXADIS", "ACR", "OTTOGO")
    assert set(ELITE_TABLES_EXCLUDED_FROM_CREATE_ALL) == {
        "elite_groupe",
        "elite_groupe_member",
        "elite_platform",
        "elite_platform_ca",
    }


def test_pdf_brand_counts():
    by_platform = {}
    for rule in ELITE_TRI_RULES:
        by_platform.setdefault(rule.platform, 0)
        by_platform[rule.platform] += 1
    assert by_platform == {"ALLIANCE": 21, "EXADIS": 16, "ACR": 10, "DCA": 3}
    assert len(seed_contract_rules()) == 51
    assert seed_contract_rules()[0]["key"] == "ELITE_CONSOLIDATED"
    assert all(rule["key"].startswith("ELITE_") for rule in seed_contract_rules())
    assert not any(rule["key"] in GLOBAL_PLATFORMS for rule in seed_contract_rules())


def test_pdf_simulations_and_threshold_amounts():
    expected = {
        650_000: (600_000, 0.06, 39_000),
        1_240_000: (1_000_000, 0.10, 124_000),
        2_300_000: (2_000_000, 0.12, 276_000),
    }
    for item in pdf_simulations():
        selected, rate, amount = expected[item["consolidated_ca"]]
        assert item["result"]["selected_min"] == selected
        assert item["result"]["rate"] == rate
        assert item["result"]["group_amount"] == amount
        assert item["result"]["non_cumul"]["active"] is False
        assert item["result"]["individual_contracts_unchanged"] is True

    at_threshold = {
        500_000: (0.05, 25_000),
        600_000: (0.06, 36_000),
        700_000: (0.07, 49_000),
        800_000: (0.08, 64_000),
        900_000: (0.09, 81_000),
        1_000_000: (0.10, 100_000),
        1_500_000: (0.11, 165_000),
        2_000_000: (0.12, 240_000),
    }
    for ca, (rate, amount) in at_threshold.items():
        result = calculate_elite_groupe([_member("Seuil", ca)])
        assert result["rate"] == rate
        assert result["group_amount"] == amount
        assert result["selected_min"] == ca


def test_just_under_access_is_zero_and_blocks_tripartite():
    result = calculate_elite_groupe(
        [_member("Sous le seuil", 499_999.99)],
        [{"platform": "EXADIS", "brand": "LUK", "family": "Embrayage", "ca": 53_000}],
    )
    assert result["access_open"] is False
    assert result["group_amount"] == 0
    assert result["rate"] == 0
    assert result["next_tier"]["min"] == 500_000
    assert result["next_tier"]["missing_ca"] == pytest.approx(0.01)
    line = result["tripartites"][0]
    assert line["value"] == 530
    assert line["blocked_by_access"] is True
    assert line["payable_value"] == 0
    assert result["settlement_amount"] == 0


@pytest.mark.parametrize(
    "ca,selected,rate",
    [
        (500_000, 500_000, 0.05),
        (599_999.99, 500_000, 0.05),
        (600_000, 600_000, 0.06),
        (699_999.99, 600_000, 0.06),
        (700_000, 700_000, 0.07),
        (1_000_000, 1_000_000, 0.10),
        (1_499_999.99, 1_000_000, 0.10),
        (1_500_000, 1_500_000, 0.11),
        (1_999_999.99, 1_500_000, 0.11),
        (2_000_000, 2_000_000, 0.12),
        (2_300_000, 2_000_000, 0.12),
    ],
)
def test_tier_boundaries(ca, selected, rate):
    result = calculate_elite_groupe([_member("Borne", ca)])
    direct = compute_tier(ca, ELITE_GROUP_TIERS)
    assert result["selected_min"] == selected
    assert result["rate"] == rate
    assert result["group_amount"] == direct["value"]
    if ca < 2_000_000:
        assert result["next_tier"]["missing_ca"] > 0
    else:
        assert result["next_tier"] is None


def test_luk_exadis_example_and_platform_difference():
    luk = elite_tripartite_line("EXADIS", "LUK", "Embrayage", 53_000)
    assert luk["eligible"] is True
    assert luk["level"] == "BASIQUE"
    assert luk["selected_min"] == 50_000
    assert luk["rate"] == 0.01
    assert luk["value"] == 530

    below = elite_tripartite_line("EXADIS", "LUK", "Embrayage", 29_999.99)
    assert below["value"] == 0
    assert below["triggered"] is False
    at_low = elite_tripartite_line("EXADIS", "LUK", "Embrayage", 30_000)
    assert at_low["rate"] == 0.005
    assert at_low["value"] == 150
    at_high = elite_tripartite_line("exadis", "luk", "embrayage", 50_000)
    assert at_high["rate"] == 0.01
    assert at_high["value"] == 500

    alliance = elite_tripartite_line("ALLIANCE", "LUK", "Embrayage", 53_000)
    assert alliance["level"] == "STANDARD"
    assert alliance["rate"] == 0.025
    assert alliance["value"] == 1_325

    catalogue = elite_tripartite_line("ACR", "PURFLUX", "Filtration VL", 60_000)
    assert catalogue["eligible"] is False
    assert catalogue["reason"] == "catalogue"
    assert catalogue["value"] == 0
    assert find_tri_rule("ACR", "BOSCH", "Freinage VL") is not None
    assert elite_tripartite_line("ACR", "BOSCH", "Filtration", 60_000)["reason"] == "catalogue"


def test_four_stores_prorata_matches_pdf_page_two():
    result = calculate_elite_groupe(PDF_FOUR_STORES)
    assert result["consolidated_ca"] == 1_240_000
    assert result["ca_by_platform"] == {
        "DASIR": 75_000,
        "ALLIANCE": 450_000,
        "DCA": 110_000,
        "EXADIS": 215_000,
        "ACR": 325_000,
        "OTTOGO": 65_000,
    }
    assert result["group_amount"] == 124_000
    shares = {row["label"]: row["share"] for row in result["distribution"]}
    assert shares == {
        "Magasin A": 42_000,
        "Magasin B": 32_000,
        "Magasin C": 28_000,
        "Magasin D": 22_000,
    }
    assert sum(shares.values()) == 124_000
    assert result["head"] is None
    assert result["non_cumul"]["modeled"] is True
    assert result["non_cumul"]["active"] is False


def test_prorata_remainder_lands_on_the_last_store():
    result = calculate_elite_groupe(
        [
            {"label": "A", "ca_by_platform": {"ACR": 1}},
            {"label": "B", "ca_by_platform": {"ACR": 1}},
            {"label": "C", "is_head": True, "ca_by_platform": {"ACR": 1}},
        ]
    )
    # Sous le seuil : 0 €, le reste ne se pose pas.
    assert [row["share"] for row in result["distribution"]] == [0, 0, 0]
    opened = calculate_elite_groupe(
        [
            {"label": "A", "ca_by_platform": {"DASIR": 1}},
            {"label": "B", "ca_by_platform": {"OTTOGO": 1}},
            {"label": "C", "is_head": True, "ca_by_platform": {"ACR": 499_998}},
        ]
    )
    assert opened["group_amount"] == 25_000
    assert opened["head"] == "C"
    assert [row["share"] for row in opened["distribution"]] == [0.05, 0.05, 24_999.9]
    assert sum(row["share"] for row in opened["distribution"]) == 25_000


def test_existing_contracts_keep_the_same_results():
    """Groupe Discount / Codifa : le taux combiné ignore DASIR et OTTOGO."""
    from app.models import RuleScope

    contract = SimpleNamespace(
        id=100,
        name="Otto'Parts / Codifa 2026",
        use_combined_global_rate=True,
        level_baremes=None,
    )
    tiers = [
        {"min": 400000, "rate": 0.06},
        {"min": 500000, "rate": 0.07},
        {"min": 600000, "rate": 0.08},
    ]

    def rule(key, tiers_rfa):
        return SimpleNamespace(
            key=key,
            scope=RuleScope.GLOBAL,
            tiers_rfa=json.dumps(tiers_rfa),
            tiers_bonus="[]",
            tiers=None,
            label=key,
            bonus_groups=None,
        )

    rules = {
        "GLOBAL_ALLIANCE": rule("GLOBAL_ALLIANCE", tiers),
        "GLOBAL_ACR": rule("GLOBAL_ACR", tiers),
        "GLOBAL_DCA": rule("GLOBAL_DCA", []),
        "GLOBAL_EXADIS": rule("GLOBAL_EXADIS", []),
    }
    recap = {
        "global": {
            "GLOBAL_ALLIANCE": 400000,
            "GLOBAL_ACR": 200000,
            "GLOBAL_DCA": 100000,
            "GLOBAL_EXADIS": 50000,
        },
        "tri": {},
    }
    with patch("app.services.rfa_calculator.load_contract_rules", return_value=rules):
        codifa = calculate_rfa(recap, contract=contract, contract_rules=rules, year=2026)
    assert codifa["global"]["GLOBAL_ALLIANCE"]["rfa"]["rate"] == pytest.approx(0.08)
    assert codifa["global"]["GLOBAL_ACR"]["rfa"]["value"] == pytest.approx(16_000)
    assert codifa["global"]["GLOBAL_DCA"]["rfa"]["rate"] == 0
    assert "GLOBAL_DASIR" not in codifa["global"]
    assert "GLOBAL_OTTOGO" not in codifa["global"]

    discount = SimpleNamespace(
        id=13,
        name="Groupe Discount 2026",
        use_combined_global_rate=False,
        level_baremes=None,
    )
    base_rules = {}
    for key, ladder in (
        ("GLOBAL_ACR", GLOBAL_TIERS_RFA),
        ("GLOBAL_ALLIANCE", GLOBAL_TIERS_RFA),
        ("GLOBAL_DCA", GLOBAL_TIERS_RFA),
        ("GLOBAL_EXADIS", GLOBAL_TIERS_RFA),
    ):
        base_rules[key] = rule(key, ladder)
        base_rules[key].tiers_bonus = json.dumps(GLOBAL_TIERS_BONUS)
    base_recap = {
        "global": {"GLOBAL_ACR": 100_000, "GLOBAL_ALLIANCE": 0, "GLOBAL_DCA": 0, "GLOBAL_EXADIS": 0},
        "tri": {},
    }
    base = calculate_rfa(base_recap, contract=discount, contract_rules=base_rules, year=2026)
    assert base["global"]["GLOBAL_ACR"]["rfa"]["rate"] == pytest.approx(0.025)
    assert base["global"]["GLOBAL_ACR"]["rfa"]["value"] == pytest.approx(2_500)
    assert base["global"]["GLOBAL_ACR"]["bonus"]["rate"] == pytest.approx(0.02)
    assert base["global"]["GLOBAL_ACR"]["bonus"]["value"] == pytest.approx(2_000)
    assert base["totals"]["global_total"] == pytest.approx(4_500)


def test_elite_contract_is_never_selected_for_existing_resolution():
    elite = SimpleNamespace(
        id=900,
        name=ELITE_CONTRACT_NAME,
        level_baremes=None,
        is_default=False,
        is_active=True,
        scope=ContractScope.ADHERENT,
    )
    legacy = SimpleNamespace(name="BASE_STANDARD", level_baremes=None, is_default=True, is_active=True)
    modern = SimpleNamespace(
        name="Adhérents 2026",
        level_baremes='[{"id":"CLASSIQUE"}]',
        is_default=False,
        is_active=True,
    )
    assert is_elite_groupe_contract(elite) is True
    assert is_elite_groupe_contract(SimpleNamespace(name="Groupe Discount 2026")) is False
    assert is_adherent_2026_contract(elite) is False
    assert is_year_2026_only_contract(elite) is False
    assert is_special_kept_in_2026(elite) is False

    with patch("app.services.contract_resolver._find_legacy_default", return_value=legacy), patch(
        "app.services.contract_resolver._find_adherent_2026", return_value=modern
    ):
        assert apply_year_contract_policy(elite, 2025, SimpleNamespace()) is legacy
        assert apply_year_contract_policy(elite, 2026, SimpleNamespace()) is modern

    class Scripted:
        def __init__(self, steps):
            self.steps = list(steps)

        def exec(self, _statement):
            item = self.steps.pop(0)

            class Result:
                def first(self_inner):
                    return item.get("first")

                def all(self_inner):
                    return item.get("all", [])

            return Result()

    found = _find_legacy_default(
        Scripted(
            [
                {"first": None},
                {"all": []},
                {"first": None},
                {"first": None},
                {"all": [elite]},
            ]
        )
    )
    assert found is None


def test_assignment_to_elite_is_ignored_and_fusion_is_refused():
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        legacy = Contract(name="BASE_STANDARD", is_default=True, is_active=True, scope=ContractScope.ADHERENT)
        discount = Contract(name="Groupe Discount", is_active=True, scope=ContractScope.ADHERENT)
        elite = Contract(
            name=ELITE_CONTRACT_NAME,
            is_default=False,
            is_active=True,
            scope=ContractScope.ADHERENT,
            use_combined_global_rate=False,
            level_baremes=None,
        )
        session.add(legacy)
        session.add(discount)
        session.add(elite)
        session.commit()
        session.refresh(discount)
        session.refresh(elite)
        session.add(ContractAssignment(
            contract_id=elite.id,
            target_type=TargetType.CODE_UNION,
            target_value="M7777",
            priority=100,
        ))
        session.add(ContractAssignment(
            contract_id=discount.id,
            target_type=TargetType.CODE_UNION,
            target_value="M0001",
            priority=100,
        ))
        session.commit()

        ignored = _resolve_raw_assignment(session, "M7777", None)
        assert ignored is not None
        assert ignored.name == "BASE_STANDARD"
        kept = _resolve_raw_assignment(session, "M0001", None)
        assert kept.name == "Groupe Discount"

        from app.services.rfa_fusion import create_fusion
        with pytest.raises(ValueError, match="aucun magasin"):
            create_fusion(session, label="Ne pas lier", contract_id=elite.id, codes="M1000, M1001")


def test_overview_says_no_group_when_tables_are_absent():
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(
        engine,
        tables=[
            table
            for table in SQLModel.metadata.sorted_tables
            if table.name not in ELITE_TABLES_EXCLUDED_FROM_CREATE_ALL
        ],
    )
    with Session(engine) as session:
        overview = build_overview(session)
    assert overview["schema_ready"] is False
    assert overview["groupes"] == []
    assert overview["groupes_message"] == "Aucun groupe rattaché"
    assert overview["non_cumul"]["active"] is False
    assert overview["simulations"][0]["group_amount"] == 39_000
    assert overview["luk_exadis_example"]["value"] == 530
    assert overview["individual_contracts_unchanged"] is True


def test_sql_scripts_match_the_generator_and_stay_additive():
    apply_sql = (SQL_DIR / "01_apply.sql").read_text(encoding="utf-8")
    rollback_sql = (SQL_DIR / "02_rollback.sql").read_text(encoding="utf-8")
    verify_sql = (SQL_DIR / "03_verify.sql").read_text(encoding="utf-8")
    precheck_sql = (SQL_DIR / "00_precheck.sql").read_text(encoding="utf-8")
    assert apply_sql == build_apply_sql()
    assert rollback_sql == build_rollback_sql()
    assert verify_sql == build_verify_sql()
    assert precheck_sql == build_precheck_sql()

    assert "nathalie_adherents" not in apply_sql.lower()
    assert not re.search(r"(?im)^\s*update\s", apply_sql)
    assert not re.search(r"(?im)^\s*delete\s", apply_sql)
    assert not re.search(r"(?im)^\s*drop\s", apply_sql)
    assert "ALTER TABLE contract" not in apply_sql
    assert "ENABLE ROW LEVEL SECURITY" in apply_sql
    assert "REVOKE ALL ON TABLE public.elite_groupe FROM anon" in apply_sql
    assert "ELITE_CONSOLIDATED" in apply_sql
    assert "ELITE_TRI_EXADIS_LUK_EMBRAYAGE" in apply_sql
    assert apply_sql.count("DASIR") >= 2
    assert "OTTOGO" in apply_sql

    drops = re.findall(r"DROP TABLE[^;]+", rollback_sql, flags=re.I)
    assert drops
    assert all("elite_" in statement for statement in drops)
    deletes = re.findall(r"DELETE FROM[^;]+", rollback_sql, flags=re.I)
    assert deletes
    assert all(ELITE_CONTRACT_NAME in statement for statement in deletes)
    assert "nathalie_adherents" not in rollback_sql.lower()
