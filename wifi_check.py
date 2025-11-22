import tkinter as tk
from tkinter import ttk
import customtkinter as ctk
import threading
import time
import subprocess
import platform
import json
import re
from datetime import datetime, timedelta
from collections import deque, defaultdict
import statistics
import urllib.request
import urllib.error
import urllib.parse
from io import BytesIO
import socket
import struct
try:
    from scapy.all import ARP, Ether, srp, get_if_addr, conf, sniff, IP, TCP, UDP, ICMP, Raw, get_if_list
    from scapy.layers.l2 import getmacbyip
    from scapy.layers.http import HTTPRequest, HTTPResponse
    import ipaddress
    SCAPY_AVAILABLE = True
except ImportError as e:
    SCAPY_AVAILABLE = False
    HTTPRequest = None
    HTTPResponse = None
    print(f"Warnung: scapy nicht installiert. Netzwerk-Monitoring Feature nicht verfügbar.")
    print(f"Fehler: {e}")
    print("Installiere scapy mit: pip install scapy")
    print("Oder führe install_scapy.bat aus.")

# Matplotlib für Grafiken
import matplotlib.pyplot as plt
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure
import matplotlib.animation as animation

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

class WiFiCheckerApp:
    def __init__(self, root):
        self.root = root
        self.root.title("WLAN Qualitäts-Check")
        self.root.geometry("1600x1100")
        
        self.is_running = False
        self.test_thread = None
        self.start_time = None
        
        # Datenstrukturen für Messwerte
        self.ping_times = deque(maxlen=1000)
        self.packet_loss = deque(maxlen=1000)
        self.signal_strength = deque(maxlen=1000)
        self.download_speeds = deque(maxlen=200)  # Weniger Einträge für Speed-Tests
        self.upload_speeds = deque(maxlen=200)
        self.speed_timestamps = deque(maxlen=200)
        self.timestamps = deque(maxlen=1000)
        
        # Zähler für Geschwindigkeitstests
        self.test_counter = 0
        self.speed_test_interval = 30  # Alle 30 Sekunden einen Speed-Test
        
        # Ping-Ziel: Verwende 8.8.8.8 (Google DNS) direkt als Standard
        # Dies ist zuverlässiger als das Gateway zu ermitteln
        self.ping_target = '8.8.8.8'
        
        # Netzwerk-Monitoring Daten
        self.network_devices = {}  # {ip: {mac, hostname, packets_sent, packets_received, last_seen}}
        self.device_packets = defaultdict(list)  # {ip: [list of packets]}
        self.is_monitoring = False
        self.monitor_thread = None
        self.packet_count = 0
        
        # UI-Update-Throttling
        self.last_ui_update = 0
        self.ui_update_interval = 1.0  # Maximal alle 1 Sekunde UI aktualisieren
        self.pending_ui_updates = False
        
        self.setup_ui()
        
        # Teste das Ping-Ziel beim Start (nach UI-Setup)
        self.root.after(100, self.test_ping_target)
        
    def get_default_gateway(self):
        """Ermittelt das Standard-Gateway für Ping-Tests"""
        try:
            if platform.system() == "Windows":
                result = subprocess.run(['route', 'print', '0.0.0.0'], 
                                      capture_output=True, text=True, timeout=2)
                for line in result.stdout.split('\n'):
                    if '0.0.0.0' in line and '0.0.0.0' not in line.split()[0]:
                        parts = line.split()
                        if parts:
                            return parts[2] if len(parts) > 2 else '8.8.8.8'
                return '8.8.8.8'  # Google DNS als Fallback
            else:
                result = subprocess.run(['ip', 'route'], 
                                      capture_output=True, text=True, timeout=2)
                for line in result.stdout.split('\n'):
                    if 'default' in line:
                        return line.split()[2] if len(line.split()) > 2 else '8.8.8.8'
                return '8.8.8.8'
        except:
            return '8.8.8.8'  # Google DNS als Fallback
    
    def get_wifi_signal_strength(self):
        """Ermittelt die WLAN-Signalstärke (Windows)"""
        try:
            if platform.system() == "Windows":
                result = subprocess.run(['netsh', 'wlan', 'show', 'interfaces'], 
                                      capture_output=True, text=True, timeout=2)
                for line in result.stdout.split('\n'):
                    if 'Signal' in line or 'Signale' in line:
                        try:
                            signal = int(line.split('%')[0].split()[-1])
                            # Konvertiere in dBm (ungefähr)
                            # 100% = -50 dBm, 0% = -100 dBm
                            dbm = -50 - ((100 - signal) * 0.5)
                            return signal, dbm
                        except:
                            pass
            return None, None
        except:
            return None, None
    
    def test_ping_target(self):
        """Testet ob das Ping-Ziel erreichbar ist und gibt Warnung wenn nicht"""
        ping_time, success = self.ping_host(self.ping_target, count=1, timeout=3)
        if not success or ping_time is None:
            # Versuche alternatives Ziel
            alt_targets = ['1.1.1.1', '8.8.4.4']  # Cloudflare DNS, Google DNS Alt
            for alt_target in alt_targets:
                ping_time2, success2 = self.ping_host(alt_target, count=1, timeout=3)
                if success2 and ping_time2 is not None:
                    self.ping_target = alt_target
                    if hasattr(self, 'ping_target_label'):
                        self.ping_target_label.configure(text=f"Ping-Ziel: {alt_target} (Fallback)")
                    print(f"Ping-Test mit 8.8.8.8 fehlgeschlagen, verwende {alt_target}")
                    break
    
    def ping_host(self, host='8.8.8.8', count=1, timeout=3):
        """Führt einen Ping-Test durch und gibt Latenz zurück"""
        try:
            if platform.system() == "Windows":
                # Windows: -n = Anzahl, -w = Timeout in ms
                cmd = ['ping', '-n', str(count), '-w', str(timeout * 1000), host]
            else:
                # Linux/Mac: -c = Anzahl, -W = Timeout in Sekunden
                cmd = ['ping', '-c', str(count), '-W', str(timeout), host]
            
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout + 2, 
                                  encoding='utf-8', errors='ignore')
            
            output = result.stdout + result.stderr
            
            # Prüfe ob Ping erfolgreich war
            if result.returncode == 0:
                # Parse ping time mit regulären Ausdrücken
                if platform.system() == "Windows":
                    # Windows Format: "Zeit<1ms" oder "Zeit=5ms" oder "time<1ms" oder "time=5ms"
                    # Suche nach verschiedenen Mustern
                    patterns = [
                        r'(?:Zeit|time)[<=](\d+(?:\.\d+)?)\s*ms',  # Zeit<1ms oder time=5ms
                        r'(\d+(?:\.\d+)?)\s*ms',  # Fallback: beliebige Zahl gefolgt von ms
                    ]
                    
                    for pattern in patterns:
                        matches = re.findall(pattern, output, re.IGNORECASE)
                        if matches:
                            try:
                                # Nehme den letzten Match (meist der eigentliche Ping-Wert)
                                ping_time = float(matches[-1])
                                return ping_time, True
                            except (ValueError, IndexError):
                                continue
                    
                    # Alternative: Suche nach Statistik-Zeile
                    # Windows zeigt oft am Ende: "Durchschnitt = Xms"
                    stats_pattern = r'(?:Durchschnitt|Average)\s*=\s*(\d+(?:\.\d+)?)\s*ms'
                    match = re.search(stats_pattern, output, re.IGNORECASE)
                    if match:
                        try:
                            ping_time = float(match.group(1))
                            return ping_time, True
                        except ValueError:
                            pass
                    
                    # Wenn wir hier ankommen, war der Ping erfolgreich aber Zeit nicht parsbar
                    # Verwende 0.1ms als Fallback (sehr schneller Ping)
                    return 0.1, True
                else:
                    # Linux/Mac Format: "time=5.123 ms"
                    pattern = r'time=(\d+(?:\.\d+)?)\s*ms'
                    match = re.search(pattern, output)
                    if match:
                        try:
                            ping_time = float(match.group(1))
                            return ping_time, True
                        except ValueError:
                            pass
                    return None, True
            else:
                # Ping fehlgeschlagen
                return None, False
                
        except subprocess.TimeoutExpired:
            return None, False
        except Exception as e:
            # Bei unbekannten Fehlern, versuche es trotzdem
            return None, False
    
    def measure_download_speed(self, url=None, size_mb=10):
        """Misst die Download-Geschwindigkeit in Mbps"""
        try:
            # Verwendet einen öffentlichen Speedtest-Server
            # Alternativ kann auch ein großer File-URL verwendet werden
            if url is None:
                # Verwende einen öffentlichen Speedtest-Endpoint
                # Beispiel: ein Testfile von einem Speedtest-Server
                # Hier verwenden wir eine einfache Methode mit einem bekannten Server
                test_urls = [
                    'http://ipv4.download.thinkbroadband.com/10MB.zip',
                    'http://speedtest.tele2.net/10MB.zip',
                    'http://212.183.159.230/10MB.zip',
                ]
            else:
                test_urls = [url]
            
            best_speed = 0
            
            for test_url in test_urls:
                try:
                    start_time = time.time()
                    # Lade eine Datei herunter und messe die Zeit
                    req = urllib.request.Request(test_url)
                    req.add_header('User-Agent', 'Mozilla/5.0')
                    with urllib.request.urlopen(req, timeout=15) as response:
                        # Lese nur einen Teil der Datei für schnelleren Test
                        bytes_downloaded = 0
                        chunk_size = 8192  # 8 KB chunks
                        max_bytes = size_mb * 1024 * 1024  # Convert MB to bytes
                        
                        while bytes_downloaded < max_bytes and self.is_running:
                            chunk = response.read(chunk_size)
                            if not chunk:
                                break
                            bytes_downloaded += len(chunk)
                        
                        elapsed_time = time.time() - start_time
                        
                        if elapsed_time > 0:
                            # Berechne Geschwindigkeit: Bytes pro Sekunde -> Mbps
                            # 1 Mbps = 1.000.000 bits pro Sekunde = 125.000 bytes pro Sekunde
                            speed_mbps = (bytes_downloaded * 8) / (elapsed_time * 1_000_000)
                            best_speed = max(best_speed, speed_mbps)
                    
                    if best_speed > 0:
                        break  # Erfolgreicher Test
                        
                except (urllib.error.URLError, urllib.error.HTTPError, Exception) as e:
                    continue  # Versuche nächsten URL
            
            return best_speed if best_speed > 0 else None
            
        except Exception as e:
            return None
    
    def measure_upload_speed(self, url=None, size_mb=5):
        """Misst die Upload-Geschwindigkeit in Mbps"""
        try:
            # Für Upload verwenden wir einen öffentlichen Speedtest-Endpoint
            # Da echte Upload-Endpoints schwer zu finden sind, verwenden wir eine einfachere Methode
            # Wir simulieren einen Upload durch Senden von Daten
            
            # Erstelle Testdaten
            test_data = b'0' * (size_mb * 1024 * 1024)  # Größe in Bytes
            
            # Verwende einen öffentlichen Upload-Test-Endpoint
            upload_urls = [
                'https://httpbin.org/post',  # Testendpoint der Upload akzeptiert
                'http://httpbin.org/post',
            ]
            
            best_speed = 0
            
            for upload_url in upload_urls:
                try:
                    start_time = time.time()
                    
                    # Erstelle Request mit den Daten
                    req = urllib.request.Request(upload_url, data=test_data[:size_mb * 1024 * 1024])
                    req.add_header('User-Agent', 'Mozilla/5.0')
                    req.add_header('Content-Type', 'application/octet-stream')
                    
                    with urllib.request.urlopen(req, timeout=15) as response:
                        # Lese Antwort (nur um sicherzustellen dass Upload abgeschlossen ist)
                        response.read()
                    
                    elapsed_time = time.time() - start_time
                    
                    if elapsed_time > 0:
                        # Berechne Upload-Geschwindigkeit
                        speed_mbps = (len(test_data) * 8) / (elapsed_time * 1_000_000)
                        best_speed = max(best_speed, speed_mbps)
                    
                    if best_speed > 0:
                        break  # Erfolgreicher Test
                        
                except (urllib.error.URLError, urllib.error.HTTPError, Exception) as e:
                    continue  # Versuche nächsten URL
            
            return best_speed if best_speed > 0 else None
            
        except Exception as e:
            return None
    
    def setup_ui(self):
        """Erstellt die Benutzeroberfläche"""
        # Tab-Container
        self.tabview = ctk.CTkTabview(self.root)
        self.tabview.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        
        # Tab 1: WLAN Qualitäts-Check
        self.wifi_tab = self.tabview.add("WLAN-Check")
        self.setup_wifi_tab(self.wifi_tab)
        
        # Tab 2: Netzwerk-Monitoring (nur wenn scapy verfügbar)
        if SCAPY_AVAILABLE:
            self.network_tab = self.tabview.add("Netzwerk-Monitoring")
            self.setup_network_tab(self.network_tab)
        else:
            self.network_tab = self.tabview.add("Netzwerk-Monitoring")
            self.setup_network_tab_disabled(self.network_tab)
    
    def setup_wifi_tab(self, main_frame):
        """Erstellt die WLAN-Qualitäts-Check Oberfläche"""
        
        # Kopfbereich mit Controls
        header_frame = ctk.CTkFrame(main_frame)
        header_frame.pack(fill=tk.X, pady=(0, 10))
        
        # Titel und Status
        title_frame = ctk.CTkFrame(header_frame)
        title_frame.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=10, pady=10)
        
        self.title_label = ctk.CTkLabel(title_frame, text="WLAN Qualitäts-Check", 
                                       font=ctk.CTkFont(size=24, weight="bold"))
        self.title_label.pack(anchor=tk.W)
        
        self.status_label = ctk.CTkLabel(title_frame, text="Bereit zum Start", 
                                        font=ctk.CTkFont(size=14))
        self.status_label.pack(anchor=tk.W, pady=(5, 0))
        
        # Ping-Ziel Anzeige
        self.ping_target_label = ctk.CTkLabel(title_frame, text=f"Ping-Ziel: {self.ping_target}", 
                                             font=ctk.CTkFont(size=12))
        self.ping_target_label.pack(anchor=tk.W, pady=(5, 0))
        
        # Timer
        self.timer_label = ctk.CTkLabel(title_frame, text="Laufzeit: 00:00:00", 
                                       font=ctk.CTkFont(size=16))
        self.timer_label.pack(anchor=tk.W, pady=(5, 0))
        
        # Buttons
        button_frame = ctk.CTkFrame(header_frame)
        button_frame.pack(side=tk.RIGHT, padx=10, pady=10)
        
        self.start_button = ctk.CTkButton(button_frame, text="Test starten", 
                                         command=self.start_test, width=150, height=40,
                                         font=ctk.CTkFont(size=14))
        self.start_button.pack(side=tk.LEFT, padx=5)
        
        self.stop_button = ctk.CTkButton(button_frame, text="Test beenden", 
                                        command=self.stop_test, width=150, height=40,
                                        font=ctk.CTkFont(size=14),
                                        state=tk.DISABLED, fg_color="red", hover_color="darkred")
        self.stop_button.pack(side=tk.LEFT, padx=5)
        
        # Statistiken in Karten
        stats_frame = ctk.CTkFrame(main_frame)
        stats_frame.pack(fill=tk.X, pady=(0, 10))
        
        self.create_stat_card(stats_frame, "Durchschnitt Ping", "0 ms", 0)
        self.create_stat_card(stats_frame, "Aktueller Ping", "0 ms", 1)
        self.create_stat_card(stats_frame, "Paketverlust", "0%", 2)
        self.create_stat_card(stats_frame, "Signalstärke", "0%", 3)
        self.create_stat_card(stats_frame, "Download", "0 Mbps", 4)
        self.create_stat_card(stats_frame, "Upload", "0 Mbps", 5)
        
        self.stat_cards = []
        for i in range(6):
            card = stats_frame.winfo_children()[i]
            self.stat_cards.append(card)
        
        # Grafik-Bereich
        graph_frame = ctk.CTkFrame(main_frame)
        graph_frame.pack(fill=tk.BOTH, expand=True)
        
        self.setup_graph(graph_frame)
        
    def create_stat_card(self, parent, label_text, value_text, index):
        """Erstellt eine Statistik-Karte"""
        card = ctk.CTkFrame(parent)
        card.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=5, pady=5)
        
        label = ctk.CTkLabel(card, text=label_text, font=ctk.CTkFont(size=12))
        label.pack(pady=(10, 5))
        
        value = ctk.CTkLabel(card, text=value_text, font=ctk.CTkFont(size=20, weight="bold"))
        value.pack(pady=(0, 10))
        
        card.label = label
        card.value = value
    
    def setup_graph(self, parent):
        """Erstellt die Matplotlib-Grafik"""
        self.fig = Figure(figsize=(14, 10), dpi=100)
        self.ax1 = self.fig.add_subplot(221)  # Ping
        self.ax2 = self.fig.add_subplot(222)  # Signal
        self.ax3 = self.fig.add_subplot(223)  # Download
        self.ax4 = self.fig.add_subplot(224)  # Upload
        
        self.fig.patch.set_facecolor('#2b2b2b')
        self.ax1.set_facecolor('#1e1e1e')
        self.ax2.set_facecolor('#1e1e1e')
        
        # Ping-Grafik
        self.ax1.set_xlabel('Zeit', color='white')
        self.ax1.set_ylabel('Ping (ms)', color='white')
        self.ax1.set_title('Ping-Latenz', color='white', fontsize=14, fontweight='bold')
        self.ax1.tick_params(colors='white')
        self.ax1.grid(True, alpha=0.3)
        self.line1, = self.ax1.plot([], [], 'b-', linewidth=2, label='Ping')
        self.ax1.legend(loc='upper right')
        
        # Signalstärke-Grafik
        self.ax2.set_xlabel('Zeit', color='white')
        self.ax2.set_ylabel('Signalstärke (%)', color='white')
        self.ax2.set_title('WLAN Signalstärke', color='white', fontsize=12, fontweight='bold')
        self.ax2.tick_params(colors='white')
        self.ax2.grid(True, alpha=0.3)
        self.line2, = self.ax2.plot([], [], 'g-', linewidth=2, label='Signal')
        self.ax2.legend(loc='upper right')
        
        # Download-Geschwindigkeit
        self.ax3.set_xlabel('Messungen', color='white')
        self.ax3.set_ylabel('Geschwindigkeit (Mbps)', color='white')
        self.ax3.set_title('Download-Geschwindigkeit', color='white', fontsize=12, fontweight='bold')
        self.ax3.tick_params(colors='white')
        self.ax3.grid(True, alpha=0.3)
        self.ax3.set_facecolor('#1e1e1e')
        
        # Upload-Geschwindigkeit
        self.ax4.set_xlabel('Messungen', color='white')
        self.ax4.set_ylabel('Geschwindigkeit (Mbps)', color='white')
        self.ax4.set_title('Upload-Geschwindigkeit', color='white', fontsize=12, fontweight='bold')
        self.ax4.tick_params(colors='white')
        self.ax4.grid(True, alpha=0.3)
        self.ax4.set_facecolor('#1e1e1e')
        
        self.fig.tight_layout()
        
        self.canvas = FigureCanvasTkAgg(self.fig, parent)
        self.canvas.draw()
        self.canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
        
        # Animation starten
        self.ani = animation.FuncAnimation(self.fig, self.update_graph, interval=1000, blit=False, cache_frame_data=False)
    
    def update_graph(self, frame):
        """Aktualisiert die Grafik"""
        if len(self.timestamps) > 0:
            # Ping-Grafik
            times = list(range(len(self.ping_times)))
            pings = list(self.ping_times)
            
            self.ax1.clear()
            self.ax1.set_facecolor('#1e1e1e')
            self.ax1.set_xlabel('Messungen', color='white')
            self.ax1.set_ylabel('Ping (ms)', color='white')
            self.ax1.set_title('Ping-Latenz', color='white', fontsize=12, fontweight='bold')
            self.ax1.tick_params(colors='white')
            self.ax1.grid(True, alpha=0.3)
            
            if pings:
                self.ax1.plot(times, pings, 'b-', linewidth=2, label='Ping')
                if len(pings) > 1:
                    avg_ping = statistics.mean(pings)
                    self.ax1.axhline(y=avg_ping, color='r', linestyle='--', alpha=0.7, label=f'Durchschnitt: {avg_ping:.1f} ms')
            self.ax1.legend(loc='upper right')
            
            # Signalstärke-Grafik
            signals = list(self.signal_strength)
            self.ax2.clear()
            self.ax2.set_facecolor('#1e1e1e')
            self.ax2.set_xlabel('Messungen', color='white')
            self.ax2.set_ylabel('Signalstärke (%)', color='white')
            self.ax2.set_title('WLAN Signalstärke', color='white', fontsize=12, fontweight='bold')
            self.ax2.tick_params(colors='white')
            self.ax2.grid(True, alpha=0.3)
            self.ax2.set_ylim(0, 100)
            
            if signals:
                # Nur gültige Signale plotten
                valid_signals = [s for s in signals if s is not None and s > 0]
                if valid_signals:
                    valid_times = list(range(len(valid_signals)))
                    self.ax2.plot(valid_times, valid_signals, 'g-', linewidth=2, label='Signal')
                    if len(valid_signals) > 1:
                        avg_signal = statistics.mean(valid_signals)
                        self.ax2.axhline(y=avg_signal, color='y', linestyle='--', alpha=0.7, label=f'Durchschnitt: {avg_signal:.1f}%')
            self.ax2.legend(loc='upper right')
            
            # Download-Geschwindigkeit
            download_speeds = list(self.download_speeds)
            self.ax3.clear()
            self.ax3.set_facecolor('#1e1e1e')
            self.ax3.set_xlabel('Messungen', color='white')
            self.ax3.set_ylabel('Geschwindigkeit (Mbps)', color='white')
            self.ax3.set_title('Download-Geschwindigkeit', color='white', fontsize=12, fontweight='bold')
            self.ax3.tick_params(colors='white')
            self.ax3.grid(True, alpha=0.3)
            
            if download_speeds:
                valid_downloads = [d for d in download_speeds if d is not None and d > 0]
                if valid_downloads:
                    download_times = list(range(len(valid_downloads)))
                    self.ax3.plot(download_times, valid_downloads, 'c-', linewidth=2, label='Download')
                    if len(valid_downloads) > 1:
                        avg_download = statistics.mean(valid_downloads)
                        self.ax3.axhline(y=avg_download, color='orange', linestyle='--', alpha=0.7, label=f'Durchschnitt: {avg_download:.1f} Mbps')
            self.ax3.legend(loc='upper right')
            
            # Upload-Geschwindigkeit
            upload_speeds = list(self.upload_speeds)
            self.ax4.clear()
            self.ax4.set_facecolor('#1e1e1e')
            self.ax4.set_xlabel('Messungen', color='white')
            self.ax4.set_ylabel('Geschwindigkeit (Mbps)', color='white')
            self.ax4.set_title('Upload-Geschwindigkeit', color='white', fontsize=12, fontweight='bold')
            self.ax4.tick_params(colors='white')
            self.ax4.grid(True, alpha=0.3)
            
            if upload_speeds:
                valid_uploads = [u for u in upload_speeds if u is not None and u > 0]
                if valid_uploads:
                    upload_times = list(range(len(valid_uploads)))
                    self.ax4.plot(upload_times, valid_uploads, 'm-', linewidth=2, label='Upload')
                    if len(valid_uploads) > 1:
                        avg_upload = statistics.mean(valid_uploads)
                        self.ax4.axhline(y=avg_upload, color='orange', linestyle='--', alpha=0.7, label=f'Durchschnitt: {avg_upload:.1f} Mbps')
            self.ax4.legend(loc='upper right')
            
            self.canvas.draw()
    
    def start_test(self):
        """Startet den WLAN-Test"""
        self.is_running = True
        self.start_time = datetime.now()
        
        # Daten zurücksetzen
        self.ping_times.clear()
        self.packet_loss.clear()
        self.signal_strength.clear()
        self.download_speeds.clear()
        self.upload_speeds.clear()
        self.speed_timestamps.clear()
        self.timestamps.clear()
        self.test_counter = 0
        
        # UI aktualisieren
        self.start_button.configure(state=tk.DISABLED)
        self.stop_button.configure(state=tk.NORMAL)
        self.status_label.configure(text="Test läuft...", text_color="green")
        
        # Test-Thread starten
        self.test_thread = threading.Thread(target=self.test_loop, daemon=True)
        self.test_thread.start()
        
        # Timer aktualisieren
        self.update_timer()
    
    def stop_test(self):
        """Beendet den WLAN-Test"""
        self.is_running = False
        
        self.start_button.configure(state=tk.NORMAL)
        self.stop_button.configure(state=tk.DISABLED)
        self.status_label.configure(text="Test beendet", text_color="orange")
        
        # Ergebnisse anzeigen
        if len(self.ping_times) > 0:
            self.show_results()
    
    def update_timer(self):
        """Aktualisiert den Timer"""
        if self.is_running and self.start_time:
            elapsed = datetime.now() - self.start_time
            hours = int(elapsed.total_seconds() // 3600)
            minutes = int((elapsed.total_seconds() % 3600) // 60)
            seconds = int(elapsed.total_seconds() % 60)
            self.timer_label.configure(text=f"Laufzeit: {hours:02d}:{minutes:02d}:{seconds:02d}")
            self.root.after(1000, self.update_timer)
    
    def test_loop(self):
        """Haupt-Test-Schleife"""
        consecutive_failures = 0
        max_consecutive_failures = 3
        
        while self.is_running:
            # Ping-Test
            ping_time, success = self.ping_host(self.ping_target, count=1, timeout=2)
            
            if success and ping_time is not None:
                consecutive_failures = 0
                self.ping_times.append(ping_time)
                self.packet_loss.append(0)
            else:
                consecutive_failures += 1
                self.ping_times.append(None)
                self.packet_loss.append(1)
                if consecutive_failures >= max_consecutive_failures:
                    # Pause bei mehreren Fehlern
                    time.sleep(1)
            
            # Signalstärke messen
            signal_percent, signal_dbm = self.get_wifi_signal_strength()
            if signal_percent is not None:
                self.signal_strength.append(signal_percent)
            else:
                if len(self.signal_strength) > 0:
                    # Letzten Wert behalten wenn keine neue Messung
                    self.signal_strength.append(self.signal_strength[-1])
                else:
                    self.signal_strength.append(0)
            
            self.timestamps.append(datetime.now())
            
            # Geschwindigkeitsmessung alle X Sekunden
            self.test_counter += 1
            if self.test_counter >= (self.speed_test_interval // 2):  # Alle 30 Sekunden (bei 2 Sekunden Ping-Intervall)
                self.test_counter = 0
                
                # Speed-Tests in separatem Thread um Ping-Tests nicht zu blockieren
                def run_speed_tests():
                    if self.is_running:
                        # Download-Geschwindigkeit
                        self.root.after(0, lambda: self.status_label.configure(text="Messung: Download...", text_color="orange"))
                        download_speed = self.measure_download_speed(size_mb=5)  # Kleinere Datei für schnelleren Test
                        if download_speed is not None:
                            self.download_speeds.append(download_speed)
                        else:
                            self.download_speeds.append(None)
                        self.speed_timestamps.append(datetime.now())
                        
                        if self.is_running:
                            # Upload-Geschwindigkeit
                            self.root.after(0, lambda: self.status_label.configure(text="Messung: Upload...", text_color="orange"))
                            upload_speed = self.measure_upload_speed(size_mb=2)  # Kleinere Datei für schnelleren Test
                            if upload_speed is not None:
                                self.upload_speeds.append(upload_speed)
                            else:
                                self.upload_speeds.append(None)
                        
                        if self.is_running:
                            self.root.after(0, lambda: self.status_label.configure(text="Test läuft...", text_color="green"))
                
                # Starte Speed-Test in separatem Thread
                speed_thread = threading.Thread(target=run_speed_tests, daemon=True)
                speed_thread.start()
            
            # UI-Statistiken aktualisieren
            self.root.after(0, self.update_statistics)
            
            # Wartezeit zwischen Tests
            time.sleep(2)  # Alle 2 Sekunden einen Test
    
    def update_statistics(self):
        """Aktualisiert die Statistik-Anzeige"""
        if len(self.ping_times) > 0:
            valid_pings = [p for p in self.ping_times if p is not None]
            
            if valid_pings:
                avg_ping = statistics.mean(valid_pings)
                current_ping = valid_pings[-1] if valid_pings else 0
                
                self.stat_cards[0].value.configure(text=f"{avg_ping:.1f} ms")
                self.stat_cards[1].value.configure(text=f"{current_ping:.1f} ms")
            else:
                self.stat_cards[0].value.configure(text="N/A")
                self.stat_cards[1].value.configure(text="N/A")
            
            # Paketverlust
            if len(self.packet_loss) > 0:
                loss_rate = (sum(self.packet_loss) / len(self.packet_loss)) * 100
                self.stat_cards[2].value.configure(text=f"{loss_rate:.1f}%")
            else:
                self.stat_cards[2].value.configure(text="0%")
            
            # Signalstärke
            if len(self.signal_strength) > 0:
                current_signal = self.signal_strength[-1]
                self.stat_cards[3].value.configure(text=f"{current_signal}%")
            else:
                self.stat_cards[3].value.configure(text="0%")
            
            # Download-Geschwindigkeit
            if len(self.download_speeds) > 0:
                valid_downloads = [d for d in self.download_speeds if d is not None and d > 0]
                if valid_downloads:
                    current_download = valid_downloads[-1] if valid_downloads else 0
                    self.stat_cards[4].value.configure(text=f"{current_download:.1f} Mbps")
                else:
                    self.stat_cards[4].value.configure(text="-- Mbps")
            else:
                self.stat_cards[4].value.configure(text="0 Mbps")
            
            # Upload-Geschwindigkeit
            if len(self.upload_speeds) > 0:
                valid_uploads = [u for u in self.upload_speeds if u is not None and u > 0]
                if valid_uploads:
                    current_upload = valid_uploads[-1] if valid_uploads else 0
                    self.stat_cards[5].value.configure(text=f"{current_upload:.1f} Mbps")
                else:
                    self.stat_cards[5].value.configure(text="-- Mbps")
            else:
                self.stat_cards[5].value.configure(text="0 Mbps")
    
    def show_results(self):
        """Zeigt eine Zusammenfassung der Ergebnisse"""
        if len(self.ping_times) == 0:
            return
        
        # Erstelle Ergebnis-Fenster
        result_window = ctk.CTkToplevel(self.root)
        result_window.title("Testergebnisse")
        result_window.geometry("700x650")
        
        # Titel
        title = ctk.CTkLabel(result_window, text="Zusammenfassung der Testergebnisse", 
                            font=ctk.CTkFont(size=20, weight="bold"))
        title.pack(pady=20)
        
        # Berechne Statistiken
        valid_pings = [p for p in self.ping_times if p is not None]
        
        if valid_pings:
            min_ping = min(valid_pings)
            max_ping = max(valid_pings)
            avg_ping = statistics.mean(valid_pings)
            median_ping = statistics.median(valid_pings)
            
            try:
                std_dev = statistics.stdev(valid_pings)
            except:
                std_dev = 0
        else:
            min_ping = max_ping = avg_ping = median_ping = std_dev = 0
        
        total_tests = len(self.packet_loss)
        total_losses = sum(self.packet_loss)
        loss_percentage = (total_losses / total_tests * 100) if total_tests > 0 else 0
        
        avg_signal = statistics.mean(self.signal_strength) if len(self.signal_strength) > 0 else 0
        
        # Download/Upload Statistiken
        valid_downloads = [d for d in self.download_speeds if d is not None and d > 0]
        valid_uploads = [u for u in self.upload_speeds if u is not None and u > 0]
        
        if valid_downloads:
            avg_download = statistics.mean(valid_downloads)
            min_download = min(valid_downloads)
            max_download = max(valid_downloads)
            download_count = len(valid_downloads)
        else:
            avg_download = min_download = max_download = 0
            download_count = 0
        
        if valid_uploads:
            avg_upload = statistics.mean(valid_uploads)
            min_upload = min(valid_uploads)
            max_upload = max(valid_uploads)
            upload_count = len(valid_uploads)
        else:
            avg_upload = min_upload = max_upload = 0
            upload_count = 0
        
        elapsed_time = datetime.now() - self.start_time if self.start_time else timedelta(0)
        
        # Ergebnisse anzeigen
        results_text = f"""
Testdauer: {str(elapsed_time).split('.')[0]}

Ping-Statistiken:
  • Durchschnitt: {avg_ping:.2f} ms
  • Median: {median_ping:.2f} ms
  • Minimum: {min_ping:.2f} ms
  • Maximum: {max_ping:.2f} ms
  • Standardabweichung: {std_dev:.2f} ms

Verbindungsqualität:
  • Gesamte Tests: {total_tests}
  • Fehlgeschlagene Tests: {total_losses}
  • Paketverlust: {loss_percentage:.2f}%

Signalstärke:
  • Durchschnitt: {avg_signal:.1f}%

Download-Geschwindigkeit:
  • Durchschnitt: {avg_download:.2f} Mbps
  • Minimum: {min_download:.2f} Mbps
  • Maximum: {max_download:.2f} Mbps
  • Messungen: {download_count}

Upload-Geschwindigkeit:
  • Durchschnitt: {avg_upload:.2f} Mbps
  • Minimum: {min_upload:.2f} Mbps
  • Maximum: {max_upload:.2f} Mbps
  • Messungen: {upload_count}

Bewertung:
"""
        
        # Bewertung hinzufügen
        if avg_ping < 20 and loss_percentage < 1:
            rating = "Ausgezeichnet ✓"
            rating_color = "green"
        elif avg_ping < 50 and loss_percentage < 5:
            rating = "Gut ✓"
            rating_color = "lightgreen"
        elif avg_ping < 100 and loss_percentage < 10:
            rating = "Akzeptabel ⚠"
            rating_color = "yellow"
        else:
            rating = "Schlecht ✗"
            rating_color = "red"
        
        results_text += f"  • {rating}"
        
        # Textfeld
        text_widget = ctk.CTkTextbox(result_window, width=650, height=500, 
                                     font=ctk.CTkFont(size=13))
        text_widget.pack(pady=20, padx=20, fill=tk.BOTH, expand=True)
        text_widget.insert("1.0", results_text)
        text_widget.configure(state="disabled")
        
        # Schließen-Button
        close_btn = ctk.CTkButton(result_window, text="Schließen", 
                                 command=result_window.destroy, width=200, height=40)
        close_btn.pack(pady=20)
    
    def setup_network_tab_disabled(self, main_frame):
        """Zeigt Warnung an wenn scapy nicht verfügbar ist"""
        warning_frame = ctk.CTkFrame(main_frame)
        warning_frame.pack(fill=tk.BOTH, expand=True)
        
        warning_label = ctk.CTkLabel(warning_frame, 
                                    text="Netzwerk-Monitoring nicht verfügbar\n\n"
                                         "scapy ist nicht installiert.\n"
                                         "Bitte installiere scapy mit:\n"
                                         "pip install scapy\n\n"
                                         "Hinweis: Auf Windows und Linux werden meist\n"
                                         "Administratorrechte benötigt.",
                                    font=ctk.CTkFont(size=16),
                                    justify=tk.CENTER)
        warning_label.pack(expand=True)
    
    def setup_network_tab(self, main_frame):
        """Erstellt die Netzwerk-Monitoring Oberfläche"""
        # Header mit Buttons
        header_frame = ctk.CTkFrame(main_frame)
        header_frame.pack(fill=tk.X, pady=10, padx=10)
        
        title_label = ctk.CTkLabel(header_frame, text="Netzwerk-Monitoring", 
                                   font=ctk.CTkFont(size=24, weight="bold"))
        title_label.pack(side=tk.LEFT, padx=10, pady=10)
        
        button_frame = ctk.CTkFrame(header_frame)
        button_frame.pack(side=tk.RIGHT, padx=10, pady=10)
        
        self.scan_button = ctk.CTkButton(button_frame, text="Geräte scannen", 
                                        command=self.scan_network_devices, 
                                        width=150, height=40, font=ctk.CTkFont(size=14))
        self.scan_button.pack(side=tk.LEFT, padx=5)
        
        self.monitor_button = ctk.CTkButton(button_frame, text="Monitoring starten", 
                                           command=self.toggle_monitoring,
                                           width=150, height=40, font=ctk.CTkFont(size=14),
                                           fg_color="green", hover_color="darkgreen")
        self.monitor_button.pack(side=tk.LEFT, padx=5)
        
        self.monitor_status_label = ctk.CTkLabel(header_frame, text="Bereit", 
                                                 font=ctk.CTkFont(size=14))
        self.monitor_status_label.pack(side=tk.RIGHT, padx=20)
        
        # Haupt-Container mit zwei Spalten
        main_container = ctk.CTkFrame(main_frame)
        main_container.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        
        # Linke Spalte: Geräteliste
        left_frame = ctk.CTkFrame(main_container)
        left_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=False, padx=(0, 5))
        left_frame.configure(width=500)
        
        device_list_label = ctk.CTkLabel(left_frame, text="Geräte im Netzwerk", 
                                        font=ctk.CTkFont(size=16, weight="bold"))
        device_list_label.pack(pady=10)
        
        # Scrollable Geräteliste
        self.device_listbox_frame = ctk.CTkScrollableFrame(left_frame, width=480, height=600)
        self.device_listbox_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        
        self.device_widgets = {}  # {ip: widget}
        
        # Rechte Spalte: Detailansicht
        right_frame = ctk.CTkFrame(main_container)
        right_frame.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True, padx=(5, 0))
        
        detail_label = ctk.CTkLabel(right_frame, text="Traffic-Details", 
                                   font=ctk.CTkFont(size=16, weight="bold"))
        detail_label.pack(pady=10)
        
        # Ausgewähltes Gerät Info
        self.selected_device_info = ctk.CTkLabel(right_frame, text="Wähle ein Gerät aus", 
                                                font=ctk.CTkFont(size=14))
        self.selected_device_info.pack(pady=10)
        
        self.selected_device_ip = None
        
        # Scrollable Packet-Liste
        self.packet_listbox_frame = ctk.CTkScrollableFrame(right_frame, height=600)
        self.packet_listbox_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        
        self.packet_widgets = []
    
    def subnet_mask_to_cidr(self, subnet_mask):
        """Konvertiert Subnetz-Maske (z.B. 255.255.255.0) zu CIDR (/24)"""
        try:
            parts = subnet_mask.split('.')
            if len(parts) != 4:
                return 24  # Fallback
            binary_str = ''.join([bin(int(x))[2:].zfill(8) for x in parts])
            return binary_str.count('1')
        except:
            return 24  # Fallback
    
    def get_network_range(self):
        """Ermittelt das lokale Netzwerk-Subnetz mit Subnetz-Maske"""
        try:
            if platform.system() == "Windows":
                # Windows: ipconfig ausführen
                result = subprocess.run(['ipconfig'], capture_output=True, text=True, timeout=5)
                output = result.stdout
                
                # Parse ipconfig Output
                lines = output.split('\n')
                adapter_name = None
                current_ip = None
                subnet_mask = None
                
                for i, line in enumerate(lines):
                    line_stripped = line.strip()
                    
                    # Adapter-Namen erkennen
                    if line_stripped and not line_stripped.startswith(' ') and ':' in line_stripped:
                        adapter_name = line_stripped.split(':')[0]
                        current_ip = None
                        subnet_mask = None
                    
                    # IPv4-Adresse finden
                    if ('IPv4' in line or 'IP-Adresse' in line or 'IP Address' in line) and ':' in line:
                        ip_match = re.search(r'(\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})', line)
                        if ip_match:
                            ip = ip_match.group(1)
                            # Prüfe ob es keine Loopback-Adresse ist
                            if ip != "127.0.0.1" and not ip.startswith("169.254"):
                                current_ip = ip
                                subnet_mask = None  # Zurücksetzen, suche die Maske für diese IP
                    
                    # Subnetz-Maske finden (sollte direkt nach der IP stehen)
                    if current_ip and ('Subnet' in line or 'Subnetzmaske' in line or 'Subnet Mask' in line) and ':' in line:
                        mask_match = re.search(r'(\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})', line)
                        if mask_match:
                            subnet_mask = mask_match.group(1)
                            
                            # Berechne Netzwerk
                            try:
                                if subnet_mask:
                                    cidr = self.subnet_mask_to_cidr(subnet_mask)
                                    network = ipaddress.IPv4Network(f"{current_ip}/{cidr}", strict=False)
                                    network_str = str(network)
                                    print(f"Netzwerk gefunden: {network_str} (IP: {current_ip}, Maske: {subnet_mask})")
                                    return network_str
                                else:
                                    # Fallback: /24 annehmen
                                    parts = current_ip.split('.')
                                    network_str = f"{parts[0]}.{parts[1]}.{parts[2]}.0/24"
                                    print(f"Netzwerk gefunden (Fallback): {network_str} (IP: {current_ip})")
                                    return network_str
                            except Exception as e:
                                print(f"Fehler beim Erstellen des Netzwerks: {e}")
                                continue
                
                # Wenn wir hier sind, haben wir keine vollständige Info gefunden
                # Versuche zumindest die IP zu verwenden
                if current_ip and current_ip != "0.0.0.0":
                    parts = current_ip.split('.')
                    network_str = f"{parts[0]}.{parts[1]}.{parts[2]}.0/24"
                    print(f"Netzwerk gefunden (nur IP): {network_str}")
                    return network_str
            
            else:
                # Linux/Mac
                result = subprocess.run(['ip', 'addr'], capture_output=True, text=True, timeout=5)
                for line in result.stdout.split('\n'):
                    if 'inet ' in line and '/' in line and '127.0.0.1' not in line:
                        # Format: inet 192.168.1.100/24
                        match = re.search(r'inet (\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})/(\d+)', line)
                        if match:
                            ip_addr = match.group(1)
                            cidr = match.group(2)
                            if ip_addr != "127.0.0.1":
                                network = ipaddress.IPv4Network(f"{ip_addr}/{cidr}", strict=False)
                                print(f"Netzwerk gefunden: {network}")
                                return str(network)
        
        except Exception as e:
            print(f"Fehler bei Netzwerk-Erkennung: {e}")
            import traceback
            traceback.print_exc()
        
        # Fallback
        print("WARNUNG: Konnte Netzwerk nicht automatisch erkennen, verwende Fallback 192.168.1.0/24")
        return "192.168.1.0/24"
    
    def scan_network_devices(self):
        """Scannt das Netzwerk nach Geräten"""
        if not SCAPY_AVAILABLE:
            return
        
        self.scan_button.configure(state=tk.DISABLED, text="Scanne...")
        self.monitor_status_label.configure(text="Scanne Netzwerk...")
        
        def scan_thread():
            try:
                # Versuche zuerst die echte IP und Subnetz-Maske aus ipconfig zu bekommen
                real_ip = None
                subnet_mask = None
                if platform.system() == "Windows":
                    try:
                        result = subprocess.run(['ipconfig'], capture_output=True, text=True, timeout=5)
                        lines = result.stdout.split('\n')
                        for i, line in enumerate(lines):
                            if ('IPv4' in line or 'IP-Adresse' in line or 'IP Address' in line) and ':' in line:
                                ip_match = re.search(r'(\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})', line)
                                if ip_match:
                                    ip = ip_match.group(1)
                                    if ip != "127.0.0.1" and not ip.startswith("169.254"):
                                        real_ip = ip
                                        print(f"IP aus ipconfig gefunden: {real_ip}")
                                        
                                        # Suche Subnetz-Maske in den nächsten Zeilen
                                        for j in range(i+1, min(i+10, len(lines))):
                                            if ('Subnet' in lines[j] or 'Subnetzmaske' in lines[j] or 'Subnet Mask' in lines[j]) and ':' in lines[j]:
                                                mask_match = re.search(r'(\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})', lines[j])
                                                if mask_match:
                                                    subnet_mask = mask_match.group(1)
                                                    print(f"Subnetz-Maske gefunden: {subnet_mask}")
                                                    break
                                        if real_ip:
                                            break
                    except Exception as e:
                        print(f"Fehler beim Lesen von ipconfig: {e}")
                
                # Bestimme Netzwerk
                network = None
                if real_ip:
                    if subnet_mask:
                        try:
                            cidr = self.subnet_mask_to_cidr(subnet_mask)
                            network_obj = ipaddress.IPv4Network(f"{real_ip}/{cidr}", strict=False)
                            network = str(network_obj)
                            print(f"Netzwerk berechnet: {network} (IP: {real_ip}, Maske: {subnet_mask}, CIDR: /{cidr})")
                        except Exception as e:
                            print(f"Fehler beim Berechnen des Netzwerks: {e}")
                            # Fallback: /24 annehmen
                            parts = real_ip.split('.')
                            network = f"{parts[0]}.{parts[1]}.{parts[2]}.0/24"
                            print(f"Netzwerk (Fallback /24): {network}")
                    else:
                        # Fallback: /24 annehmen wenn keine Maske gefunden
                        parts = real_ip.split('.')
                        network = f"{parts[0]}.{parts[1]}.{parts[2]}.0/24"
                        print(f"Netzwerk (Fallback /24, keine Maske): {network}")
                
                # Falls immer noch kein Netzwerk, verwende get_network_range()
                if not network:
                    network = self.get_network_range()
                    print(f"Netzwerk von get_network_range(): {network}")
                
                # Aktualisiere Status
                self.root.after(0, lambda: self.monitor_status_label.configure(
                    text=f"Scanne Netzwerk {network}..."))
                
                # Erstelle Netzwerk-Objekt
                try:
                    net = ipaddress.IPv4Network(network, strict=False)
                    total_ips = net.num_addresses
                    
                    # Erstelle Liste aller IPs im Netzwerk
                    ip_list = [str(ip) for ip in net.hosts()]  # Alle Hosts außer Netzwerk und Broadcast
                    
                    self.root.after(0, lambda: self.monitor_status_label.configure(
                        text=f"Scanne {len(ip_list)} IPs im Netzwerk {network}..."))
                    
                except Exception as e:
                    self.root.after(0, lambda: self.monitor_status_label.configure(
                        text=f"Fehler beim Parsen des Netzwerks: {str(e)}"))
                    self.root.after(0, lambda: self.scan_button.configure(state=tk.NORMAL, text="Geräte scannen"))
                    return
                
                # Setze das richtige Interface für scapy
                selected_interface = None
                try:
                    # Finde das aktive Interface
                    if_list = get_if_list()
                    print(f"Verfügbare Interfaces: {if_list}")
                    
                    # Wenn wir die echte IP haben, finde das passende Interface
                    if real_ip:
                        try:
                            ip_addr = ipaddress.IPv4Address(real_ip)
                            # Finde Interface mit dieser IP oder im selben Netzwerk
                            for iface in if_list:
                                try:
                                    iface_ip = get_if_addr(iface)
                                    if iface_ip == real_ip:
                                        conf.iface = iface
                                        selected_interface = iface
                                        print(f"Interface ausgewählt (IP-Match): {iface} (IP: {iface_ip})")
                                        break
                                    elif iface_ip and iface_ip != "127.0.0.1" and iface_ip != "0.0.0.0":
                                        try:
                                            iface_ip_addr = ipaddress.IPv4Address(iface_ip)
                                            if iface_ip_addr in net:
                                                conf.iface = iface
                                                selected_interface = iface
                                                print(f"Interface ausgewählt (Netzwerk-Match): {iface} (IP: {iface_ip})")
                                                break
                                        except:
                                            pass
                                except:
                                    continue
                        except:
                            pass
                    
                    # Fallback: Suche erstes Interface im Netzwerk
                    if not selected_interface:
                        for iface in if_list:
                            try:
                                ip = get_if_addr(iface)
                                if ip and ip != "127.0.0.1" and ip != "0.0.0.0" and not ip.startswith("169.254"):
                                    # Prüfe ob diese IP im Netzwerk liegt
                                    try:
                                        if ipaddress.IPv4Address(ip) in net:
                                            conf.iface = iface
                                            selected_interface = iface
                                            print(f"Interface ausgewählt (Netzwerk-Prüfung): {iface} (IP: {ip})")
                                            break
                                    except:
                                        pass
                            except Exception as e:
                                continue
                    
                except Exception as e:
                    print(f"Fehler bei Interface-Auswahl: {e}")
                
                # Letzter Fallback: Verwende das erste nicht-Loopback Interface (ohne IP-Check)
                if not selected_interface:
                    print("WARNUNG: Kein passendes Interface gefunden per IP, verwende erstes aktives Interface")
                    try:
                        if_list = get_if_list()
                        for iface in if_list:
                            # Filtere Loopback raus
                            if 'Loopback' not in iface and 'loopback' not in iface.lower():
                                conf.iface = iface
                                selected_interface = iface
                                print(f"Verwende erstes aktives Interface: {iface}")
                                break
                    except:
                        pass
                
                # Alternative: IPs einzeln scannen (zuverlässiger auf Windows)
                print(f"Starte ARP-Scan für Netzwerk {network}...")
                print(f"Verwende Interface: {conf.iface if hasattr(conf, 'iface') else 'Default'}")
                
                # Versuche zuerst den Broadcast-Ansatz
                devices = {}
                answered_list = []
                
                try:
                    # ARP-Anfrage an alle IPs im Netzwerk
                    arp_request = ARP(pdst=network)
                    broadcast = Ether(dst="ff:ff:ff:ff:ff:ff")
                    arp_request_broadcast = broadcast / arp_request
                    
                    # Längeres Timeout für bessere Ergebnisse
                    print("Sende ARP-Broadcast...")
                    answered_list, unanswered_list = srp(arp_request_broadcast, 
                                                       timeout=3, 
                                                       retry=1, 
                                                       verbose=False,
                                                       inter=0.05)  # 50ms zwischen Paketen
                    
                    print(f"ARP-Broadcast: {len(answered_list)} Antworten erhalten")
                    
                except Exception as e:
                    print(f"Fehler bei Broadcast-Scan: {e}")
                    import traceback
                    traceback.print_exc()
                
                # Lese auch die ARP-Tabelle des Systems aus (zeigt bekannte Geräte)
                print("Lese ARP-Tabelle des Systems...")
                arp_table_devices = {}
                if platform.system() == "Windows":
                    try:
                        result = subprocess.run(['arp', '-a'], capture_output=True, text=True, timeout=5)
                        for line in result.stdout.split('\n'):
                            # Format: 192.168.178.1    xx-xx-xx-xx-xx-xx    dynamisch
                            match = re.search(r'(\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})\s+([0-9a-fA-F]{2}[:-][0-9a-fA-F]{2}[:-][0-9a-fA-F]{2}[:-][0-9a-fA-F]{2}[:-][0-9a-fA-F]{2}[:-][0-9a-fA-F]{2})', line)
                            if match:
                                ip = match.group(1)
                                mac_raw = match.group(2)
                                # Normalisiere MAC-Adresse
                                mac = mac_raw.replace('-', ':').lower()
                                
                                # Prüfe ob IP im Netzwerk liegt und nicht Broadcast ist
                                try:
                                    ip_obj = ipaddress.IPv4Address(ip)
                                    # Filtere Broadcast-IPs raus
                                    if ip.endswith('.255') or ip.endswith('.0'):
                                        continue
                                    
                                    if ip_obj in net:
                                        hostname = "Unbekannt"
                                        try:
                                            hostname = socket.gethostbyaddr(ip)[0]
                                        except:
                                            pass
                                        
                                        arp_table_devices[ip] = {
                                            'mac': mac,
                                            'hostname': hostname,
                                            'packets_sent': 0,
                                            'packets_received': 0,
                                            'last_seen': datetime.now()
                                        }
                                        print(f"Gerät aus ARP-Tabelle: {ip} ({mac}) - {hostname}")
                                except:
                                    pass
                    except Exception as e:
                        print(f"Fehler beim Lesen der ARP-Tabelle: {e}")
                
                # Füge ARP-Tabelle-Geräte hinzu
                devices.update(arp_table_devices)
                
                # Wenn Broadcast nur wenige Geräte gefunden hat (< 5), führe auch Einzel-IP-Scan aus
                # Oder wenn Broadcast nichts gefunden hat
                if len(answered_list) == 0:
                    print("Broadcast-Scan fand keine Geräte, starte Einzel-IP-Scan...")
                    do_individual_scan = True
                elif len(devices) < 5:
                    print(f"Broadcast-Scan fand nur {len(devices)} Geräte, starte zusätzlichen Einzel-IP-Scan...")
                    do_individual_scan = True
                else:
                    do_individual_scan = False
                
                if do_individual_scan:
                    # Hole IP-Liste
                    ip_list = [str(ip) for ip in net.hosts()]
                    total_ips = len(ip_list)
                    
                    # Scanne alle IPs (kann etwas dauern)
                    print(f"Scanne {total_ips} IPs einzeln...")
                    self.root.after(0, lambda: self.monitor_status_label.configure(
                        text=f"Scanne IPs einzeln (0/{total_ips})..."))
                    
                    scanned = 0
                    found_count = 0
                    for target_ip in ip_list:
                        try:
                            arp_req = ARP(pdst=target_ip)
                            ether = Ether(dst="ff:ff:ff:ff:ff:ff")
                            packet = ether / arp_req
                            
                            # Kürzeres Timeout für schnellere Scans
                            ans, unans = srp(packet, timeout=0.2, verbose=False, retry=0)
                            
                            if ans:
                                for sent, received in ans:
                                    ip = received.psrc
                                    mac = received.hwsrc
                                    
                                    hostname = "Unbekannt"
                                    try:
                                        hostname = socket.gethostbyaddr(ip)[0]
                                    except:
                                        pass
                                    
                                    devices[ip] = {
                                        'mac': mac,
                                        'hostname': hostname,
                                        'packets_sent': 0,
                                        'packets_received': 0,
                                        'last_seen': datetime.now()
                                    }
                                    found_count += 1
                                    print(f"Gerät gefunden ({found_count}): {ip} ({mac}) - {hostname}")
                            
                            scanned += 1
                            # Update UI alle 20 IPs oder bei jedem Fund
                            if scanned % 20 == 0 or (ans and found_count > 0):
                                self.root.after(0, lambda s=scanned, t=total_ips, f=found_count: 
                                    self.monitor_status_label.configure(
                                        text=f"Scanne IPs einzeln ({s}/{t})... {f} Geräte gefunden"))
                            
                            # Keine Pause mehr für schnellere Scans
                            
                        except Exception as e:
                            scanned += 1
                            continue
                    
                    print(f"Einzel-IP-Scan abgeschlossen: {len(devices)} Geräte gefunden")
                    
                    # Wenn einzelner Scan erfolgreich war, verwende diese Geräte
                    if devices:
                        self.network_devices.update(devices)
                        self.root.after(0, self.update_device_list)
                        self.root.after(0, lambda: self.scan_button.configure(state=tk.NORMAL, text="Geräte scannen"))
                        self.root.after(0, lambda: self.monitor_status_label.configure(
                            text=f"{len(devices)} Geräte gefunden (Einzelscan)"))
                        return
                
                # Verarbeite Broadcast-Ergebnisse
                found_count = len(answered_list)
                print(f"Broadcast-Scan: {found_count} Geräte gefunden")
                
                for element in answered_list:
                    ip = element[1].psrc
                    mac = element[1].hwsrc
                    
                    # Versuche Hostname zu ermitteln
                    hostname = "Unbekannt"
                    try:
                        hostname = socket.gethostbyaddr(ip)[0]
                    except:
                        pass
                    
                    print(f"Gerät gefunden: {ip} ({mac}) - {hostname}")
                    
                    # Prüfe ob Gerät bereits existiert
                    if ip not in self.network_devices:
                        devices[ip] = {
                            'mac': mac,
                            'hostname': hostname,
                            'packets_sent': 0,
                            'packets_received': 0,
                            'last_seen': datetime.now()
                        }
                    else:
                        # Update existierendes Gerät
                        devices[ip] = self.network_devices[ip].copy()
                        devices[ip]['mac'] = mac
                        devices[ip]['hostname'] = hostname
                        devices[ip]['last_seen'] = datetime.now()
                
                found_count = len(devices)
                
                self.root.after(0, lambda: self.monitor_status_label.configure(
                    text=f"{found_count} Geräte gefunden, analysiere..."))
                
                for element in answered_list:
                    ip = element[1].psrc
                    mac = element[1].hwsrc
                    
                    # Versuche Hostname zu ermitteln
                    hostname = "Unbekannt"
                    try:
                        hostname = socket.gethostbyaddr(ip)[0]
                    except:
                        pass
                    
                    # Prüfe ob Gerät bereits existiert
                    if ip not in self.network_devices:
                        devices[ip] = {
                            'mac': mac,
                            'hostname': hostname,
                            'packets_sent': 0,
                            'packets_received': 0,
                            'last_seen': datetime.now()
                        }
                    else:
                        # Update existierendes Gerät
                        devices[ip] = self.network_devices[ip].copy()
                        devices[ip]['mac'] = mac
                        devices[ip]['hostname'] = hostname
                        devices[ip]['last_seen'] = datetime.now()
                
                # Füge eigene IP hinzu falls nicht schon vorhanden
                try:
                    if SCAPY_AVAILABLE:
                        my_ip = get_if_addr(conf.iface)
                        if my_ip and my_ip != "127.0.0.1":
                            if my_ip not in devices:
                                try:
                                    my_mac = getmacbyip(my_ip)
                                    devices[my_ip] = {
                                        'mac': my_mac if my_mac else "Unbekannt",
                                        'hostname': socket.gethostname(),
                                        'packets_sent': 0,
                                        'packets_received': 0,
                                        'last_seen': datetime.now()
                                    }
                                except:
                                    pass
                except:
                    pass
                
                self.network_devices.update(devices)
                
                # UI aktualisieren
                self.root.after(0, self.update_device_list)
                self.root.after(0, lambda: self.scan_button.configure(state=tk.NORMAL, text="Geräte scannen"))
                self.root.after(0, lambda: self.monitor_status_label.configure(
                    text=f"{len(devices)} Geräte gefunden (Netzwerk: {network})"))
                
            except Exception as e:
                import traceback
                error_msg = f"Fehler: {str(e)}"
                print(f"Scan-Fehler: {traceback.format_exc()}")
                self.root.after(0, lambda: self.monitor_status_label.configure(text=error_msg))
                self.root.after(0, lambda: self.scan_button.configure(state=tk.NORMAL, text="Geräte scannen"))
        
        threading.Thread(target=scan_thread, daemon=True).start()
    
    def batch_update_ui(self):
        """Aktualisiert die UI in einem Batch (weniger Lag)"""
        if self.pending_ui_updates:
            self.update_device_list()
            if self.selected_device_ip:
                self.update_packet_list(self.selected_device_ip)
            self.pending_ui_updates = False
    
    def update_device_list(self):
        """Aktualisiert die Geräteliste in der UI"""
        # Versuche nur geänderte Geräte zu aktualisieren, nicht alles neu rendern
        try:
            # Erstelle Set von aktuellen IPs
            current_ips = set(self.network_devices.keys())
            existing_ips = set(self.device_widgets.keys())
            
            # Lösche entfernte Geräte
            for ip in existing_ips - current_ips:
                if ip in self.device_widgets:
                    self.device_widgets[ip].destroy()
                    del self.device_widgets[ip]
            
            # Aktualisiere existierende oder füge neue hinzu
            for ip, device_info in sorted(self.network_devices.items()):
                if ip in self.device_widgets:
                    # Update existierendes Widget (schneller)
                    self.update_device_widget(ip, device_info)
                else:
                    # Erstelle neues Widget
                    self.create_device_widget(ip, device_info)
        except:
            # Fallback: Komplett neu rendern bei Fehlern
            for widget in self.device_listbox_frame.winfo_children():
                widget.destroy()
            self.device_widgets.clear()
            
            for ip, device_info in sorted(self.network_devices.items()):
                self.create_device_widget(ip, device_info)
    
    def create_device_widget(self, ip, device_info):
        """Erstellt ein neues Geräte-Widget"""
        device_frame = ctk.CTkFrame(self.device_listbox_frame)
        device_frame.pack(fill=tk.X, pady=5, padx=5)
        
        # Hauptinfo
        info_frame = ctk.CTkFrame(device_frame)
        info_frame.pack(fill=tk.X, padx=5, pady=5)
        
        hostname_label = ctk.CTkLabel(info_frame, text=device_info['hostname'], 
                                     font=ctk.CTkFont(size=14, weight="bold"))
        hostname_label.pack(side=tk.LEFT, padx=5)
        
        ip_label = ctk.CTkLabel(info_frame, text=f"IP: {ip}", 
                               font=ctk.CTkFont(size=12))
        ip_label.pack(side=tk.LEFT, padx=5)
        
        mac_label = ctk.CTkLabel(info_frame, text=f"MAC: {device_info['mac']}", 
                                font=ctk.CTkFont(size=11))
        mac_label.pack(side=tk.LEFT, padx=5)
        
        # Traffic-Info
        traffic_frame = ctk.CTkFrame(device_frame)
        traffic_frame.pack(fill=tk.X, padx=5, pady=(0, 5))
        
        sent_label = ctk.CTkLabel(traffic_frame, 
                                 text=f"Gesendet: {device_info['packets_sent']} Pakete",
                                 font=ctk.CTkFont(size=11))
        sent_label.pack(side=tk.LEFT, padx=5)
        
        recv_label = ctk.CTkLabel(traffic_frame, 
                                 text=f"Empfangen: {device_info['packets_received']} Pakete",
                                 font=ctk.CTkFont(size=11))
        recv_label.pack(side=tk.LEFT, padx=5)
        
        # Klick-Handler
        def on_device_click(ip_addr=ip):
            self.select_device(ip_addr)
        
        device_frame.bind("<Button-1>", lambda e, ip=ip: on_device_click(ip))
        for widget in [device_frame, info_frame, traffic_frame, hostname_label, ip_label, mac_label, sent_label, recv_label]:
            widget.bind("<Button-1>", lambda e, ip=ip: on_device_click(ip))
        
        # Speichere Labels für schnelle Updates
        self.device_widgets[ip] = {
            'frame': device_frame,
            'sent_label': sent_label,
            'recv_label': recv_label
        }
    
    def update_device_widget(self, ip, device_info):
        """Aktualisiert ein existierendes Geräte-Widget (schneller als neu erstellen)"""
        if ip not in self.device_widgets:
            self.create_device_widget(ip, device_info)
            return
        
        widget_data = self.device_widgets[ip]
        # Nur die sich ändernden Werte aktualisieren
        widget_data['sent_label'].configure(text=f"Gesendet: {device_info['packets_sent']} Pakete")
        widget_data['recv_label'].configure(text=f"Empfangen: {device_info['packets_received']} Pakete")
    
    def select_device(self, ip):
        """Wählt ein Gerät aus und zeigt dessen Traffic"""
        self.selected_device_ip = ip
        device_info = self.network_devices.get(ip, {})
        
        info_text = f"{device_info.get('hostname', 'Unbekannt')} ({ip})\n"
        info_text += f"MAC: {device_info.get('mac', 'Unbekannt')}\n"
        info_text += f"Gesendet: {device_info.get('packets_sent', 0)} | Empfangen: {device_info.get('packets_received', 0)}"
        
        self.selected_device_info.configure(text=info_text)
        
        # Zeige Pakete für dieses Gerät
        self.update_packet_list(ip)
    
    def update_packet_list(self, ip):
        """Aktualisiert die Paketliste für ein ausgewähltes Gerät (throttled)"""
        if ip not in self.device_packets:
            # Alte Widgets löschen falls Gerät nicht existiert
            for widget in self.packet_listbox_frame.winfo_children():
                widget.destroy()
            self.packet_widgets.clear()
            return
        
        # Versuche nur neue Pakete hinzuzufügen statt alles neu zu rendern
        try:
            current_packet_count = len(self.device_packets[ip])
            last_packet_count = getattr(self, 'last_packet_count', {}).get(ip, 0)
            
            # Wenn sich die Anzahl deutlich geändert hat, neu rendern (nur neue hinzufügen wäre zu komplex)
            if current_packet_count - last_packet_count > 10 or current_packet_count == 0:
                # Alte Widgets löschen
                for widget in self.packet_listbox_frame.winfo_children():
                    widget.destroy()
                self.packet_widgets.clear()
                
                packets = self.device_packets[ip]
                if not packets:
                    no_packets_label = ctk.CTkLabel(self.packet_listbox_frame, 
                                                  text="Noch keine Pakete für dieses Gerät erfasst",
                                                  font=ctk.CTkFont(size=14))
                    no_packets_label.pack(pady=20)
                    return
                
                # Zeige die letzten 200 Pakete (reduziert von 500 für bessere Performance)
                packets = packets[-200:]
                packets.reverse()
                
                for packet_info in packets:
                    self.add_packet_widget(packet_info)
                
                if not hasattr(self, 'last_packet_count'):
                    self.last_packet_count = {}
                self.last_packet_count[ip] = current_packet_count
        except:
            # Fallback: Komplett neu rendern
            for widget in self.packet_listbox_frame.winfo_children():
                widget.destroy()
            self.packet_widgets.clear()
            
            packets = self.device_packets.get(ip, [])
            if not packets:
                no_packets_label = ctk.CTkLabel(self.packet_listbox_frame, 
                                              text="Noch keine Pakete für dieses Gerät erfasst",
                                              font=ctk.CTkFont(size=14))
                no_packets_label.pack(pady=20)
                return
            
            packets = packets[-200:]
            packets.reverse()
            
            for packet_info in packets:
                self.add_packet_widget(packet_info)
    
    def add_packet_widget(self, packet_info):
        """Fügt ein einzelnes Paket-Widget hinzu"""
        packet_frame = ctk.CTkFrame(self.packet_listbox_frame)
        packet_frame.pack(fill=tk.X, pady=2, padx=5)
        
        # Zeitstempel
        time_label = ctk.CTkLabel(packet_frame, text=packet_info['time'], 
                                 font=ctk.CTkFont(size=10), width=150)
        time_label.pack(side=tk.LEFT, padx=5)
        
        # Richtung
        direction = packet_info.get('direction', '?')
        direction_color = "green" if direction == "→" else "blue" if direction == "←" else "gray"
        direction_label = ctk.CTkLabel(packet_frame, text=direction, 
                                      font=ctk.CTkFont(size=12, weight="bold"),
                                      text_color=direction_color, width=30)
        direction_label.pack(side=tk.LEFT, padx=5)
        
        # Protokoll
        protocol = packet_info.get('protocol', 'UNKNOWN')
        protocol_label = ctk.CTkLabel(packet_frame, text=protocol, 
                                     font=ctk.CTkFont(size=11), width=80)
        protocol_label.pack(side=tk.LEFT, padx=5)
        
        # Info mit Quell/Ziel IP
        info_text = packet_info.get('info', '')
        if packet_info.get('src_ip') and packet_info.get('dst_ip'):
            src = packet_info['src_ip']
            dst = packet_info['dst_ip']
            # Zeige nur lokale IPs vollständig, externe abgekürzt
            if not (src.startswith('192.168.') or src.startswith('10.') or 
                   (src.startswith('172.') and 16 <= int(src.split('.')[1]) <= 31)):
                src = src.split('.')[0] + '.x.x.x'
            if not (dst.startswith('192.168.') or dst.startswith('10.') or 
                   (dst.startswith('172.') and 16 <= int(dst.split('.')[1]) <= 31)):
                dst = dst.split('.')[0] + '.x.x.x'
            if info_text:
                info_text = f"{src} → {dst} | {info_text}"
            else:
                info_text = f"{src} → {dst}"
        
        # Warnung für unverschlüsselte Daten
        has_payload = packet_info.get('payload') is not None
        if has_payload:
            info_text += " 🔓"
            packet_frame.configure(fg_color=("#3a3a3a", "#2a2a2a"))  # Leicht hervorgehoben
        
        info_label = ctk.CTkLabel(packet_frame, text=info_text, 
                                 font=ctk.CTkFont(size=11))
        info_label.pack(side=tk.LEFT, padx=5, fill=tk.X, expand=True)
        
        # Details-Button für alle Pakete (auch ohne Payload, um Raw-Daten zu sehen)
        details_btn = ctk.CTkButton(packet_frame, text="Details", 
                                   width=80, height=25,
                                   font=ctk.CTkFont(size=10),
                                   command=lambda p=packet_info: self.show_packet_details(p))
        details_btn.pack(side=tk.RIGHT, padx=5)
        
        # Klick-Handler für Paket-Details (Doppelklick öffnet Details)
        def on_packet_click(event, p=packet_info):
            self.show_packet_details(p)
        
        packet_frame.bind("<Double-Button-1>", on_packet_click)
        for widget in [time_label, direction_label, protocol_label, info_label]:
            widget.bind("<Double-Button-1>", on_packet_click)
        
        self.packet_widgets.append(packet_frame)
    
    def parse_http_payload(self, payload_raw, packet):
        """Parst HTTP-Payload und extrahiert interessante Daten"""
        try:
            # Form-Data (application/x-www-form-urlencoded)
            if '=' in payload_raw and '&' in payload_raw:
                params = {}
                for pair in payload_raw.split('&'):
                    if '=' in pair:
                        key, value = pair.split('=', 1)
                        try:
                            key = urllib.parse.unquote(key)
                            value = urllib.parse.unquote(value)
                            params[key] = value
                        except:
                            params[key] = value
                
                if params:
                    preview = ", ".join([f"{k}={v[:30]}" for k, v in list(params.items())[:5]])
                    return {
                        'type': 'form_data',
                        'data': params,
                        'preview': preview
                    }
            
            # JSON
            if payload_raw.strip().startswith('{') or payload_raw.strip().startswith('['):
                try:
                    json_data = json.loads(payload_raw)
                    preview = str(json_data)[:200]
                    return {
                        'type': 'json',
                        'data': json_data,
                        'preview': preview
                    }
                except:
                    pass
            
            # Plaintext (z.B. Chat-Nachrichten, Logs)
            if payload_raw and len(payload_raw) < 500:
                try:
                    # Versuche als Text zu dekodieren
                    text = payload_raw.decode('utf-8', errors='ignore') if isinstance(payload_raw, bytes) else payload_raw
                    # Prüfe ob es wie Text aussieht (hauptsächlich druckbare Zeichen)
                    printable_ratio = sum(c.isprintable() or c.isspace() for c in text) / len(text) if text else 0
                    if printable_ratio > 0.7 and len(text.strip()) > 10:
                        return {
                            'type': 'plaintext',
                            'data': text,
                            'preview': text[:200]
                        }
                except:
                    pass
            
            # Raw-Daten als Fallback
            if payload_raw:
                preview = str(payload_raw)[:200] if isinstance(payload_raw, str) else payload_raw[:200].decode('utf-8', errors='ignore')
                return {
                    'type': 'raw',
                    'data': payload_raw,
                    'preview': preview
                }
        
        except Exception as e:
            print(f"Fehler beim Parsen des Payloads: {e}")
        
        return None
    
    def show_packet_details(self, packet_info):
        """Zeigt Details zu einem Paket in einem neuen Fenster"""
        # Schließe vorheriges Detail-Fenster falls vorhanden
        if self.packet_detail_window and self.packet_detail_window.winfo_exists():
            self.packet_detail_window.destroy()
        
        # Neues Detail-Fenster
        detail_window = ctk.CTkToplevel(self.root)
        detail_window.title("Paket-Details")
        detail_window.geometry("900x700")
        
        self.packet_detail_window = detail_window
        
        # Haupt-Frame mit Scrollbar
        main_frame = ctk.CTkFrame(detail_window)
        main_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        
        # Überschrift
        title_label = ctk.CTkLabel(main_frame, 
                                  text="Paket-Details (Unverschlüsselte Daten)", 
                                  font=ctk.CTkFont(size=16, weight="bold"))
        title_label.pack(pady=(10, 20))
        
        # Basis-Informationen
        info_frame = ctk.CTkFrame(main_frame)
        info_frame.pack(fill=tk.X, padx=10, pady=5)
        
        ctk.CTkLabel(info_frame, text=f"Zeit: {packet_info.get('time', 'N/A')}", 
                    font=ctk.CTkFont(size=12)).pack(anchor=tk.W, padx=10, pady=5)
        ctk.CTkLabel(info_frame, text=f"Protokoll: {packet_info.get('protocol', 'N/A')}", 
                    font=ctk.CTkFont(size=12)).pack(anchor=tk.W, padx=10, pady=5)
        ctk.CTkLabel(info_frame, text=f"Quelle: {packet_info.get('src_ip', 'N/A')} {packet_info.get('direction', '')} Ziel: {packet_info.get('dst_ip', 'N/A')}", 
                    font=ctk.CTkFont(size=12)).pack(anchor=tk.W, padx=10, pady=5)
        ctk.CTkLabel(info_frame, text=f"Info: {packet_info.get('info', 'N/A')}", 
                    font=ctk.CTkFont(size=12)).pack(anchor=tk.W, padx=10, pady=5)
        
        # Warnung für unverschlüsselte Daten
        payload = packet_info.get('payload')
        if payload:
            warning_label = ctk.CTkLabel(main_frame, 
                                        text="⚠️ UNVERSCHLÜSSELTE DATEN ERKANNT! Diese Informationen sind im Klartext übertragen worden.",
                                        font=ctk.CTkFont(size=12, weight="bold"),
                                        text_color="yellow",
                                        wraplength=800)
            warning_label.pack(pady=10)
        
        # Payload-Details
        payload_frame = ctk.CTkFrame(main_frame)
        payload_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        
        payload_label = ctk.CTkLabel(payload_frame, text="Payload-Daten:", 
                                    font=ctk.CTkFont(size=14, weight="bold"))
        payload_label.pack(anchor=tk.W, padx=10, pady=(10, 5))
        
        # Text-Box für Payload
        payload_textbox = ctk.CTkTextbox(payload_frame, width=850, height=400, 
                                        font=ctk.CTkFont(family="Consolas", size=11))
        payload_textbox.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        
        # Payload-Formatierung
        if payload:
            payload_type = payload.get('type', 'unknown')
            payload_data = payload.get('data', '')
            
            if payload_type == 'form_data':
                # Form-Data schön formatieren
                text = "Form-Data (application/x-www-form-urlencoded):\n"
                text += "=" * 80 + "\n\n"
                for key, value in payload_data.items():
                    # Maskiere sensible Daten (Passwörter, Tokens, etc.)
                    if any(word in key.lower() for word in ['password', 'pass', 'pwd', 'token', 'secret', 'key', 'auth']):
                        value = '*' * len(str(value))
                    text += f"{key} = {value}\n"
                payload_textbox.insert("1.0", text)
            elif payload_type == 'json':
                # JSON schön formatieren
                text = "JSON-Daten:\n"
                text += "=" * 80 + "\n\n"
                # Maskiere sensible Felder in JSON
                if isinstance(payload_data, dict):
                    masked_data = payload_data.copy()
                    for key in masked_data:
                        if any(word in key.lower() for word in ['password', 'pass', 'pwd', 'token', 'secret', 'key', 'auth']):
                            masked_data[key] = '*' * len(str(masked_data[key]))
                    text += json.dumps(masked_data, indent=2, ensure_ascii=False)
                else:
                    text += json.dumps(payload_data, indent=2, ensure_ascii=False)
                payload_textbox.insert("1.0", text)
            elif payload_type == 'plaintext':
                # Plaintext
                text = "Plaintext-Daten:\n"
                text += "=" * 80 + "\n\n"
                text += str(payload_data)
                payload_textbox.insert("1.0", text)
            else:
                # Raw
                text = "Roh-Daten:\n"
                text += "=" * 80 + "\n\n"
                text += str(payload_data)
                payload_textbox.insert("1.0", text)
        else:
            # Zeige auch Basis-Infos, wenn keine Payload vorhanden
            text = "Keine lesbaren Payload-Daten verfügbar.\n"
            text += "=" * 80 + "\n\n"
            text += f"Protokoll: {packet_info.get('protocol', 'N/A')}\n"
            text += f"Info: {packet_info.get('info', 'N/A')}\n\n"
            text += "Mögliche Gründe:\n"
            text += "- Daten sind verschlüsselt (HTTPS/TLS)\n"
            text += "- Paket enthält nur Header-Informationen (DNS, SSDP, etc.)\n"
            text += "- Binäres Protokoll ohne lesbare Text-Daten\n"
            text += "- Leeres Paket (ACK, etc.)\n\n"
            text += "Tipp: Um unverschlüsselte Daten zu sehen, überwache:\n"
            text += "- HTTP-Traffic (TCP Port 80)\n"
            text += "- Unverschlüsselte Messenger-Protokolle\n"
            text += "- Unverschlüsselte API-Requests\n"
            payload_textbox.insert("1.0", text)
        
        payload_textbox.configure(state="disabled")
        
        # Schließen-Button
        close_btn = ctk.CTkButton(main_frame, text="Schließen", 
                                 command=detail_window.destroy,
                                 width=150, height=40)
        close_btn.pack(pady=10)
    
    def packet_handler(self, packet):
        """Verarbeitet erfasste Pakete"""
        if not self.is_monitoring:
            return
        
        self.packet_count += 1
        new_device_found = False
        
        try:
            # Extrahiere IP-Layer
            if IP in packet:
                src_ip = packet[IP].src
                dst_ip = packet[IP].dst
                
                # Extrahiere MAC-Adressen aus Ethernet-Layer falls vorhanden
                src_mac = None
                dst_mac = None
                if Ether in packet:
                    src_mac = packet[Ether].src
                    dst_mac = packet[Ether].dst
                
                timestamp = datetime.now().strftime("%H:%M:%S")
                
                # Protokoll bestimmen und Payload extrahieren
                protocol = "IP"
                info = ""
                payload_data = None
                payload_text = ""
                
                if TCP in packet:
                    protocol = "TCP"
                    tcp_layer = packet[TCP]
                    sport = tcp_layer.sport
                    dport = tcp_layer.dport
                    info = f"Port {sport} → {dport}"
                    
                    # HTTP-Analyse
                    if Raw in packet:
                        raw_data = packet[Raw].load
                        
                        # Versuche HTTP zu erkennen
                        try:
                            http_str = raw_data.decode('utf-8', errors='ignore')
                            
                            # HTTP-Request erkennen
                            if http_str.startswith(('GET ', 'POST ', 'PUT ', 'DELETE ', 'HEAD ', 'OPTIONS ')):
                                lines = http_str.split('\r\n')
                                if lines:
                                    method_line = lines[0]
                                    method = method_line.split()[0] if len(method_line.split()) > 0 else "UNKNOWN"
                                    path = method_line.split()[1] if len(method_line.split()) > 1 else "/"
                                    
                                    protocol = "HTTP"
                                    info = f"{method} {path}"
                                    
                                    # POST/PUT mit Payload
                                    if method in ['POST', 'PUT']:
                                        payload_start = http_str.find('\r\n\r\n')
                                        if payload_start != -1:
                                            payload_raw = http_str[payload_start + 4:]
                                            payload_data = self.parse_http_payload(payload_raw, packet)
                                            if payload_data:
                                                payload_text = payload_data.get('preview', '')
                                                info += f" | {payload_text[:50]}"
                                    
                                    # GET-Parameter extrahieren
                                    elif method == 'GET' and '?' in path:
                                        params = path.split('?', 1)[1]
                                        if len(params) <= 100:  # Nur kurze Parameter zeigen
                                            info += f" | {params[:50]}"
                            
                            # HTTP-Response erkennen
                            elif http_str.startswith('HTTP/'):
                                lines = http_str.split('\r\n')
                                if lines:
                                    status_line = lines[0]
                                    protocol = "HTTP"
                                    info = f"Response {status_line[:50]}"
                            
                            # JSON in Payload erkennen
                            elif raw_data.startswith(b'{') or raw_data.startswith(b'['):
                                try:
                                    json_data = json.loads(raw_data.decode('utf-8'))
                                    protocol = "JSON"
                                    info = f"JSON ({len(str(json_data))} bytes)"
                                    payload_data = {
                                        'type': 'json',
                                        'data': json_data,
                                        'preview': str(json_data)[:200]
                                    }
                                    payload_text = str(json_data)[:100]
                                except:
                                    pass
                        
                        except:
                            pass
                
                elif UDP in packet:
                    protocol = "UDP"
                    udp_layer = packet[UDP]
                    sport = udp_layer.sport
                    dport = udp_layer.dport
                    info = f"Port {sport} → {dport}"
                    
                    # Analysiere auch UDP-Payload (DNS, DHCP, etc.)
                    if Raw in packet:
                        raw_data = packet[Raw].load
                        try:
                            raw_str = raw_data.decode('utf-8', errors='ignore')
                            
                            # HTTP über UDP (selten, aber möglich)
                            if raw_str.startswith(('GET ', 'POST ', 'PUT ', 'HTTP/')):
                                protocol = "HTTP"
                                if raw_str.startswith(('GET ', 'POST ', 'PUT ')):
                                    method_line = raw_str.split('\r\n')[0]
                                    method = method_line.split()[0] if len(method_line.split()) > 0 else "UNKNOWN"
                                    path = method_line.split()[1] if len(method_line.split()) > 1 else "/"
                                    info = f"{method} {path}"
                                    
                                    # POST-Payload extrahieren
                                    if method in ['POST', 'PUT']:
                                        payload_start = raw_str.find('\r\n\r\n')
                                        if payload_start != -1:
                                            payload_raw = raw_str[payload_start + 4:]
                                            payload_data = self.parse_http_payload(payload_raw, packet)
                                            if payload_data:
                                                payload_text = payload_data.get('preview', '')
                                                info += f" | {payload_text[:50]}"
                                else:
                                    protocol = "HTTP"
                                    info = f"Response {raw_str[:50]}"
                            
                            # JSON in UDP
                            elif raw_data.startswith(b'{') or raw_data.startswith(b'['):
                                try:
                                    json_data = json.loads(raw_data.decode('utf-8'))
                                    protocol = "JSON"
                                    info = f"JSON ({len(str(json_data))} bytes)"
                                    payload_data = {
                                        'type': 'json',
                                        'data': json_data,
                                        'preview': str(json_data)[:200]
                                    }
                                    payload_text = str(json_data)[:100]
                                except:
                                    pass
                            
                            # Plaintext in UDP (z.B. Chat-Nachrichten)
                            elif len(raw_data) < 500:
                                printable_ratio = sum(c.isprintable() or c.isspace() for c in raw_str) / len(raw_str) if raw_str else 0
                                if printable_ratio > 0.7 and len(raw_str.strip()) > 10:
                                    payload_data = {
                                        'type': 'plaintext',
                                        'data': raw_str,
                                        'preview': raw_str[:200]
                                    }
                                    payload_text = raw_str[:100]
                                    protocol = "Plaintext"
                                    info = f"Plaintext ({len(raw_str)} chars) | {raw_str[:50]}"
                        except:
                            pass
                elif ICMP in packet:
                    protocol = "ICMP"
                    info = f"Type {packet[ICMP].type}"
                
                # Prüfe ob neue Geräte in den Paketen gefunden wurden
                for ip, mac, is_src in [(src_ip, src_mac, True), (dst_ip, dst_mac, False)]:
                    # Ignoriere Broadcast und externe IPs
                    if ip.endswith('.255') or ip.endswith('.0') or ip.startswith('169.254'):
                        continue
                    
                    # Prüfe ob IP im lokalen Netzwerk liegt
                    try:
                        ip_obj = ipaddress.IPv4Address(ip)
                        # Vereinfachte Prüfung: lokale Netzwerk-Bereiche
                        if not (ip.startswith('192.168.') or ip.startswith('10.') or 
                               (ip.startswith('172.') and 16 <= int(ip.split('.')[1]) <= 31)):
                            continue
                    except:
                        continue
                    
                    # Wenn Gerät noch nicht bekannt ist, füge es hinzu
                    if ip not in self.network_devices:
                        # Versuche MAC-Adresse zu ermitteln
                        device_mac = mac if mac else None
                        if not device_mac:
                            try:
                                device_mac = getmacbyip(ip)
                            except:
                                device_mac = "Unbekannt"
                        
                        # Versuche Hostname zu ermitteln
                        hostname = "Unbekannt"
                        try:
                            hostname = socket.gethostbyaddr(ip)[0]
                        except:
                            pass
                        
                        # Füge neues Gerät hinzu
                        self.network_devices[ip] = {
                            'mac': device_mac,
                            'hostname': hostname,
                            'packets_sent': 1 if is_src else 0,
                            'packets_received': 0 if is_src else 1,
                            'last_seen': datetime.now()
                        }
                        
                        new_device_found = True
                        print(f"Neues Gerät erkannt aus Traffic: {ip} ({device_mac}) - {hostname}")
                    
                    # Update Statistiken für bekannte Geräte
                    if ip in self.network_devices:
                        # Bestimme Richtung für dieses Gerät
                        if is_src:
                            direction = "→"
                            self.network_devices[ip]['packets_sent'] += 1
                        else:
                            direction = "←"
                            self.network_devices[ip]['packets_received'] += 1
                        
                        self.network_devices[ip]['last_seen'] = datetime.now()
                        
                        # Update MAC falls neu und noch unbekannt
                        if self.network_devices[ip]['mac'] == "Unbekannt" and mac:
                            self.network_devices[ip]['mac'] = mac
                        
                        # Paket-Info speichern
                        packet_info = {
                            'time': timestamp,
                            'direction': direction,
                            'protocol': protocol,
                            'info': info,
                            'src_ip': src_ip,
                            'dst_ip': dst_ip,
                            'payload': payload_data,
                            'payload_text': payload_text
                        }
                        
                        self.device_packets[ip].append(packet_info)
                        
                        # Limitiere auf 1000 Pakete pro Gerät
                        if len(self.device_packets[ip]) > 1000:
                            self.device_packets[ip] = self.device_packets[ip][-1000:]
                
                # UI aktualisieren nur bei neuem Gerät oder alle 50 Pakete (throttled)
                current_time = time.time()
                should_update = False
                
                if new_device_found:
                    should_update = True
                elif self.packet_count % 50 == 0:
                    # Throttle: Nur alle 1 Sekunde maximal
                    if current_time - self.last_ui_update >= self.ui_update_interval:
                        should_update = True
                
                if should_update:
                    self.last_ui_update = current_time
                    # Batch-Update: Alle UI-Updates zusammen
                    self.root.after_idle(self.batch_update_ui)
                    self.pending_ui_updates = True
                        
        except Exception as e:
            pass  # Fehler bei Packet-Parsing ignorieren
    
    def toggle_monitoring(self):
        """Startet/Stoppt das Packet-Monitoring"""
        if not SCAPY_AVAILABLE:
            return
        
        if self.is_monitoring:
            # Stoppe Monitoring
            self.is_monitoring = False
            self.monitor_button.configure(text="Monitoring starten", 
                                         fg_color="green", hover_color="darkgreen")
            self.monitor_status_label.configure(text=f"Monitoring gestoppt ({self.packet_count} Pakete erfasst)")
        else:
            # Starte Monitoring
            if not self.network_devices:
                self.monitor_status_label.configure(text="Bitte zuerst Geräte scannen!")
                return
            
            self.is_monitoring = True
            self.packet_count = 0
            self.monitor_button.configure(text="Monitoring stoppen", 
                                         fg_color="red", hover_color="darkred")
            self.monitor_status_label.configure(text="Monitoring läuft...")
            
            # Starte Sniffer in separatem Thread
            def start_sniffing():
                try:
                    # Nur IP-Pakete erfassen
                    sniff(prn=self.packet_handler, stop_filter=lambda x: not self.is_monitoring, 
                         store=False, filter="ip")
                except Exception as e:
                    self.root.after(0, lambda: self.monitor_status_label.configure(
                        text=f"Fehler: {str(e)} (Admin-Rechte benötigt?)"))
                    self.root.after(0, lambda: self.toggle_monitoring())
            
            self.monitor_thread = threading.Thread(target=start_sniffing, daemon=True)
            self.monitor_thread.start()

def main():
    root = ctk.CTk()
    app = WiFiCheckerApp(root)
    root.mainloop()

if __name__ == "__main__":
    main()

