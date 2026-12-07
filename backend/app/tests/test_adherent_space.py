from app.services.adherent_space import build_referent

SHARED = "0642878690"

PROFILES = [
    {"full_name": "Rayane Hamad", "email": "rayane@groupementunion.pro", "phone": SHARED,
     "mobile": "+33 6 88 20 38 92", "active": True},
    {"full_name": "Vanessa sinnadurai", "email": "vanessa@groupementunion.pro", "phone": "",
     "mobile": "+33 6 88 20 66 06", "active": True},
    {"full_name": "El Mehdi Bouhachem", "email": "elmehdi@groupementunion.pro", "phone": SHARED,
     "mobile": "+33688206713", "active": True},
    {"full_name": "Mehdi Charrouti", "email": "mehdi@groupementunion.pro", "phone": SHARED,
     "mobile": "", "active": True},
    {"full_name": "Julien Ryhan", "email": "ryhan@groupementunion.pro", "phone": SHARED,
     "mobile": "", "active": True},
    {"full_name": "Mourad Haiz", "email": "mourad@groupementunion.pro", "phone": "",
     "mobile": "0659529326", "active": True},
    {"full_name": "Rachida Amazal", "email": "rachida@groupementunion.pro", "phone": "",
     "mobile": "0611111111", "active": False},
]


def test_referent_uses_personal_mobile():
    ref = build_referent("RAYANE", PROFILES)
    assert ref["email"] == "rayane@groupementunion.pro"
    assert ref["telephone"] == "06 88 20 38 92"


def test_el_mehdi_matches_by_mail_not_mehdi_charrouti():
    ref = build_referent("El mehdi", PROFILES)
    assert ref["nom_complet"] == "El Mehdi Bouhachem"
    assert ref["email"] == "elmehdi@groupementunion.pro"


def test_shared_number_is_never_shown():
    ref = build_referent("Ryhan Julien", PROFILES)
    assert ref["email"] == "ryhan@groupementunion.pro"
    assert ref["telephone"] is None


def test_hidden_agents_return_nothing():
    assert build_referent("EMERIC", PROFILES) is None
    assert build_referent("Emeric Mamouri", PROFILES) is None
    assert build_referent("MOURAD", PROFILES) is None


def test_inactive_or_unknown_agent_returns_nothing():
    assert build_referent("Rachida Amazal", PROFILES) is None
    assert build_referent("Inconnu", PROFILES) is None
    assert build_referent(None, PROFILES) is None


def test_name_is_capitalised():
    assert build_referent("Vanessa", PROFILES)["nom_complet"] == "Vanessa Sinnadurai"
