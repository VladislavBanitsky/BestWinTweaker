# NetworkScanner.py
"""
Модуль сетевого сканирования.
Логика взята из remove_virus.py, но адаптирована для отображения
IP-адресов и имён хостов в UI.
"""

import os
import sys
import socket
import ipaddress
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

try:
    import netifaces
except ImportError:
    netifaces = None


class NetworkScanner:
    """Сканер локальной сети: обнаружение хостов и определение их имён."""

    def __init__(self):
        self.results = []          # список словарей {'ip', 'hostname', 'online'}
        self.lock = threading.Lock()
        self._stop_event = threading.Event()

    # ------------------------------------------------------------------ #
    #  Остановка сканирования                                             #
    # ------------------------------------------------------------------ #
    def stop(self):
        """Запросить остановку сканирования."""
        self._stop_event.set()

    def is_stopped(self):
        return self._stop_event.is_set()

    # ------------------------------------------------------------------ #
    #  Определение локальной сети                                         #
    # ------------------------------------------------------------------ #
    def get_network_interfaces(self):
        """Получает информацию о сетевых интерфейсах через netifaces."""
        interfaces = []
        if netifaces is None:
            return interfaces
        try:
            for iface in netifaces.interfaces():
                addrs = netifaces.ifaddresses(iface)
                if netifaces.AF_INET in addrs:
                    for addr in addrs[netifaces.AF_INET]:
                        if 'addr' in addr and 'netmask' in addr:
                            if addr['addr'] != '127.0.0.1':
                                interfaces.append({
                                    'interface': iface,
                                    'ip': addr['addr'],
                                    'netmask': addr['netmask']
                                })
        except Exception as e:
            print(f"Ошибка получения интерфейсов через netifaces: {e}")
        return interfaces

    def get_network_info_from_ipconfig(self):
        """Получает информацию о сети через ipconfig (Windows)."""
        interfaces = []
        try:
            result = subprocess.run(
                ['ipconfig'], capture_output=True, text=True, encoding='cp866'
            )
            lines = result.stdout.split('\n')

            current_adapter = None
            ip = None
            netmask = None

            for line in lines:
                line = line.strip()

                if line and not line.startswith(' ') and ':' in line and not line.startswith('   '):
                    if current_adapter and ip and netmask and ip != '127.0.0.1':
                        interfaces.append({
                            'interface': current_adapter,
                            'ip': ip,
                            'netmask': netmask
                        })
                    current_adapter = line.split(':')[0].strip()
                    ip = None
                    netmask = None

                if 'IPv4-адрес' in line or 'IP-адрес' in line:
                    parts = line.split(':')
                    if len(parts) > 1:
                        ip = parts[1].strip()

                if 'Маска подсети' in line:
                    parts = line.split(':')
                    if len(parts) > 1:
                        netmask = parts[1].strip()

            if current_adapter and ip and netmask and ip != '127.0.0.1':
                interfaces.append({
                    'interface': current_adapter,
                    'ip': ip,
                    'netmask': netmask
                })
        except Exception as e:
            print(f"Ошибка получения информации через ipconfig: {e}")
        return interfaces

    def get_local_network(self):
        """Определяет локальную подсеть с реальной маской."""
        try:
            interfaces = self.get_network_interfaces()
            if not interfaces:
                interfaces = self.get_network_info_from_ipconfig()

            if not interfaces:
                return "192.168.1.0/24"

            for iface in interfaces:
                ip = iface['ip']
                netmask = iface['netmask']
                try:
                    network = ipaddress.IPv4Network(f"{ip}/{netmask}", strict=False)
                    cidr = network.prefixlen
                    return f"{network.network_address}/{cidr}"
                except Exception:
                    continue
            return "192.168.1.0/24"
        except Exception:
            return "192.168.1.0/24"

    # ------------------------------------------------------------------ #
    #  Проверка хоста                                                     #
    # ------------------------------------------------------------------ #
    def ping_host(self, ip):
        """Проверяет доступность хоста через ping."""
        try:
            if sys.platform == 'win32':
                cmd = ['ping', '-n', '1', '-w', '1000', ip]
            else:
                cmd = ['ping', '-c', '1', '-W', '1', ip]

            startupinfo = None
            if sys.platform == 'win32':
                startupinfo = subprocess.STARTUPINFO()
                startupinfo.dwFlags = subprocess.STARTF_USESHOWWINDOW
                startupinfo.wShowWindow = subprocess.SW_HIDE

            result = subprocess.run(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                startupinfo=startupinfo,
                creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == 'win32' else 0,
            )
            return result.returncode == 0
        except Exception:
            return False

    def get_hostname(self, ip):
        """Получает имя хоста по IP-адресу."""
        try:
            hostname = socket.gethostbyaddr(ip)[0]
            return hostname
        except Exception:
            return ""

    # ------------------------------------------------------------------ #
    #  Сканирование                                                       #
    # ------------------------------------------------------------------ #
    def scan_ip(self, ip):
        """Сканирует один IP. Возвращает словарь или None."""
        if self.is_stopped():
            return None

        if not self.ping_host(ip):
            return None

        hostname = self.get_hostname(ip)
        result = {
            'ip': ip,
            'hostname': hostname,
            'online': True
        }
        with self.lock:
            self.results.append(result)
        return result

    def scan_ips(self, ips, max_workers=50, callback=None):
        """
        Сканирует список IP-адресов.

        Args:
            ips: список IP (строк)
            max_workers: число потоков
            callback: функция(ip_checked, total, result) — вызывается по мере
                      завершения проверки каждого IP.
        """
        self.results = []
        self._stop_event.clear()
        total = len(ips)
        completed = 0

        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = {executor.submit(self.scan_ip, ip): ip for ip in ips}
            for future in as_completed(futures):
                if self.is_stopped():
                    # Отменяем оставшиеся задачи
                    for f in futures:
                        f.cancel()
                    break
                completed += 1
                try:
                    result = future.result()
                except Exception:
                    result = None
                if callback:
                    callback(completed, total, result)

        return self.results

    # ------------------------------------------------------------------ #
    #  Удобные обёртки для разных режимов                                 #
    # ------------------------------------------------------------------ #
    def scan_network(self, network_cidr=None, max_workers=50, callback=None):
        """Сканирует подсеть (CIDR)."""
        if network_cidr is None:
            network_cidr = self.get_local_network()
        network = ipaddress.ip_network(network_cidr, strict=False)
        ips = [str(ip) for ip in network.hosts()]
        return self.scan_ips(ips, max_workers, callback)

    def scan_range(self, start_ip, end_ip, max_workers=50, callback=None):
        """Сканирует диапазон IP."""
        start = ipaddress.IPv4Address(start_ip)
        end = ipaddress.IPv4Address(end_ip)
        ips = [str(ipaddress.IPv4Address(i)) for i in range(int(start), int(end) + 1)]
        return self.scan_ips(ips, max_workers, callback)