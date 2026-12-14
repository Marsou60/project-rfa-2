"""
Service d'upload vers Supabase Storage.

Le disque de Vercel comme celui de Railway est éphémère : chaque déploiement
l'efface. Les images (annonces, avatars, logos, pub d'ouverture) vont donc dans
le bucket public « uploads » de Supabase dès que la clé de service est connue
et que l'on tourne sur Vercel ou Railway. En local, on écrit sur disque.

UPLOADS_BACKEND=supabase|disk force le choix.
"""
import os
import uuid
import requests

_BUCKET = "uploads"


def _supabase_url() -> str:
    return os.environ.get("SUPABASE_URL", "https://ccoctyncllgpycagltrq.supabase.co").rstrip("/")


def _supabase_key() -> str:
    return os.environ.get("SUPABASE_SERVICE_KEY", "")


def _on_ephemeral_host() -> bool:
    """Vercel ou Railway : le disque est perdu au prochain déploiement."""
    return (
        os.environ.get("VERCEL") == "1"
        or bool(os.environ.get("RAILWAY_PROJECT_ID"))
        or bool(os.environ.get("RAILWAY_ENVIRONMENT_ID"))
    )


def use_supabase() -> bool:
    forced = os.environ.get("UPLOADS_BACKEND", "").strip().lower()
    if forced == "disk":
        return False
    if not _supabase_key():
        return False
    return forced == "supabase" or _on_ephemeral_host()

# Mapping dossier → préfixe dans le bucket
_FOLDER_MAP = {
    "ads":            "ads",
    "avatars":        "avatars",
    "logos":          "logos",
    "supplier_logos": "supplier-logos",
    "opening":        "opening",
    "partner_notes":  "partner-notes",
}


def _supabase_headers():
    return {
        "Authorization": f"Bearer {_supabase_key()}",
        "apikey": _supabase_key(),
    }


def upload_image(content: bytes, filename: str, folder: str, content_type: str) -> str:
    """
    Sauvegarde une image et retourne l'URL publique.
    - Sur Vercel ou Railway (clé de service présente) : Supabase Storage
    - En local  : disque local, URL relative /api/uploads/...
    """
    if use_supabase():
        return _upload_to_supabase(content, filename, folder, content_type)
    else:
        return _upload_to_disk(content, filename, folder)


def _upload_to_supabase(content: bytes, filename: str, folder: str, content_type: str) -> str:
    bucket_folder = _FOLDER_MAP.get(folder, folder)
    storage_path = f"{bucket_folder}/{filename}"

    r = requests.post(
        f"{_supabase_url()}/storage/v1/object/{_BUCKET}/{storage_path}",
        headers={
            **_supabase_headers(),
            "Content-Type": content_type,
            "x-upsert": "true",
        },
        data=content,
        timeout=30,
    )
    if r.status_code not in (200, 201):
        raise RuntimeError(f"Supabase Storage upload failed ({r.status_code}): {r.text}")

    return f"{_supabase_url()}/storage/v1/object/public/{_BUCKET}/{storage_path}"


def _upload_to_disk(content: bytes, filename: str, folder: str) -> str:
    from app.database import (
        AVATARS_DIR,
        LOGOS_DIR,
        OPENING_DIR,
        PARTNER_NOTES_DIR,
        SUPPLIER_LOGOS_DIR,
        UPLOADS_DIR,
    )
    dir_map = {
        "ads":            UPLOADS_DIR,
        "avatars":        AVATARS_DIR,
        "logos":          LOGOS_DIR,
        "supplier_logos": SUPPLIER_LOGOS_DIR,
        "opening":        OPENING_DIR,
        "partner_notes":  PARTNER_NOTES_DIR,
    }
    directory = dir_map.get(folder, UPLOADS_DIR)
    os.makedirs(directory, exist_ok=True)
    filepath = os.path.join(directory, filename)
    with open(filepath, "wb") as f:
        f.write(content)

    # URL locale relative
    url_folder = _FOLDER_MAP.get(folder, folder)
    return f"/api/uploads/{url_folder}/{filename}"
