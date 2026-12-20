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
            # Find the interface used by the default gateway. Without this,
            # a virtual adapter (often 192.168.1.x) can be selected instead of the real one.
            default_iface = None
            try:
                gateways = netifaces.gateways()
                default_gws = gateways.get('default', {})
                if netifaces.AF_INET in default_gws:
                    default_iface = default_gws[netifaces.AF_INET][1]
            except Exception as e:
                print(f"Could not get default gateway via netifaces: {e}")

            for iface in netifaces.interfaces():
                addrs = netifaces.ifaddresses(iface)
                if netifaces.AF_INET in addrs:
                    for addr in addrs[netifaces.AF_INET]:
                        if 'addr' in addr and 'netmask' in addr:
                            if addr['addr'] != '127.0.0.1':
                                interfaces.append({
                                    'interface': iface,
                                    'ip': addr['addr'],
                                    'netmask': addr['netmask'],
                                    # Mark the active adapter so subnet scan uses the right network.
                                    'has_gateway': (iface == default_iface)
                                })
        except Exception as e:
            print(f"Could not get network interfaces via netifaces: {e}")
        return interfaces

    def get_network_info_from_ipconfig(self):
        """Получает информацию о сети через ipconfig (Windows)."""
        interfaces = []
        try:
            result = subprocess.run(
                ['ipconfig'], capture_output=True, text=True, encoding='cp866', errors='replace'
            )
            # Do NOT strip() before checking indentation: settings lines would be
            # mistaken for adapter headers and the IPv4 address would be lost.
            lines = result.stdout.splitlines()

            current_adapter = None
            current = {}

            def flush():
                if (current_adapter and current.get('ip') and current.get('netmask')
                        and current['ip'] != '127.0.0.1'):
                    interfaces.append({
                        'interface': current_adapter,
                        'ip': current['ip'],
                        'netmask': current['netmask'],
                        'has_gateway': bool(current.get('has_gateway')),
                    })

            for raw_line in lines:
                stripped = raw_line.strip()
                if not stripped:
                    continue

                # Adapter header: no leading whitespace and ends with a colon.
                if raw_line == raw_line.lstrip() and stripped.endswith(':'):
                    flush()
                    current_adapter = stripped[:-1].strip()
                    current = {'ip': None, 'netmask': None, 'has_gateway': False}
                    continue

                if current_adapter is None or ':' not in stripped:
                    continue

                label, value = stripped.split(':', 1)
                label_lower = label.strip().lower()
                value = value.strip()

                # Subnet mask (localized or English label, or a 255.x.x.x value).
                if ('mask' in label_lower or 'subnet' in label_lower
                        or value.startswith('255.') or value.startswith('/')):
                    current['netmask'] = value.lstrip('/').strip()
                    continue

                # A default gateway marks the active adapter (e.g. 192.168.0.x, not a virtual 192.168.1.x).
                if ('gateway' in label_lower or 'shlyuz' in label_lower
                        or '\u0448\u043b\u044e\u0437' in label_lower):
                    if value and value != '0.0.0.0':
                        current['has_gateway'] = True
                    continue

                # Recognize IPv4 by value instead of by localized label.
                # Do not overwrite an IP already found on this adapter (gateway line comes later).
                if current['ip'] is None:
                    try:
                        candidate = value.split('/')[0].strip()
                        ipaddress.IPv4Address(candidate)
                        if candidate != '127.0.0.1':
                            current['ip'] = candidate
                    except Exception:
                        pass

            flush()
            # Check the adapter with the default gateway first.
            interfaces.sort(key=lambda x: bool(x.get('has_gateway')), reverse=True)
        except Exception as e:
            print(f"Could not get interface info from ipconfig: {e}")
        return interfaces

    def _get_local_ip_by_udp(self):
        """Determine the local IP via a route lookup (no packets are actually sent)."""
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                sock.connect(('8.8.8.8', 80))
                return sock.getsockname()[0]
            finally:
                sock.close()
        except Exception:
            return None

    def get_local_network(self):
        """Определяет локальную подсеть с реальной маской."""
        try:
            interfaces = self.get_network_interfaces()
            if not interfaces:
                interfaces = self.get_network_info_from_ipconfig()

            # Prefer the adapter that has the default gateway.
            interfaces.sort(key=lambda x: bool(x.get('has_gateway')), reverse=True)

            # Skip loopback and APIPA addresses - they are not useful for device discovery.
            for iface in interfaces:
                ip = iface['ip']
                netmask = iface['netmask']
                if ip.startswith('127.') or ip.startswith('169.254.'):
                    continue
                try:
                    network = ipaddress.IPv4Network(f"{ip}/{netmask}", strict=False)
                    return f"{network.network_address}/{network.prefixlen}"
                except Exception:
                    continue

            # If the mask could not be read, fall back to the active IP with /24
            # instead of the hardcoded 192.168.1.0/24.
            fallback_ip = self._get_local_ip_by_udp()
            if fallback_ip:
                network = ipaddress.IPv4Network(f"{fallback_ip}/24", strict=False)
                return f"{network.network_address}/{network.prefixlen}"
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
