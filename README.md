# WLAN Qualitäts-Check

Eine einfache lokale Anwendung zur Überwachung der WLAN-Verbindungsqualität über längere Zeiträume.

## Features

### WLAN Qualitäts-Check
- ✅ Kontinuierliche Überwachung der WLAN-Qualität
- ✅ Echtzeit-Grafik mit Ping-Latenz und Signalstärke
- ✅ Download- und Upload-Geschwindigkeitsmessung
- ✅ Live-Statistiken während des Tests
- ✅ Test jederzeit beendbar
- ✅ Detaillierte Ergebniszusammenfassung am Ende

### Netzwerk-Monitoring
- ✅ Geräte-Scan im lokalen Netzwerk (ARP-Scan)
- ✅ Live Packet-Monitoring für alle erkannten Geräte
- ✅ Gruppierte Ansicht aller Geräte im Netzwerk
- ✅ Detailansicht pro Gerät mit gesendeten/empfangenen Paketen
- ✅ Protokoll-Informationen (TCP, UDP, ICMP)
- ✅ Port-Informationen für TCP/UDP-Pakete
- ✅ Einfache, übersichtliche Oberfläche (Wireshark-Alternative)

### Allgemein
- ✅ Modernes, schönes UI mit Tab-System
- ✅ Dark Theme

## Installation

### Für Windows (einfachste Methode):

1. **Doppelklicke auf `install.bat`** - Das Script installiert automatisch alle benötigten Pakete
2. **Für Netzwerk-Monitoring**: Doppelklicke auf `install_scapy.bat` - Installiert scapy (optional)
3. **WLAN-Check starten:**
   - **Normale Nutzung**: Doppelklicke auf `start.bat`
   - **Für Netzwerk-Monitoring**: Doppelklicke auf `start_admin.bat` (benötigt Admin-Rechte + scapy)

### Manuelle Installation:

1. Python 3.8 oder höher ist erforderlich (https://www.python.org/downloads/)

2. Installiere die benötigten Pakete:
   - Windows: `python -m pip install -r requirements.txt` oder `py -m pip install -r requirements.txt`
   - Linux/Mac: `pip3 install -r requirements.txt`

3. Starte die Anwendung:
   - Windows: `python wifi_check.py` oder `py wifi_check.py`
   - Linux/Mac: `python3 wifi_check.py`

## Verwendung

1. **Test starten**: Klicke auf "Test starten"
2. **Test überwachen**: Die Anwendung zeigt Echtzeit-Grafiken und Statistiken
3. **Test beenden**: Klicke jederzeit auf "Test beenden"
4. **Ergebnisse ansehen**: Nach dem Beenden wird automatisch eine Zusammenfassung angezeigt

## Was wird gemessen?

### WLAN Qualitäts-Check:
- **Ping-Latenz**: Antwortzeit der Netzwerkverbindung
- **Paketverlust**: Prozentualer Anteil fehlgeschlagener Verbindungen
- **Signalstärke**: WLAN-Signalqualität (Windows)
- **Download-Geschwindigkeit**: Download-Speed in Mbps
- **Upload-Geschwindigkeit**: Upload-Speed in Mbps

### Netzwerk-Monitoring:
- **Geräte-Erkennung**: Alle Geräte im lokalen Netzwerk
- **Packet-Capture**: Live-Überwachung des Netzwerk-Traffics
- **Traffic-Analyse**: Gesendete/empfangene Pakete pro Gerät
- **Protokoll-Details**: TCP, UDP, ICMP mit Port-Informationen

## Systemanforderungen

- Windows, Linux oder macOS
- Python 3.8+
- WLAN-Verbindung
- **Für Netzwerk-Monitoring**: Administratorrechte erforderlich (Windows/Linux)

## Hinweise

### Netzwerk-Monitoring
Das Netzwerk-Monitoring Feature erfordert:
- Installation von `scapy`: `pip install scapy`
- **Administrator-/Root-Rechte** zum Erfassen von Netzwerk-Paketen
- **Auf Windows**: Doppelklicke auf `start_admin.bat` - Das Script fordert automatisch Admin-Rechte an
  - Alternative: Rechtsklick auf `start_admin.bat` → "Als Administrator ausführen"
- **Auf Linux**: `sudo python wifi_check.py`

**Wichtig**: Das Netzwerk-Monitoring funktioniert nur im lokalen Netzwerk und erfasst nur Pakete, die Ihr Gerät sieht. Es ist eine einfachere Alternative zu Wireshark, aber nicht so mächtig.

