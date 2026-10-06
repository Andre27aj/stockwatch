from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Configuration lue depuis l'environnement (préfixe SW_) ou backend/.env."""

    model_config = SettingsConfigDict(env_file=".env", env_prefix="SW_", extra="ignore")

    data_dir: Path = Path("data")
    # Mot de passe unique (V1 mono-utilisateur). Vide = pas d'authentification (dev local).
    password: str = ""
    # Fournisseur de cours : "yahoo" (temps réel via le flux Yahoo) ou "demo" (marché simulé, hors ligne).
    provider: Literal["yahoo", "demo"] = "yahoo"
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]
    # URL publique du front, utilisée pour les liens dans les notifications.
    public_url: str = "http://localhost:5173"
    vapid_subject: str = "mailto:stockwatch@example.com"
    # Dossier du front compilé à servir (optionnel, si le front n'est pas sur Cloudflare Pages).
    frontend_dist: Path = Path("../frontend/dist")
    # Copie supplémentaire des sauvegardes (ex. dossier OneDrive), en plus de data/backups.
    backup_dir: Path | None = None


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    s.data_dir.mkdir(parents=True, exist_ok=True)
    return s
