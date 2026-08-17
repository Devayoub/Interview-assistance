"""Chargement et fusion de la configuration (defaut du repo + surcharge utilisateur optionnelle)."""
from pathlib import Path
import copy

import yaml

DEFAULT_CONFIG_PATH = Path(__file__).resolve().parent.parent / "config" / "default_config.yaml"
USER_CONFIG_PATH = Path.home() / ".interview-assistant" / "config.yaml"


def _deep_merge(base: dict, override: dict) -> dict:
    result = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = value
    return result


def load_config(explicit_path: str | None = None) -> dict:
    """Charge config/default_config.yaml puis applique une surcharge optionnelle
    (~/.interview-assistant/config.yaml par defaut, ou --config)."""
    with open(DEFAULT_CONFIG_PATH, encoding="utf-8") as f:
        config = yaml.safe_load(f) or {}

    override_path = Path(explicit_path).expanduser() if explicit_path else USER_CONFIG_PATH
    if override_path.exists():
        with open(override_path, encoding="utf-8") as f:
            override = yaml.safe_load(f) or {}
        config = _deep_merge(config, override)

    return config
