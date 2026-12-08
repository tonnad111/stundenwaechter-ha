"""Konstanten der Stundenwächter-Integration."""
from __future__ import annotations

DOMAIN = "stundenwaechter"

CONF_SCHOOL = "school"          # WebUntis-loginName aus core/schools.json
CONF_USERNAME = "username"
CONF_PASSWORD = "password"

# Optionen
CONF_NOTIFY = "notify_services"          # z. B. ["notify.mobile_app_pixel_8"]
CONF_PERSISTENT = "persistent_notification"
CONF_ONLY_CANCEL = "only_cancellations"
CONF_SCAN_MIN = "scan_interval_minutes"  # Intervall in der Schulzeit (Mo–Fr 6–17 Uhr)
CONF_WEEKS = "weeks"

DEFAULT_SCAN_MIN = 10
MIN_SCAN_MIN = 5            # IServ nicht zu oft belasten
OFF_SCAN_MIN = 30           # nachts und am Wochenende
SCHOOL_HOURS = (6, 17)
DEFAULT_WEEKS = 2
MIN_WEEKS = 2          # deckt immer die nächsten 7 Tage ab
DAYS_AHEAD = 7        # Tages-Sensoren: heute + 6 Tage
CHANGES_KEEP_DAYS = 21

EVENT_CHANGE = "stundenwaechter_change"
STORE_VERSION = 1
