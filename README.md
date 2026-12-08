# Stundenwächter für Home Assistant

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://hacs.xyz/docs/faq/custom_repositories)
[![Validate](https://github.com/tonnad111/stundenwaechter-ha/actions/workflows/validate.yml/badge.svg)](https://github.com/tonnad111/stundenwaechter-ha/actions/workflows/validate.yml)
![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2024.12%2B-blue)

Bringt deinen **WebUntis-Stundenplan** mit Entfall, Vertretungen und Hausaufgaben nach Home Assistant. Bei jeder Änderung bekommst du eine Benachrichtigung. Die Integration wird komplett über die Oberfläche eingerichtet, YAML ist nicht nötig.

Die Integration verbindet sich mit einem **Stundenwächter-Server**. Der Server meldet sich für dich über IServ bei WebUntis an und prüft den Plan regelmäßig. Home Assistant bekommt nur einen **Lese-Schlüssel**, dein IServ-Passwort nie.

> *English summary:* Home Assistant integration for the Stundenwächter server (WebUntis timetables of German schools that log in via IServ). It provides sensors, binary sensors, a calendar, events and notifications for cancelled lessons, changes and homework. It is set up entirely through the UI.

---

## Funktionen

| | |
|---|---|
| **Sensoren** | Entfall heute, Entfall am nächsten Schultag, kommende Entfälle, Schulbeginn und Schulschluss, nächste Stunde (mit Raum und Lehrkraft), offene Hausaufgaben, letzte Änderung, Änderungen der letzten 24 h, letzte Prüfung |
| **Binärsensoren** | Entfall heute, Entfall am nächsten Schultag, IServ-Anmeldeproblem |
| **Kalender** | Alle Stunden als Termine. Ausfälle stehen als „Entfällt: …“, Vertretungen als „Vertretung: …“, Klausuren als „Prüfung: …“ im Kalender |
| **Ereignis** | `stundenwaechter_change` für jede neue Änderung, als Auslöser für eigene Automationen |
| **Benachrichtigungen** | Wahlweise an beliebige `notify`-Dienste (z. B. die Companion-App) und/oder als Hinweis in Home Assistant, auf Wunsch nur bei Entfall |
| **Studierzeit** | Wird wie ein Entfall behandelt |

Die Integration fragt den Server ab (Standard: alle 5 Minuten). Dein Home Assistant muss dafür **nicht aus dem Internet erreichbar** sein, Nabu Casa ist nicht nötig.

## Voraussetzungen

1. Ein laufender Stundenwächter-Server, dessen Adresse du kennst (vom Betreiber)
2. Die **Stundenwächter-App** (Android), angemeldet mit deinem IServ-Konto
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

1. In der **Stundenwächter-App**: **Menü → Home Assistant → Schlüssel erzeugen**, dann den Schlüssel (`sw_…`) kopieren. Er wird nur dieses eine Mal angezeigt.
2. In Home Assistant: **Einstellungen → Geräte & Dienste → Integration hinzufügen → Stundenwächter**
3. Die **Server-Adresse** und den **Schlüssel** eintragen. Der Assistent prüft beides und legt ein Gerät mit dem Namen deiner Schule an.
4. Optional unter **Konfigurieren**:
   - **Benachrichtigen über:** einen oder mehrere `notify`-Dienste, z. B. `notify.mobile_app_dein_handy`
   - **Hinweis in Home Assistant anzeigen:** Glocke in der Seitenleiste (Standard: an)
   - **Nur bei Entfall benachrichtigen**
   - **Abfrage-Intervall:** 2 bis 60 Minuten

Mehrere Schüler, z. B. Geschwister, richtest du ein, indem du die Integration mehrmals hinzufügst, jeweils mit eigenem Schlüssel.

Wird der Schlüssel in der App gelöscht oder neu erzeugt, fragt Home Assistant automatisch nach dem neuen Schlüssel („Erneut authentifizieren“).

## Entitäten

Die Entity-IDs hängen von der Sprache und dem Schulnamen ab, z. B. `sensor.stundenwachter_<schule>_entfall_heute`.

| Entität | Zustand | Attribute |
|---|---|---|
| Entfall heute | Anzahl | `stunden` |
| Entfall nächster Schultag | Anzahl | `datum`, `stunden` |
| Entfall demnächst | Anzahl | `stunden` (mit Datum und Grund) |
| Schulbeginn heute / Schulschluss heute | `HH:MM` oder `frei` | |
| Schulbeginn nächster Schultag | `HH:MM` oder `frei` | `datum` |
| Nächste Stunde | `07:45 Mathematik (245)` | `date`, `start`, `end`, `title`, `rooms`, `teachers`, `changed`, `exam`, `text` |
| Offene Hausaufgaben | Anzahl | `aufgaben` |
| Letzte Änderung | Meldungstext | `kind`, `date`, `start`, `subject`, `detail`, … |
| Änderungen (24 h) | Anzahl | |
| Zuletzt geprüft | Zeitstempel | |
| *Binär:* Entfall heute / nächster Schultag | an/aus | |
| *Binär:* IServ-Anmeldung | Problem an/aus | Passwort in der App neu eingeben |
| *Kalender:* Stundenplan | aktuelle/nächste Stunde | |

## Ereignis `stundenwaechter_change`

Wird für jede **neue** Änderung ausgelöst. Bereits bekannte Änderungen werden beim ersten Start nicht gemeldet.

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

- Home Assistant speichert nur die **Server-Adresse** und den **Lese-Schlüssel**. Der Schlüssel kann nichts ändern und lässt sich in der App jederzeit löschen.
- Der Server speichert vom Schlüssel nur einen Hash.
- Dein IServ-Passwort liegt verschlüsselt auf dem Server und kommt nie zu Home Assistant.

## Fehlerbehebung

| Problem | Lösung |
|---|---|
| „Server nicht erreichbar“ | Adresse prüfen (mit `https://`), Server online? |
| „Schlüssel ungültig“ | In der App einen neuen Schlüssel erzeugen. Er wird nur einmal angezeigt. |
| *IServ-Anmeldung* = Problem | IServ-Passwort geändert? In der App unter **Menü → Passwort ändern** neu eingeben. |
| Keine Benachrichtigung | Unter **Konfigurieren** einen `notify`-Dienst wählen; neue Änderungen erkennt der Server alle 20 min |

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

Die Tests laden die Integration in einem echten Home Assistant (`pytest-homeassistant-custom-component`).

## Lizenz

MIT. Kein offizielles Produkt von Untis GmbH oder IServ GmbH.
