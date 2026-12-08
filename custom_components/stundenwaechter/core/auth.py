# Automatisch kopiert aus dem Stundenwächter-Hauptprojekt (tools/sync_ha_core.py) – hier nicht ändern.
"""Login-Flow IServ -> WebUntis (OIDC) per reinem HTTP.

Ablauf (per Probelauf verifiziert, Dez. 2026):
  1. POST {iserv}/iserv/auth/login (_username, _password)
       Erfolg: 302 -> /iserv/auth/home, Cookie IServAuthSession (Pfad /iserv/auth)
       Fehler: 302 -> /iserv/auth/login, Folgeseite enthält "alert-danger" +
               data-seconds (Wartezeit nach Fehlversuchen)
  2. GET {untis}/WebUntis/oidc/login -> 302 /iserv/oauth/v2/auth -> 308 /iserv/auth/auth
  3. /iserv/auth/auth zeigt bei JEDEM Flow eine Consent-Seite (authorize_form,
     POST mit _token + accept). Antwort: 200 mit <meta http-equiv="refresh"> zum Callback.
  4. oidc.webuntis.com/.../callback -> 302 {untis}/WebUntis/oidc/callback -> 302 index.do
       setzt JSESSIONID (Pfad /WebUntis)
  5. GET {untis}/WebUntis/api/token/new -> JWT (RS256, 900 s). Ohne gültige Session: HTML.
"""
from __future__ import annotations

import base64
import html
import json
import logging
import re
import time
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests

log = logging.getLogger(__name__)

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) webuntis-app/1.0"
TOKEN_MARGIN_S = 60  # Token so viel früher erneuern
MAX_HOPS = 15


class LoginError(RuntimeError):
    """IServ hat die Anmeldung abgelehnt (falsche Daten oder Sperre)."""

    def __init__(self, msg: str, wait_seconds: int | None = None):
        super().__init__(msg)
        self.wait_seconds = wait_seconds


class FlowError(RuntimeError):
    """Unerwartete Antwort im OIDC-Flow."""


class UnsupportedLoginError(FlowError):
    """Die Schule nutzt einen Login-Schritt, den wir nicht automatisieren (2FA, andere Zustimmung)."""


TWO_FACTOR_MSG = "Schule nutzt Zwei-Faktor-Anmeldung (2FA) – wird nicht unterstützt"
CONSENT_MSG = "Schule zeigt eine abweichende Zustimmungsseite – wird noch nicht unterstützt"

# Merkmale einer IServ-2FA-Abfrage (Pfad nach dem Passwort-POST bzw. Formularfelder)
_2FA_PATH = re.compile(r"(2fa|two[-_]?factor|totp|\bmfa\b|\botp\b|second[-_]?factor|webauthn|passkey)", re.I)
_2FA_FIELDS = re.compile(
    r'name="[^"]*(auth_?code|\botp\b|_otp|totp|one_?time_?code|2fa|two_?factor|verification_?code)[^"]*"', re.I)
_2FA_TEXT = re.compile(r"(Zwei-Faktor|2-Faktor|Bestätigungscode|Authentifizierungscode|Einmalcode|"
                       r"two-factor|authentication code|Sicherheitsschlüssel|Passkey)", re.I)


def detect_two_factor(location: str, page: str) -> bool:
    """True, wenn Weiterleitung oder Seite nach dem Passwort-POST eine 2FA-Abfrage ist."""
    if _2FA_PATH.search(urlparse(location).path or ""):
        return True
    has_password_field = 'name="_password"' in page
    return not has_password_field and bool(_2FA_FIELDS.search(page) or _2FA_TEXT.search(page))


def detect_other_consent(page: str) -> bool:
    """Formularseite im OIDC-Flow, die nicht das bekannte authorize_form ist (z. B. neue Zustimmung)."""
    if "authorize_form" in page or "<form" not in page.lower():
        return False
    return bool(re.search(r"(zustimm|einwillig|erlauben|autorisier|consent|authorize|accept)", page, re.I))


def _path(url: str) -> str:
    """Nur Host+Pfad fürs Log (Query enthält code/state)."""
    p = urlparse(url)
    return f"{p.netloc}{p.path}"


def _jwt_exp(token: str) -> float:
    payload = json.loads(base64.urlsafe_b64decode(token.split(".")[1] + "=="))
    return float(payload["exp"])


