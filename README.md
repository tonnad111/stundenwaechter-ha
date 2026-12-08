# Stundenwächter für Home Assistant

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://hacs.xyz/docs/faq/custom_repositories)
[![Validate](https://github.com/tonnad111/stundenwaechter-ha/actions/workflows/validate.yml/badge.svg)](https://github.com/tonnad111/stundenwaechter-ha/actions/workflows/validate.yml)
![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2024.12%2B-blue)

Bringt deinen **WebUntis-Stundenplan** mit Entfall, Vertretungen und Hausaufgaben nach Home Assistant. Bei jeder Änderung bekommst du eine Benachrichtigung. Die Integration wird komplett über die Oberfläche eingerichtet, YAML ist nicht nötig.

Ab Version 2.0 meldet sich Home Assistant **selbst über IServ bei WebUntis an**. Ein Stundenwächter-Server ist nicht mehr nötig. Du wählst deine Schule aus einer Liste (471 Schulen in Niedersachsen mit IServ-Login), gibst deinen IServ-Benutzer und dein Passwort ein, fertig.

> **Umstieg von 1.x:** Die alte Einrichtung mit Server-Adresse und Lese-Schlüssel funktioniert nicht mehr. Nach dem Update den alten Eintrag löschen und die Integration neu hinzufügen. Home Assistant zeigt dafür einen Hinweis unter *Reparaturen*.

> *English summary:* Home Assistant integration for WebUntis timetables of German schools that log in via IServ. Since 2.0 Home Assistant signs in directly (no server needed). It provides sensors, binary sensors, a calendar, events and notifications for cancelled lessons, changes and homework. It is set up entirely through the UI.

---

## Funktionen

| | |
|---|---|
| **Sensoren** | Stundenplan für jeden der nächsten 7 Tage (Beginn–Ende, alle Stunden), Schulbeginn und -schluss heute und morgen, Entfall heute/morgen/7 Tage als Ja/Nein, Entfall heute, Entfall am nächsten Schultag, kommende Entfälle, Schulbeginn und Schulschluss, nächste Stunde (mit Raum und Lehrkraft), offene Hausaufgaben, letzte Änderung, Änderungen der letzten 24 h, letzte Prüfung |
| **Binärsensoren** | Entfall heute, Entfall am nächsten Schultag, IServ-Anmeldeproblem |
| **Kalender** | Alle Stunden als Termine. Ausfälle stehen als „Entfällt: …“, Vertretungen als „Vertretung: …“, Klausuren als „Prüfung: …“ im Kalender |
| **Ereignis** | `stundenwaechter_change` für jede neue Änderung, als Auslöser für eigene Automationen |
| **Benachrichtigungen** | Wahlweise an beliebige `notify`-Dienste (z. B. die Companion-App) und/oder als Hinweis in Home Assistant, auf Wunsch nur bei Entfall |
| **Studierzeit** | Wird wie ein Entfall behandelt |

Die Integration fragt WebUntis in der Schulzeit (Mo–Fr 6–17 Uhr) standardmäßig alle **10 Minuten** ab, sonst höchstens alle 30 Minuten. Dein Home Assistant muss dafür **nicht aus dem Internet erreichbar** sein, Nabu Casa ist nicht nötig.

## Voraussetzungen

1. Deine Schule meldet sich bei WebUntis **über IServ** an (Schule steht in der Auswahlliste)
2. Ein IServ-Konto **ohne Zwei-Faktor-Anmeldung**
3. Home Assistant **2024.12** oder neuer, HACS installiert

## Installation über HACS

[![In HACS öffnen](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=tonnad111&repository=stundenwaechter-ha&category=integration)

Ohne den Button geht es so:

1. HACS öffnen, dann **⋮ → Benutzerdefinierte Repositories**
2. Repository `https://github.com/tonnad111/stundenwaechter-ha` und Typ **Integration** eintragen, dann **Hinzufügen**
3. **Stundenwächter** suchen, **Herunterladen**
4. Home Assistant **neu starten**

### Manuell

Den Ordner `custom_components/stundenwaechter` nach `<config>/custom_components/stundenwaechter` kopieren und Home Assistant neu starten.

## Einrichtung

[![Integration hinzufügen](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=stundenwaechter)

1. In Home Assistant: **Einstellungen → Geräte & Dienste → Integration hinzufügen → Stundenwächter**
2. **Schule** auswählen (in die Liste tippen, um nach Name oder Ort zu suchen)
3. **IServ-Benutzername** (meist `vorname.nachname`) und **Passwort** eintragen. Der Assistent meldet sich testweise an und legt ein Gerät mit dem Namen deiner Schule an.
4. Optional unter **Konfigurieren**:
   - **Benachrichtigen über:** einen oder mehrere `notify`-Dienste, z. B. `notify.mobile_app_dein_handy`
   - **Hinweis in Home Assistant anzeigen:** Glocke in der Seitenleiste (Standard: an)
   - **Nur bei Entfall benachrichtigen**
   - **Abfrageintervall in der Schulzeit:** 5 bis 60 Minuten (abends und am Wochenende höchstens alle 30 Minuten)
   - **Wochen abrufen:** 2 bis 4 (Standard 2, deckt immer die nächsten 7 Tage ab)

Mehrere Schüler, z. B. Geschwister, richtest du ein, indem du die Integration mehrmals hinzufügst, jeweils mit eigenem IServ-Konto.

Lehnt IServ das Passwort ab (z. B. nach einer Passwortänderung), stoppt die Abfrage sofort, damit IServ das Konto nicht wegen Fehlversuchen sperrt. Home Assistant fragt dann nach dem neuen Passwort („Erneut authentifizieren“).

## Entitäten

Die Entity-IDs hängen von der Sprache und dem Schulnamen ab, z. B. `sensor.stundenwachter_<schule>_entfall_heute`.

| Entität | Zustand | Attribute |
|---|---|---|
| Entfall heute | Anzahl | `stunden` |
| Entfall nächster Schultag | Anzahl | `datum`, `stunden` |
| Entfall demnächst | Anzahl | `stunden` (mit Datum und Grund) |
| Schulbeginn heute / Schulschluss heute | `HH:MM` oder `frei` | |
| Schulbeginn nächster Schultag | `HH:MM` oder `frei` | `datum` |
| Schulbeginn morgen / Schulschluss morgen | `HH:MM` oder `frei` | `datum` |
| Entfall heute / morgen / nächste 7 Tage (Ja/Nein) | `Ja` oder `Nein` | `stunden` bzw. `tage` |
| Stundenplan heute, morgen, in 2 … 6 Tagen | `07:45–13:10` oder `frei` | `datum`, `wochentag`, `beginn`, `ende`, `entfall`, `entfall_anzahl`, `stunden` |
| Nächste Stunde | `07:45 Mathematik (245)` | `date`, `start`, `end`, `title`, `rooms`, `teachers`, `changed`, `exam`, `text` |
| Offene Hausaufgaben | Anzahl | `aufgaben` |
| Letzte Änderung | Meldungstext | `kind`, `date`, `start`, `subject`, `detail`, … |
| Änderungen (24 h) | Anzahl | |
| Zuletzt geprüft | Zeitstempel | |
| *Binär:* Entfall heute / morgen / nächster Schultag / nächste 7 Tage | an/aus | |
| *Binär:* IServ-Anmeldung | Problem an/aus | |
| *Kalender:* Stundenplan | aktuelle/nächste Stunde | |

## Ereignis `stundenwaechter_change`

Wird für jede **neue** Änderung ausgelöst. Beim allerersten Abruf merkt sich die Integration nur den Plan und meldet nichts. Der Stand bleibt über Neustarts erhalten.

```yaml
event_type: stundenwaechter_change
data:
  entry_id: 01J…
  school: Gymnasium Musterstadt
  id: 42
  kind: ENTFALL            # NEU | ENTFALL | RAUM | LEHRER | STATUS | TEXT | WEG
  kind_text: Entfall
  cancellation: true
  date: "2026-12-09"
  start: "11:35"
  subject: KU.
  detail: Stunde entfällt
  message: "Mi 09.12. 11:35 KU.: Stunde entfällt"
```

## Beispiele

**Bei Entfall in der 1. Stunde den Wecker später stellen:**

```yaml
automation:
  - alias: Später aufstehen bei Entfall
    trigger:
      - platform: event
        event_type: stundenwaechter_change
        event_data:
          kind: ENTFALL
          start: "07:45"
    action:
      - service: notify.mobile_app_dein_handy
        data:
          title: Ausschlafen
          message: "{{ trigger.event.data.message }}"
```

**Morgens um 6:30 eine Zusammenfassung schicken:**

```yaml
automation:
  - alias: Schultag-Briefing
    trigger:
      - platform: time
        at: "06:30:00"
    condition:
      - condition: template
        value_template: "{{ states('sensor.stundenwachter_gymnasium_musterstadt_schulbeginn_heute') != 'frei' }}"
    action:
      - service: notify.mobile_app_dein_handy
        data:
          title: Heute
          message: >
            Beginn {{ states('sensor.stundenwachter_gymnasium_musterstadt_schulbeginn_heute') }},
            Schluss {{ states('sensor.stundenwachter_gymnasium_musterstadt_schulschluss_heute') }},
            {{ states('sensor.stundenwachter_gymnasium_musterstadt_entfall_heute') }} Entfall.
```

**Dashboard-Karte:**

```yaml
type: entities
title: Schule
entities:
  - sensor.stundenwachter_gymnasium_musterstadt_nachste_stunde
  - sensor.stundenwachter_gymnasium_musterstadt_entfall_heute
  - sensor.stundenwachter_gymnasium_musterstadt_schulschluss_heute
  - sensor.stundenwachter_gymnasium_musterstadt_offene_hausaufgaben
```

## Datenschutz

- Benutzername und Passwort liegen **nur in deinem Home Assistant** (`.storage/core.config_entries`, wie bei anderen Integrationen mit Login). Sichere Backups deines Home Assistant entsprechend.
- Home Assistant spricht ausschließlich mit dem IServ deiner Schule und mit WebUntis. Es gibt keinen Server dazwischen.
- Stundenplan-Stand und Änderungen liegen in `.storage/stundenwaechter.<id>` und werden beim Entfernen der Integration gelöscht.

## Fehlerbehebung

| Problem | Lösung |
|---|---|
| „Benutzername oder Passwort falsch“ | Im Browser bei IServ anmelden und prüfen. Nach mehreren Fehlversuchen sperrt IServ kurz, die Wartezeit steht in der Meldung. |
| „Zwei-Faktor-Anmeldung“ | Wird nicht unterstützt. |
| „Seite, die nicht automatisch bestätigt werden kann“ | Einmal im Browser über IServ bei WebUntis anmelden und die Freigabe bestätigen, dann erneut versuchen. |
| „Nicht erreichbar“ | IServ oder WebUntis gestört. Die Entitäten sind dann kurz *nicht verfügbar*, die Integration versucht es automatisch weiter. |
| Schule fehlt in der Liste | Issue mit Schulname und IServ-Adresse anlegen. |
| Keine Benachrichtigung | Unter **Konfigurieren** einen `notify`-Dienst wählen. |

Debug-Log:

```yaml
logger:
  logs:
    custom_components.stundenwaechter: debug
```

## Entwicklung

```bash
pip install -r requirements_test.txt
pytest
```

Die Tests laden die Integration in einem echten Home Assistant (`pytest-homeassistant-custom-component`); IServ und WebUntis werden dabei simuliert.

Der Ordner `custom_components/stundenwaechter/core/` (Login, Stundenplan, Vergleich, Zusammenfassung, Schulliste) wird aus dem Stundenwächter-Hauptprojekt kopiert und hier nicht von Hand geändert.

## Lizenz

MIT. Kein offizielles Produkt von Untis GmbH oder IServ GmbH.
