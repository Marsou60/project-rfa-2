"""Choix du stockage des images : Supabase sur Vercel/Railway, disque en local."""
import pytest

from app.services import supabase_storage as storage

ENV = ("VERCEL", "RAILWAY_PROJECT_ID", "RAILWAY_ENVIRONMENT_ID", "SUPABASE_SERVICE_KEY", "UPLOADS_BACKEND")


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in ENV:
        monkeypatch.delenv(name, raising=False)


def test_local_sans_cle_ecrit_sur_disque():
    assert storage.use_supabase() is False


def test_railway_avec_cle_utilise_supabase(monkeypatch):
    monkeypatch.setenv("RAILWAY_PROJECT_ID", "p")
    monkeypatch.setenv("SUPABASE_SERVICE_KEY", "k")
    assert storage.use_supabase() is True


def test_vercel_avec_cle_utilise_supabase(monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setenv("SUPABASE_SERVICE_KEY", "k")
    assert storage.use_supabase() is True


def test_cle_seule_en_local_reste_sur_disque(monkeypatch):
    monkeypatch.setenv("SUPABASE_SERVICE_KEY", "k")
    assert storage.use_supabase() is False


def test_railway_sans_cle_reste_sur_disque(monkeypatch):
    monkeypatch.setenv("RAILWAY_PROJECT_ID", "p")
    assert storage.use_supabase() is False


def test_forcage_disque_et_supabase(monkeypatch):
    monkeypatch.setenv("SUPABASE_SERVICE_KEY", "k")
    monkeypatch.setenv("RAILWAY_PROJECT_ID", "p")
    monkeypatch.setenv("UPLOADS_BACKEND", "disk")
    assert storage.use_supabase() is False
    monkeypatch.delenv("RAILWAY_PROJECT_ID")
    monkeypatch.setenv("UPLOADS_BACKEND", "supabase")
    assert storage.use_supabase() is True


def test_upload_pub_ouverture_va_dans_le_bucket_uploads(monkeypatch):
    monkeypatch.setenv("RAILWAY_PROJECT_ID", "p")
    monkeypatch.setenv("SUPABASE_SERVICE_KEY", "k")
    monkeypatch.setenv("SUPABASE_URL", "https://exemple.supabase.co/")
    calls = []

    class Reponse:
        status_code = 200
        text = ""

    def fake_post(url, headers=None, data=None, timeout=None):
        calls.append((url, headers, data))
        return Reponse()

    monkeypatch.setattr(storage.requests, "post", fake_post)
    url = storage.upload_image(b"jpg", "a.jpg", "opening", "image/jpeg")
    assert url == "https://exemple.supabase.co/storage/v1/object/public/uploads/opening/a.jpg"
    assert calls[0][0] == "https://exemple.supabase.co/storage/v1/object/uploads/opening/a.jpg"
    assert calls[0][2] == b"jpg"
