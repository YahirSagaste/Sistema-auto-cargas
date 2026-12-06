# modulos/cargas_automaticas/config_manager.py
import os

def load_config() -> dict:
    """Carga la configuración por defecto para Engage API."""
    return {
        "ENGAGE_HOST": os.getenv("ENGAGE_HOST", "10.50.242.23"),
        "ENGAGE_BASE_PATH": os.getenv("ENGAGE_BASE_PATH", "/CoppelReglasAPI"),
        "GOCONTACT_ENDPOINT": os.getenv("GOCONTACT_ENDPOINT"),
        "GOCONTACT_DOMAIN": os.getenv("GOCONTACT_DOMAIN"),
        "GOCONTACT_USER": os.getenv("GOCONTACT_USER"),
        "GOCONTACT_PASS": os.getenv("GOCONTACT_PASS")
    }