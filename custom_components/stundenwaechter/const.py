"""Konstanten der Stundenwächter-Integration."""
from __future__ import annotations

from datetime import timedelta

DOMAIN = "stundenwaechter"
DEFAULT_URL = "https://"  # Adresse gibt der Betreiber des Servers vor

CONF_URL = "url"
CONF_KEY = "api_key"

# Optionen
CONF_NOTIFY = "notify_services"          # z. B. ["notify.mobile_app_pixel_8"]
CONF_PERSISTENT = "persistent_notification"
CONF_ONLY_CANCEL = "only_cancellations"
CONF_SCAN_MIN = "scan_interval_minutes"

DEFAULT_SCAN_MIN = 5
MIN_SCAN_MIN = 2
DEFAULT_SCAN = timedelta(minutes=DEFAULT_SCAN_MIN)

EVENT_CHANGE = "stundenwaechter_change"
STORE_VERSION = 1
