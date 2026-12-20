# ui_netscan_tab.py
# Вкладка «Сканер сети» в главном окне BestWinTweaker.
# Предоставляет режимы сканирования подсетей/диапазонов/хостов, разбор портов, многопоточную проверку хостов
# и отображение отсортированных результатов в таблице.

import concurrent.futures
import ipaddress
import queue
import socket
import threading

import customtkinter as ctk
from tkinter import messagebox


class NetScanTabMixin:
    """Методы вкладки «Сканер сети»: сканирование подсети/диапазона/хоста и результаты."""

    def setup_netscan_tab(self):
        """Настройка вкладки сетевого сканера"""
        # Заголовок
        title_label = ctk.CTkLabel(
            self.netscan_tab,
            text="Сетевой сканер",
            font=ctk.CTkFont(size=24, weight="bold")
        )
        title_label.pack(pady=(5, 5))

        # Панель управления
        control_frame = ctk.CTkFrame(self.netscan_tab)
        control_frame.pack(fill="x", padx=10, pady=5)

        # --- Режим сканирования ---
        mode_frame = ctk.CTkFrame(control_frame, fg_color="transparent")
        mode_frame.pack(fill="x", padx=10, pady=5)

        ctk.CTkLabel(mode_frame, text="Режим:", font=ctk.CTkFont(size=13, weight="bold")).pack(side="left", padx=(0, 10))

        self.netscan_mode = ctk.StringVar(value="subnet")

        rb_subnet = ctk.CTkRadioButton(
            mode_frame, text="Подсеть (авто)", variable=self.netscan_mode,
            value="subnet", command=self._netscan_mode_changed
        )
        rb_subnet.pack(side="left", padx=5)

        rb_range = ctk.CTkRadioButton(
            mode_frame, text="Диапазон IP", variable=self.netscan_mode,
            value="range", command=self._netscan_mode_changed
        )
        rb_range.pack(side="left", padx=5)

        rb_host = ctk.CTkRadioButton(
            mode_frame, text="Один хост (порты)", variable=self.netscan_mode,
            value="host", command=self._netscan_mode_changed
        )
        rb_host.pack(side="left", padx=5)

        # --- Поля ввода ---
        input_frame = ctk.CTkFrame(control_frame, fg_color="transparent")
        input_frame.pack(fill="x", padx=10, pady=5)

        # Поле "от"
        self.netscan_from_label = ctk.CTkLabel(input_frame, text="От:", font=ctk.CTkFont(size=13))
        self.netscan_from_label.pack(side="left", padx=(0, 5))
        self.netscan_from_entry = ctk.CTkEntry(input_frame, width=150, placeholder_text="192.168.1.1")
        self.netscan_from_entry.pack(side="left", padx=(0, 15))

        # Поле "до"
        self.netscan_to_label = ctk.CTkLabel(input_frame, text="До:", font=ctk.CTkFont(size=13))
        self.netscan_to_label.pack(side="left", padx=(0, 5))
        self.netscan_to_entry = ctk.CTkEntry(input_frame, width=150, placeholder_text="192.168.1.254")
        self.netscan_to_entry.pack(side="left", padx=(0, 15))

        # Поле "Хост"
        self.netscan_host_label = ctk.CTkLabel(input_frame, text="Хост:", font=ctk.CTkFont(size=13))
        self.netscan_host_label.pack(side="left", padx=(0, 5))
        self.netscan_host_entry = ctk.CTkEntry(input_frame, width=180, placeholder_text="192.168.1.1 или example.com")
        self.netscan_host_entry.pack(side="left", padx=(0, 15))

        # Поле "Порты"
        self.netscan_ports_label = ctk.CTkLabel(input_frame, text="Порты:", font=ctk.CTkFont(size=13))
        self.netscan_ports_label.pack(side="left", padx=(0, 5))
        self.netscan_ports_entry = ctk.CTkEntry(input_frame, width=150, placeholder_text="80,443,22-25")
        self.netscan_ports_entry.pack(side="left", padx=(0, 15))
        self.netscan_ports_entry.insert(0, "21-25,53,80,110,135,139,143,443,445,3306,3389,8080")

        # --- Кнопки ---
        btn_frame = ctk.CTkFrame(control_frame, fg_color="transparent")
        btn_frame.pack(fill="x", padx=10, pady=5)

        self.netscan_start_btn = ctk.CTkButton(
            btn_frame, text="▶ Начать сканирование",
            command=self.start_netscan,
            width=180, height=36,
            font=ctk.CTkFont(size=14, weight="bold")
        )
        self.netscan_start_btn.pack(side="left", padx=5)

        self.netscan_stop_btn = ctk.CTkButton(
            btn_frame, text="■ Остановить",
            command=self.stop_netscan,
            width=130, height=36,
            fg_color="red", hover_color="darkred",
            state="disabled"
        )
        self.netscan_stop_btn.pack(side="left", padx=5)

        self.netscan_clear_btn = ctk.CTkButton(
            btn_frame, text="Очистить",
            command=self.clear_netscan_results,
            width=100, height=36,
            fg_color="gray", hover_color="darkgray"
        )
        self.netscan_clear_btn.pack(side="left", padx=5)
        
        # Прогресс
        self.netscan_progress = ctk.CTkProgressBar(control_frame, height=12)
        self.netscan_progress.pack(fill="x", padx=10, pady=(5, 0))
        self.netscan_progress.set(0)

        self.netscan_status_label = ctk.CTkLabel(
            control_frame, text="Готов к сканированию",
            font=ctk.CTkFont(size=12), text_color="gray"
        )
        self.netscan_status_label.pack(anchor="w", padx=10, pady=(2, 5))

        # --- Результаты ---
        self.netscan_results_container = ctk.CTkScrollableFrame(self.netscan_tab, height=350)
        self.netscan_results_container.pack(fill="both", expand=True, padx=10, pady=10)

        # Заголовок таблицы результатов
        header_frame = ctk.CTkFrame(self.netscan_results_container, height=30)
        header_frame.pack(fill="x", padx=2, pady=(0, 2))
        header_frame.pack_propagate(False)

        for text, width in [("IP", 130), ("Имя хоста", 200), ("Открытые порты", 400), ("Статус", 100)]:
            ctk.CTkLabel(
                header_frame, text=text, width=width, anchor="w",
                font=ctk.CTkFont(size=11, weight="bold")
            ).pack(side="left", padx=2)

        # Контейнер для строк результатов
        self.netscan_rows_container = ctk.CTkFrame(self.netscan_results_container, fg_color="transparent")
        self.netscan_rows_container.pack(fill="x", padx=2)

        # Хранилище строк
        self._netscan_rows = {}   # ip -> row widgets
        self._netscan_results = []  # список dict с результатами

        # Начальное состояние полей
        self._netscan_mode_changed()
    
    def _netscan_mode_changed(self):
        """Показывает/скрывает поля в зависимости от режима"""
        mode = self.netscan_mode.get()

        # Сброс видимости
        for w in (self.netscan_from_label, self.netscan_from_entry,
                  self.netscan_to_label, self.netscan_to_entry,
                  self.netscan_host_label, self.netscan_host_entry,
                  self.netscan_ports_label, self.netscan_ports_entry):
            w.pack_forget()

        if mode == "subnet":
            # Только порты
            self.netscan_ports_label.pack(side="left", padx=(0, 5))
            self.netscan_ports_entry.pack(side="left", padx=(0, 15))
        elif mode == "range":
            self.netscan_from_label.pack(side="left", padx=(0, 5))
            self.netscan_from_entry.pack(side="left", padx=(0, 15))
            self.netscan_to_label.pack(side="left", padx=(0, 5))
            self.netscan_to_entry.pack(side="left", padx=(0, 15))
            self.netscan_ports_label.pack(side="left", padx=(0, 5))
            self.netscan_ports_entry.pack(side="left", padx=(0, 15))
        else:  # host
            self.netscan_host_label.pack(side="left", padx=(0, 5))
            self.netscan_host_entry.pack(side="left", padx=(0, 15))
            self.netscan_ports_label.pack(side="left", padx=(0, 5))
            self.netscan_ports_entry.pack(side="left", padx=(0, 15))


    def _parse_ports(self, ports_text):
        """Парсит строку портов вида '80,443,22-25' в список int"""
        ports = set()
        for part in ports_text.replace(" ", "").split(","):
            if not part:
                continue
            if "-" in part:
                try:
                    start, end = part.split("-", 1)
                    start, end = int(start), int(end)
                    if 1 <= start <= end <= 65535:
                        ports.update(range(start, end + 1))
                except ValueError:
                    pass
            else:
                try:
                    p = int(part)
                    if 1 <= p <= 65535:
                        ports.add(p)
                except ValueError:
                    pass
        return sorted(ports)

    def _get_local_subnet(self):
        """Определяет локальную подсеть с РЕАЛЬНОЙ маской через NetworkScanner."""
        try:
            cidr = self.network_scanner.get_local_network()
            network = ipaddress.ip_network(cidr, strict=False)
            return network
        except Exception as e:
            print(f"Ошибка определения подсети: {e}")
            return None
    
    def start_netscan(self):
        """Запуск сканирования сети"""
        if self._netscan_running:
            return

        mode = self.netscan_mode.get()
        ports = self._parse_ports(self.netscan_ports_entry.get())

        if not ports:
            messagebox.showwarning("Порты", "Введите корректный список портов (например: 80,443,22-25)")
            return

        # Определяем список хостов
        hosts = []
        if mode == "subnet":
            network = self._get_local_subnet()
            if not network:
                messagebox.showerror("Ошибка", "Не удалось определить локальную подсеть")
                return
            hosts = [str(ip) for ip in network.hosts()]
            scope_text = f"подсеть {network}"
        elif mode == "range":
            try:
                start = ipaddress.ip_address(self.netscan_from_entry.get().strip())
                end = ipaddress.ip_address(self.netscan_to_entry.get().strip())
                if int(start) > int(end):
                    start, end = end, start
                hosts = [str(ipaddress.ip_address(i)) for i in range(int(start), int(end) + 1)]
                scope_text = f"диапазон {start} — {end}"
            except Exception as e:
                messagebox.showerror("Ошибка", f"Некорректный диапазон IP:\n{e}")
                return
        else:  # host
            host_input = self.netscan_host_entry.get().strip()
            if not host_input:
                messagebox.showwarning("Хост", "Введите IP-адрес или домен")
                return
            try:
                ip = socket.gethostbyname(host_input)
                hosts = [ip]
                scope_text = f"хост {host_input} ({ip})"
            except socket.gaierror as e:
                messagebox.showerror("Ошибка", f"Не удалось разрешить хост:\n{e}")
                return

        # Ограничение на количество хостов (защита от случайного /16)
        if len(hosts) > 1024:
            if not messagebox.askyesno(
                "Много хостов",
                f"Будет просканировано {len(hosts)} хостов. Это может занять время.\n\nПродолжить?"
            ):
                return

        # Сброс состояния
        self._netscan_running = True
        self._netscan_cancel = False
        self.netscan_start_btn.configure(state="disabled")
        self.netscan_stop_btn.configure(state="normal")
        self.netscan_progress.set(0)
        self.netscan_status_label.configure(text=f"Сканирование: {scope_text}...", text_color="orange")
        self.clear_netscan_results()

        total = len(hosts)
        scanned = 0

        def scan_worker():
            nonlocal scanned
            # Используем ThreadPoolExecutor для параллельного сканирования
            with concurrent.futures.ThreadPoolExecutor(max_workers=64) as executor:
                future_to_host = {
                    executor.submit(self._scan_host, ip, ports): ip
                    for ip in hosts
                }

                for future in concurrent.futures.as_completed(future_to_host):
                    if self._netscan_cancel:
                        # Отменяем оставшиеся
                        for f in future_to_host:
                            f.cancel()
                        break

                    ip = future_to_host[future]
                    try:
                        result = future.result()
                        if result:
                            self._netscan_queue.put(("result", result))
                    except Exception:
                        pass

                    scanned += 1
                    if scanned % 10 == 0 or scanned == total:
                        self._netscan_queue.put(("progress", scanned, total))

            self._netscan_queue.put(("done", scanned, total))

        threading.Thread(target=scan_worker, daemon=True).start()
        self._poll_netscan_queue()


    def _scan_host(self, ip, ports):
        """Сканирует один хост: проверяет доступность и открытые порты.
        Возвращает dict с результатом или None, если хост недоступен.
        """
        # 1) Проверка доступности (быстрая) — ping через сокет на порт 80/443/445
        #    или просто пробуем подключиться к первому порту с коротким таймаутом
        alive = False

        # Сначала пробуем "лёгкую" проверку — несколько типовых портов
        quick_ports = [80, 443, 445, 135, 139, 22, 21]
        quick_ports = [p for p in quick_ports if p in ports] or ports[:5]

        for p in quick_ports:
            try:
                with socket.create_connection((ip, p), timeout=0.3):
                    alive = True
                    break
            except (socket.timeout, ConnectionRefusedError, OSError):
                continue

        if not alive:
            return None

        # 2) Хост доступен — сканируем все порты
        open_ports = []
        for port in ports:
            if self._netscan_cancel:
                break
            try:
                with socket.create_connection((ip, port), timeout=0.5):
                    open_ports.append(port)
            except (socket.timeout, ConnectionRefusedError, OSError):
                continue

        if not open_ports:
            return None

        # 3) Пытаемся получить имя хоста
        hostname = ""
        try:
            hostname = socket.gethostbyaddr(ip)[0]
        except (socket.herror, socket.gaierror, OSError):
            hostname = ""

        return {
            "ip": ip,
            "hostname": hostname,
            "ports": sorted(open_ports),
            "status": "online"
        }


    def stop_netscan(self):
        """Остановка сканирования"""
        self._netscan_cancel = True
        self.netscan_status_label.configure(text="Остановка...", text_color="orange")
        self.netscan_stop_btn.configure(state="disabled")


    def clear_netscan_results(self):
        """Очистка результатов сканирования"""
        for row in self._netscan_rows.values():
            row.destroy()
        self._netscan_rows.clear()
        self._netscan_results.clear()


    def _poll_netscan_queue(self):
        """Опрос очереди результатов сканирования (в главном потоке)"""
        if not self.running:
            return

        try:
            while True:
                item = self._netscan_queue.get_nowait()
                kind = item[0]

                if kind == "result":
                    result = item[1]
                    self._add_netscan_result(result)
                elif kind == "progress":
                    scanned, total = item[1], item[2]
                    self.netscan_progress.set(scanned / max(total, 1))
                    self.netscan_status_label.configure(
                        text=f"Сканирование: {scanned} / {total}",
                        text_color="orange"
                    )
                elif kind == "done":
                    scanned, total = item[1], item[2]
                    self._netscan_running = False
                    self.netscan_start_btn.configure(state="normal")
                    self.netscan_stop_btn.configure(state="disabled")
                    self.netscan_progress.set(1.0)

                    if self._netscan_cancel:
                        self.netscan_status_label.configure(
                            text=f"Остановлено. Просканировано: {scanned} / {total}, найдено: {len(self._netscan_results)}",
                            text_color="orange"
                        )
                    else:
                        self.netscan_status_label.configure(
                            text=f"Готово. Просканировано: {total}, найдено: {len(self._netscan_results)}",
                            text_color="green"
                        )
                    return  # выходим из цикла — больше опрашивать не нужно
        except queue.Empty:
            pass

        if self._netscan_running:
            self.window.after(100, self._poll_netscan_queue)
            
    def _add_netscan_result(self, result):
        """Добавляет строку результата в таблицу, сохраняя сортировку по IP."""
        ip = result["ip"]
        hostname = result["hostname"] or "—"
        ports = result["ports"]
        ports_text = self._format_ports(ports)

        self._netscan_results.append(result)

        # Строка
        row = ctk.CTkFrame(self.netscan_rows_container, height=32, corner_radius=4)
        row.pack_propagate(False)

        ctk.CTkLabel(row, text=ip, width=130, anchor="w",
                     font=ctk.CTkFont(size=12, weight="bold")).pack(side="left", padx=2)

        ctk.CTkLabel(row, text=hostname[:25], width=200, anchor="w",
                     font=ctk.CTkFont(size=12)).pack(side="left", padx=2)

        ctk.CTkLabel(row, text=ports_text[:60], width=400, anchor="w",
                     font=ctk.CTkFont(size=11), text_color="gray").pack(side="left", padx=2)

        status_label = ctk.CTkLabel(row, text="● online", width=100, anchor="w",
                                    font=ctk.CTkFont(size=11, weight="bold"),
                                    text_color="green")
        status_label.pack(side="left", padx=2)

        self._netscan_rows[ip] = row

        # --- Вставляем строку в правильное место по сортировке IP ---
        self._insert_row_sorted(ip, row)


    def _insert_row_sorted(self, ip, row):
        """Вставляет row в контейнер так, чтобы строки шли по возрастанию IP."""
        ip_key = self._ip_sort_key(ip)

        # Ищем первую строку, у которой IP больше нашего
        insert_before = None
        for existing_ip, existing_row in self._netscan_rows.items():
            if existing_ip == ip:
                continue
            if self._ip_sort_key(existing_ip) > ip_key:
                insert_before = existing_row
                break

        if insert_before is not None:
            row.pack(fill="x", padx=2, pady=1, before=insert_before)
        else:
            row.pack(fill="x", padx=2, pady=1)


    def _ip_sort_key(self, ip):
        """Ключ сортировки IP: кортеж из 4 чисел."""
        try:
            return tuple(int(part) for part in ip.split("."))
        except Exception:
            return (999, 999, 999, 999)


    def _format_ports(self, ports):
        """Форматирует список портов в компактную строку: 80, 443, 22-25"""
        if not ports:
            return "—"
        ports = sorted(set(ports))
        ranges = []
        start = prev = ports[0]
        for p in ports[1:]:
            if p == prev + 1:
                prev = p
            else:
                ranges.append((start, prev))
                start = prev = p
        ranges.append((start, prev))

        parts = []
        for s, e in ranges:
            if s == e:
                parts.append(str(s))
            else:
                parts.append(f"{s}-{e}")
        return ", ".join(parts)
    