def jwt_claims(token: str) -> dict:
    return json.loads(base64.urlsafe_b64decode(token.split(".")[1] + "=="))


class _FormParser(HTMLParser):
    """Liest action + Felder des Consent-Formulars (authorize_form)."""

    def __init__(self):
        super().__init__()
        self.in_form = False
        self.action: str | None = None
        self.fields: list[tuple[str, str]] = []

    def handle_starttag(self, tag, attrs):
        a = {k: (v or "") for k, v in attrs}
        if tag == "form" and a.get("name") == "authorize_form":
            self.in_form, self.action = True, a.get("action")
        elif self.in_form and tag in ("input", "button") and a.get("name"):
            name = a["name"]
            if tag == "button" or a.get("type") in ("submit", "button"):
                if name.endswith("[accept]"):
                    self.fields.append((name, a.get("value", "")))
            elif a.get("type") in ("checkbox", "radio") and "checked" not in a:
                return
            else:
                self.fields.append((name, a.get("value", "")))

    def handle_endtag(self, tag):
        if tag == "form":
            self.in_form = False


_META_REFRESH = re.compile(
    r'<meta[^>]+http-equiv="refresh"[^>]+content="[^"]*?url=([^"]+)"', re.I)


class UntisAuth:
    """Liefert ein gültiges Bearer-Token und erneuert Session/Token automatisch."""

    def __init__(self, iserv_url: str, untis_url: str, username: str, password: str,
                 cookie_file: Path | None = None, school: str | None = None):
        self.iserv = iserv_url.rstrip("/")
        self.untis = untis_url.rstrip("/")
        self.school = school  # WebUntis-loginName; nötig, wenn der Server mehrere Schulen hostet
        self._username = username
        self._password = password
        self.cookie_file = cookie_file
        self.s = requests.Session()
        self.s.headers["User-Agent"] = UA
        self._token: str | None = None
        self._token_exp = 0.0
        self._load_cookies()

    # ---------- Cookie-Persistenz (spart IServ-Logins zwischen Cron-Läufen) ----------
    def _load_cookies(self) -> None:
        if not self.cookie_file or not self.cookie_file.exists():
            return
        try:
            for c in json.loads(self.cookie_file.read_text(encoding="utf-8")):
                if c.get("expires") and c["expires"] < time.time():
                    continue
                self.s.cookies.set(c["name"], c["value"], domain=c["domain"],
                                   path=c["path"], expires=c.get("expires"),
                                   secure=c.get("secure", True))
            log.debug("Cookies geladen (%d)", len(self.s.cookies))
        except Exception as e:  # defekte Datei -> frisch anfangen
            log.warning("Cookie-Datei unlesbar, ignoriert: %s", e)

    def save_cookies(self) -> None:
        if not self.cookie_file:
            return
        data = [{"name": c.name, "value": c.value, "domain": c.domain, "path": c.path,
                 "expires": c.expires, "secure": c.secure} for c in self.s.cookies]
        self.cookie_file.write_text(json.dumps(data), encoding="utf-8")

    def _clear_untis_cookies(self) -> None:
        for c in list(self.s.cookies):
            if "untis" in c.domain:
                self.s.cookies.clear(c.domain, c.path, c.name)

    def _clear_all_cookies(self) -> None:
        self.s.cookies.clear()

    # ---------- HTTP-Helfer ----------
    def _req(self, method: str, url: str, **kw) -> requests.Response:
        r = self.s.request(method, url, allow_redirects=False, timeout=30, **kw)
        log.debug("%s %s -> %s", method, _path(url), r.status_code)
        return r

    # ---------- Schritt 1: IServ ----------
    def iserv_login(self) -> None:
        url = f"{self.iserv}/iserv/auth/login"
        self._req("GET", url)
        r = self._req("POST", url, data={"_username": self._username,
                                         "_password": self._password})
        loc = r.headers.get("Location", "")
        if r.status_code in (301, 302, 303) and _2FA_PATH.search(urlparse(loc).path or ""):
            raise UnsupportedLoginError(TWO_FACTOR_MSG)
        if r.status_code in (301, 302, 303) and not loc.rstrip("/").endswith("/iserv/auth/login"):
            log.info("IServ-Login ok")
            return
        page = r.text if r.status_code == 200 else self.s.get(urljoin(url, loc or url), timeout=30).text
        if detect_two_factor(loc, page):
            raise UnsupportedLoginError(TWO_FACTOR_MSG)
        err = re.search(r'alert-danger" role="alert">\s*([^<]+)', page)
        wait = re.search(r'data-seconds="(\d+)"', page)
        raise LoginError(
            f"IServ-Login abgelehnt: {err.group(1).strip() if err else f'HTTP {r.status_code}'}",
            int(wait.group(1)) if wait else None)

    # ---------- Schritt 2-4: OIDC ----------
    def _oidc(self) -> bool:
        """Durchläuft den OIDC-Flow. False, wenn IServ einen Login verlangt."""
        self._clear_untis_cookies()
        url = f"{self.untis}/WebUntis/oidc/login"
        if self.school:
            url += f"?school={self.school}"
        consent_done = False
        for _ in range(MAX_HOPS):
            r = self._req("GET", url)
            if r.status_code in (301, 302, 303, 307, 308):
                nxt = urljoin(url, r.headers["Location"])
                if _2FA_PATH.search(urlparse(nxt).path):
                    raise UnsupportedLoginError(TWO_FACTOR_MSG)
                if urlparse(nxt).path.rstrip("/").endswith("/iserv/auth/login"):
                    log.info("IServ-Session abgelaufen -> Login nötig")
                    return False
                url = nxt
                continue
            if r.status_code != 200:
                raise FlowError(f"OIDC: HTTP {r.status_code} bei {_path(url)}")
            body = r.text
            if "authorize_form" in body and not consent_done:
                p = _FormParser()
                p.feed(body)
                if not any(k.endswith("[_token]") for k, _ in p.fields):
                    raise FlowError("Consent-Formular ohne _token")
                post_url = urljoin(url, html.unescape(p.action)) if p.action else url
                r = self._req("POST", post_url, data=p.fields)
                consent_done = True
                if r.status_code in (301, 302, 303):
                    url = urljoin(post_url, r.headers["Location"])
                    continue
                body, url = r.text, post_url
            if "authorize_form" not in body and detect_two_factor(url, body):
                raise UnsupportedLoginError(TWO_FACTOR_MSG)
            if not consent_done and detect_other_consent(body):
                raise UnsupportedLoginError(CONSENT_MSG)
            m = _META_REFRESH.search(body)
            if m:
                url = urljoin(url, html.unescape(m.group(1)).strip("'\" "))
                continue
            if urlparse(url).netloc == urlparse(self.untis).netloc and "/WebUntis/" in url:
                log.info("WebUntis-Session aufgebaut")
                return True
            raise FlowError(f"OIDC: unerwartete Seite {_path(url)}")
        raise FlowError("OIDC: zu viele Weiterleitungen")

    def _fetch_token(self) -> str | None:
        r = self.s.get(f"{self.untis}/WebUntis/api/token/new", timeout=30)
        tok = r.text.strip()
        if r.status_code == 200 and tok.count(".") == 2 and "json" in r.headers.get("content-type", ""):
            return tok
        return None

    # ---------- Öffentliche API ----------
    def ensure_session(self) -> None:
        """Baut WebUntis-Session auf; loggt sich bei Bedarf neu in IServ ein."""
        if self._oidc():
            return
        self.iserv_login()
        if not self._oidc():
            raise FlowError("Nach frischem IServ-Login weiterhin Login verlangt")

    def token(self, force: bool = False) -> str:
        """Gültiges Bearer-Token (cached, erneuert ~60 s vor Ablauf)."""
        if not force and self._token and time.time() < self._token_exp - TOKEN_MARGIN_S:
            return self._token
        tok = self._fetch_token()  # vorhandene Session reicht oft schon
        if not tok:
            log.info("Keine gültige WebUntis-Session -> Re-Login")
            self.ensure_session()
            tok = self._fetch_token()
            if not tok:
                raise FlowError("token/new liefert nach Login kein JWT")
        self._token, self._token_exp = tok, _jwt_exp(tok)
        self.save_cookies()
        return tok

    def invalidate(self) -> None:
        """Nach 401: Token verwerfen, nächster token()-Aufruf holt neu."""
        self._token, self._token_exp = None, 0.0
