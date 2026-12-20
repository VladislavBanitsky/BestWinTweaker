# ui_monitor_tab.py
# Вкладка «Мониторинг» в главном окне BestWinTweaker.
# Создает разделы «ЦП», «ОЗУ», «Плата», «Сеть», «Диск», «Графический процессор» и обновляет их значения
# асинхронно, чтобы пользовательский интерфейс не зависал.

import concurrent.futures
import queue
import threading
import time

import cpuinfo
import customtkinter as ctk
import GPUtil
import psutil

from utilities import get_disk_type, no_show_gpu, get_ddr_type, get_board_model, is_laptop
from proc_colors import PROC_COLORS


class MonitorTabMixin:
    """Методы вкладки Monitor: системные секции и асинхронное обновление метрик."""

    def setup_monitor_tab(self):
        """Настройка вкладки мониторинга"""
        # Заголовок
        title_label = ctk.CTkLabel(
            self.monitor_tab,
            text="Мониторинг системы",
            font=ctk.CTkFont(size=24, weight="bold")
        )
        title_label.pack(pady=(5, 5))
        
        # Левая колонка
        left_column = ctk.CTkFrame(self.monitor_tab, fg_color="transparent")
        left_column.pack(side="left", fill="both", expand=True)

        # Правая колонка
        right_column = ctk.CTkFrame(self.monitor_tab, fg_color="transparent")
        right_column.pack(side="right", fill="both", expand=True)

        # Создаем секции
        self.create_cpu_section(left_column)
        self.create_ram_section(left_column)
        self.create_gpu_section(left_column)
        self.create_board_section(right_column)
        self.create_network_section(right_column)
        self.create_disk_section(right_column)

    def create_cpu_section(self, parent):
        cpu_frame = ctk.CTkFrame(parent)
        cpu_frame.pack(fill="x", padx=10, pady=5)

        cpu_header = ctk.CTkFrame(cpu_frame, height=40)
        cpu_header.pack(fill="x", padx=10, pady=(10, 0))
        cpu_header.pack_propagate(False)

        ctk.CTkLabel(cpu_header, text=f"CPU - Центральный процессор",
                     font=ctk.CTkFont(size=14, weight="bold")).pack(side="left")

        # Строка с названием CPU и кнопкой копирования
        cpu_name_frame = ctk.CTkFrame(cpu_frame, fg_color="transparent")
        cpu_name_frame.pack(anchor="w", padx=20, pady=(5, 0), fill="x")
        
        self.cpu_name = ctk.CTkLabel(cpu_name_frame, text=cpuinfo.get_cpu_info()['brand_raw'],
                                     font=ctk.CTkFont(size=14, weight="bold"))
        self.cpu_name.pack(side="left")
        
        # Кнопка копирования для CPU
        copy_btn = self._create_copy_button(cpu_name_frame, cpuinfo.get_cpu_info()['brand_raw'])
        copy_btn.pack(side="left", padx=5)

        self.cpu_progress = ctk.CTkProgressBar(cpu_frame, height=12)
        self.cpu_progress.pack(fill="x", pady=10, padx=20)
        self.cpu_progress.set(0)

        info_frame = ctk.CTkFrame(cpu_frame)
        info_frame.pack(fill="x", padx=20, pady=5)

        self.cpu_percent_label = ctk.CTkLabel(info_frame, text="Загрузка: 0%",
                                              font=ctk.CTkFont(size=14))
        self.cpu_percent_label.pack(side="left", padx=10)

        self.cpu_freq_label = ctk.CTkLabel(info_frame, text="Частота: 0 MHz",
                                           font=ctk.CTkFont(size=14))
        self.cpu_freq_label.pack(side="right", padx=10)

        cores_text = f"Ядер: {psutil.cpu_count()} логических, {psutil.cpu_count(logical=False)} физических"
        self.cores_label = ctk.CTkLabel(info_frame, text=cores_text, font=ctk.CTkFont(size=14))
        self.cores_label.pack()

    def create_ram_section(self, parent):
        ram_frame = ctk.CTkFrame(parent)
        ram_frame.pack(fill="x", padx=10, pady=5)

        ram_header = ctk.CTkFrame(ram_frame, height=40)
        ram_header.pack(fill="x", padx=10, pady=(10, 0))
        ram_header.pack_propagate(False)
                
        ctk.CTkLabel(ram_header, text=f"RAM - Оперативная память",
                     font=ctk.CTkFont(size=14, weight="bold")).pack(side="left")
        
        # Строка с названием RAM и кнопкой копирования
        ram_name_frame = ctk.CTkFrame(ram_frame, fg_color="transparent")
        ram_name_frame.pack(anchor="w", padx=20, pady=(5, 0), fill="x")
        
        ddr_type = get_ddr_type()
        self.ram_name = ctk.CTkLabel(ram_name_frame, text=ddr_type,
                                     font=ctk.CTkFont(size=14, weight="bold"))
        self.ram_name.pack(side="left")
        
        copy_ram_btn = self._create_copy_button(ram_name_frame, ddr_type)
        copy_ram_btn.pack(side="left", padx=5)
        
        self.ram_progress = ctk.CTkProgressBar(ram_frame, height=12)
        self.ram_progress.pack(fill="x", pady=10, padx=20)
        self.ram_progress.set(0)

        info_frame = ctk.CTkFrame(ram_frame)
        info_frame.pack(fill="x", padx=20, pady=5)

        self.ram_percent_label = ctk.CTkLabel(info_frame, text="Использовано: 0%",
                                              font=ctk.CTkFont(size=14))
        self.ram_percent_label.pack(side="left", padx=10)

        self.ram_usage_label = ctk.CTkLabel(info_frame, text="Использовано: 0 GB / 0 GB",
                                            font=ctk.CTkFont(size=14))
        self.ram_usage_label.pack(side="right", padx=10)
    
    def create_board_section(self, parent):
        board_frame = ctk.CTkFrame(parent)
        board_frame.pack(fill="x", padx=10, pady=5)
        
        # Определяем заголовок
        header_text = "Ноутбук" if is_laptop() else "Материнская плата"
        
        board_header = ctk.CTkFrame(board_frame, height=40)
        board_header.pack(fill="x", padx=10, pady=(10, 0))
        board_header.pack_propagate(False)
        ctk.CTkLabel(board_header, text=header_text,
                     font=ctk.CTkFont(size=14, weight="bold")).pack(side="left")
        
        # Строка с моделью материнской платы или ноутбука и кнопкой копирования
        board_name_frame = ctk.CTkFrame(board_frame, fg_color="transparent")
        board_name_frame.pack(anchor="w", padx=20, pady=(5, 0), fill="x")
        
        board_model = get_board_model()
        self.board_label = ctk.CTkLabel(board_name_frame, text=board_model, 
                                        font=ctk.CTkFont(size=14, weight="bold"))
        self.board_label.pack(side="left")
        
        copy_board_btn = self._create_copy_button(board_name_frame, board_model)
        copy_board_btn.pack(side="left", padx=5)
        
        
    def create_network_section(self, parent):
        net_frame = ctk.CTkFrame(parent)
        net_frame.pack(fill="x", padx=10, pady=5)

        net_header = ctk.CTkFrame(net_frame, height=40)
        net_header.pack(fill="x", padx=10, pady=(10, 0))
        net_header.pack_propagate(False)

        ctk.CTkLabel(net_header, text="Сеть",
                     font=ctk.CTkFont(size=14, weight="bold")).pack(side="left")

        # Строка с адаптером и кнопкой копирования
        net_adapter_frame = ctk.CTkFrame(net_frame, fg_color="transparent")
        net_adapter_frame.pack(anchor="w", padx=20, pady=(5, 0), fill="x")
        
        self.network_adapter_label = ctk.CTkLabel(
            net_adapter_frame, 
            text="Загрузка...", 
            font=ctk.CTkFont(size=14, weight="bold"), 
            justify="left"
        )
        self.network_adapter_label.pack(side="left")
        
        # Кнопка копирования для адаптера (будет обновляться)
        self._net_copy_btn = self._create_copy_button(net_adapter_frame, "")
        self._net_copy_btn.pack(side="left", padx=5)
        
        info_frame = ctk.CTkFrame(net_frame)
        info_frame.pack(fill="x", padx=20, pady=5)

        self.download_label = ctk.CTkLabel(info_frame, text="Загрузка: 0 MB/s",
                                           font=ctk.CTkFont(size=14))
        self.download_label.pack(side="left", pady=3)

        self.upload_label = ctk.CTkLabel(info_frame, text="Отдача: 0 MB/s",
                                         font=ctk.CTkFont(size=14))
        self.upload_label.pack(side="right", pady=3)

        traffic_frame = ctk.CTkFrame(net_frame)
        traffic_frame.pack(fill="x", padx=20, pady=5)

        self.total_download_label = ctk.CTkLabel(traffic_frame, text="Всего скачано: 0 GB",
                                                 font=ctk.CTkFont(size=14))
        self.total_download_label.pack(side="left", pady=2)

        self.total_upload_label = ctk.CTkLabel(traffic_frame, text="Всего отправлено: 0 GB",
                                               font=ctk.CTkFont(size=14))
        self.total_upload_label.pack(side="right", pady=2)

        self.prev_net = psutil.net_io_counters()
        self.prev_time = time.time()

    def create_disk_section(self, parent):
        disk_frame = ctk.CTkFrame(parent)
        disk_frame.pack(fill="x", padx=10, pady=5)

        disk_header = ctk.CTkFrame(disk_frame, height=40)
        disk_header.pack(fill="x", padx=10, pady=(10, 0))
        disk_header.pack_propagate(False)

        ctk.CTkLabel(disk_header, text="Диски",
                     font=ctk.CTkFont(size=14, weight="bold")).pack(side="left")

        self.disk_container = ctk.CTkFrame(disk_frame)
        self.disk_container.pack(fill="x", padx=20, pady=10)

        self.disk_widgets = {}
        
        # Добавляем индикатор загрузки
        self.disk_loading_label = ctk.CTkLabel(
            self.disk_container,
            text="Загрузка информации о дисках...",
            font=ctk.CTkFont(size=14),
            text_color="gray"
        )
        self.disk_loading_label.pack(pady=10)

    def create_gpu_section(self, parent):
            gpu_frame = ctk.CTkFrame(parent)
            gpu_frame.pack(fill="x", padx=10, pady=5)

            gpu_header = ctk.CTkFrame(gpu_frame, height=40)
            gpu_header.pack(fill="x", padx=10, pady=(10, 0))
            gpu_header.pack_propagate(False)

            ctk.CTkLabel(gpu_header, text="GPU - Видеокарта",
                         font=ctk.CTkFont(size=14, weight="bold")).pack(side="left")

            self.gpu_container = ctk.CTkFrame(gpu_frame)
            self.gpu_container.pack(fill="x", padx=20, pady=10)

            self.gpu_label = ctk.CTkLabel(self.gpu_container, text="Поиск GPU...",
                                          font=ctk.CTkFont(size=14))
            self.gpu_label.pack(pady=10)
            self.gpu_widgets = {}
            self._gpu_copy_btns = {}  # Для хранения кнопок копирования GPU

    def update_ram_async(self):
        """Асинхронное обновление ОЗУ: поток собирает данные, главный поток обновляет UI."""
        if self._ram_updating:
            return
        self._ram_updating = True

        def _update_ram_in_thread():
            try:
                ram = psutil.virtual_memory()
                data = {
                    'percent': ram.percent,
                    'used_gb': ram.used / (1024 ** 3),
                    'total_gb': ram.total / (1024 ** 3),
                }
                # Фоновый поток только кладёт результат в очередь
                self._ram_queue.put(data)
            except Exception as e:
                print(f"RAM update error in thread: {e}")
            finally:
                self._ram_updating = False

        threading.Thread(target=_update_ram_in_thread, daemon=True).start()
        # Опрос очереди — в главном потоке
        self._poll_ram_queue()


    def _poll_ram_queue(self):
        """Опрос очереди RAM в главном потоке."""
        if not self.running:
            return
        try:
            data = self._ram_queue.get_nowait()
        except queue.Empty:
            self.window.after(50, self._poll_ram_queue)
            return
        self._ram_cache = data
        self._update_ram_ui()
    
    
    def _update_ram_ui(self):
        """Обновление UI с информацией об ОЗУ"""
        try:
            if self._ram_cache:
                self.ram_progress.set(self._ram_cache['percent'] / 100)
                self.ram_percent_label.configure(text=f"Использовано: {self._ram_cache['percent']:.1f}%")
                self.ram_usage_label.configure(
                    text=f"Использовано: {self._ram_cache['used_gb']:.1f} GB / {self._ram_cache['total_gb']:.1f} GB"
                )
        except Exception as e:
            print(f"RAM UI update error: {e}")
            
    
    def update_disk_async(self):
        """Асинхронное обновление дисков: поток собирает данные, главный поток обновляет UI."""
        if self._disk_updating:
            return
        self._disk_updating = True

        def _update_disk_in_thread():
            try:
                current_disks = {}
                for partition in psutil.disk_partitions():
                    try:
                        if partition.opts and 'cdrom' in partition.opts.lower():
                            continue
                        usage = psutil.disk_usage(partition.mountpoint)
                        current_disks[partition.device] = {
                            'mount': partition.mountpoint,
                            'percent': usage.percent,
                            'used': usage.used,
                            'total': usage.total,
                            'type': get_disk_type(partition.device),
                        }
                    except Exception:
                        pass
                self._disk_queue.put(current_disks)
            except Exception as e:
                print(f"Disk update error in thread: {e}")
            finally:
                self._disk_updating = False

        threading.Thread(target=_update_disk_in_thread, daemon=True).start()
        self._poll_disk_queue()


    def _poll_disk_queue(self):
        """Опрос очереди дисков в главном потоке."""
        if not self.running:
            return
        try:
            data = self._disk_queue.get_nowait()
        except queue.Empty:
            self.window.after(50, self._poll_disk_queue)
            return
        self._disk_cache = data
        self._update_disk_ui()
    
    
    def _update_disk_ui(self):
        """Обновление UI с информацией о дисках"""
        try:
            if not self.running:
                return
                
            # Удаляем индикатор загрузки, если он есть
            if hasattr(self, 'disk_loading_label') and self.disk_loading_label.winfo_exists():
                self.disk_loading_label.destroy()
            
            current_disks = self._disk_cache
            
            # Удаляем виджеты для дисков, которые больше не существуют
            for device in list(self.disk_widgets.keys()):
                if device not in current_disks:
                    for widget in self.disk_widgets[device]:
                        widget.destroy()
                    del self.disk_widgets[device]

            # Создаем или обновляем виджеты для существующих дисков
            for device, info in current_disks.items():
                if device not in self.disk_widgets:
                    disk_frame = ctk.CTkFrame(self.disk_container)
                    disk_frame.pack(fill="x", pady=2)

                    # Строка с названием диска и кнопками
                    disk_name_frame = ctk.CTkFrame(disk_frame, fg_color="transparent")
                    disk_name_frame.pack(anchor="w", padx=5, pady=(2, 0), fill="x")
                    
                    disk_type_text = info.get('type', 'Unknown')
                    disk_name = f"{device} ({disk_type_text})"
                    
                    name_label = ctk.CTkLabel(
                        disk_name_frame, 
                        text=disk_name,
                        font=ctk.CTkFont(size=14, weight="bold")
                    )
                    name_label.pack(side="left")
                    
                    copy_type_btn = self._create_copy_button(
                        disk_name_frame, 
                        disk_type_text,
                        "Копировать тип диска"
                    )
                    copy_type_btn.pack(side="left", padx=2)

                    progress = ctk.CTkProgressBar(disk_frame, height=12)
                    progress.pack(fill="x", padx=5, pady=2)

                    info_label = ctk.CTkLabel(
                        disk_frame, 
                        text="",
                        font=ctk.CTkFont(size=14)
                    )
                    info_label.pack(anchor="w", padx=5, pady=(0, 2))

                    self.disk_widgets[device] = [disk_frame, name_label, progress, info_label]

                _, _, progress, info_label = self.disk_widgets[device]
                
                # Безопасное получение значений
                if 'used' in info and 'total' in info:
                    used_gb = info['used'] / (1024 ** 3)
                    total_gb = info['total'] / (1024 ** 3)
                else:
                    used_gb = info.get('used_gb', 0)
                    total_gb = info.get('total_gb', 0)

                progress.set(info['percent'] / 100)
                info_label.configure(text=f"Использовано: {info['percent']:.1f}% ({used_gb:.1f}/{total_gb:.1f} GB)")
        except Exception as e:
            print(f"Disk UI update error: {e}")

    def update_cpu_info(self):
        try:
            cpu_percent = psutil.cpu_percent(interval=0.5)
            self.cpu_progress.set(cpu_percent / 100)
            self.cpu_percent_label.configure(text=f"Загрузка: {cpu_percent:.1f}%")

            cpu_freq = psutil.cpu_freq()
            if cpu_freq:
                self.cpu_freq_label.configure(text=f"Частота: {cpu_freq.current:.0f} MHz")
        except Exception as e:
            print(f"CPU update error: {e}")

    def update_network_info(self):
        try:
            current_net = psutil.net_io_counters()
            current_time = time.time()

            time_diff = current_time - self.prev_time
            if time_diff > 0:
                download_speed = (current_net.bytes_recv - self.prev_net.bytes_recv) / time_diff / (1024 ** 2)
                upload_speed = (current_net.bytes_sent - self.prev_net.bytes_sent) / time_diff / (1024 ** 2)

                self.download_label.configure(text=f"Загрузка: {download_speed:.2f} MB/s")
                self.upload_label.configure(text=f"Отдача: {upload_speed:.2f} MB/s")

            total_download_gb = current_net.bytes_recv / (1024 ** 3)
            total_upload_gb = current_net.bytes_sent / (1024 ** 3)
            self.total_download_label.configure(text=f"Всего скачано: {total_download_gb:.2f} GB")
            self.total_upload_label.configure(text=f"Всего отправлено: {total_upload_gb:.2f} GB")

            self.prev_net = current_net
            self.prev_time = current_time
        except Exception as e:
            print(f"Network update error: {e}")

    def update_gpu_info(self):
        """Обновление информации о GPU"""
        try:
            if self._gpu_updating:
                return

            self._gpu_updating = True

            def _update_gpu_in_thread():
                try:
                    gpus = []
                    
                    # Пробуем GPUtil
                    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
                        future = executor.submit(GPUtil.getGPUs)
                        try:
                            gpus = future.result(timeout=2.0)
                        except (concurrent.futures.TimeoutError, Exception) as e:
                            print(f"GPUtil error: {e}")
                            gpus = []
                    
                    # Если GPUtil не нашел GPU, пробуем WMI
                    if not gpus:
                        try:
                            import wmi
                            import pythoncom
                            pythoncom.CoInitialize()
                            c = wmi.WMI()
                            gpu_wmi = c.Win32_VideoController()
                            pythoncom.CoUninitialize()
                            
                            if gpu_wmi:
                                for wmi_gpu in gpu_wmi:
                                    gpu_name = getattr(wmi_gpu, 'Name', '')
                                    if gpu_name and not no_show_gpu(gpu_name):
                                        # Создаем словарь вместо объекта
                                        gpu_dict = {
                                            'name': gpu_name,
                                            'load': 0.0,
                                            'temperature': 0.0,
                                            'memory_used': 0,
                                            'memory_total': 0,
                                            'memory_util': 0.0
                                        }
                                        # Пробуем получить память
                                        ram_bytes = getattr(wmi_gpu, 'AdapterRAM', 0)
                                        if ram_bytes and ram_bytes > 0:
                                            gpu_dict['memory_total'] = ram_bytes / (1024 ** 2)
                                        gpus.append(gpu_dict)
                        except Exception as e:
                            print(f"WMI GPU fallback error: {e}")
                    
                    self._safe_after(0, lambda: self._update_gpu_ui(gpus))
                    self._gpu_updating = False

                except Exception as e:
                    print(f"GPU check error: {e}")
                    self.window.after(0, lambda: self._update_gpu_ui([]))
                    self._gpu_updating = False

            threading.Thread(target=_update_gpu_in_thread, daemon=True).start()

        except Exception as e:
            print(f"GPU update error: {e}")
            self._gpu_updating = False

    def _update_gpu_ui(self, gpus):
        """Обновление UI с информацией о GPU (выполняется в главном потоке)"""
        try:
            # ФИЛЬТРУЕМ ВСТРОЙКИ
            filtered_gpus = []
            integrated_keywords = ['Intel', 'UHD', 'HD Graphics', 'Iris', 'Radeon Graphics', 'AMD Radeon']
            
            for gpu in gpus:
                gpu_name = ""
                if hasattr(gpu, 'name'):
                    gpu_name = gpu.name
                elif isinstance(gpu, dict):
                    gpu_name = gpu.get('name', '')
                
                # Пропускаем встройки
                if any(keyword in gpu_name for keyword in integrated_keywords):
                    import GPUtil

                    gpus = GPUtil.getGPUs()
                    if gpus:
                        gpu = gpus  # Берём первый GPU
                        print(f"Загрузка: {gpu.load * 100:.2f}%")  # Процент использования вычислительных ресурсов
                        print(f"Память: {gpu.memoryUsed} / {gpu.memoryTotal} МБ")
                        print(f"Температура: {gpu.temperature} °C")
                        
                filtered_gpus.append(gpu)
            
            gpus = filtered_gpus
            
            # Проверяем, есть ли данные
            if not gpus or (isinstance(gpus, list) and len(gpus) == 0):
                if hasattr(self, '_gpu_detected') and self._gpu_detected:
                    return
                
                for widget in self.gpu_container.winfo_children():
                    widget.destroy()
                self.gpu_widgets.clear()
                self._gpu_copy_btns.clear()
                self._gpu_detected = False
                
                self.gpu_label = ctk.CTkLabel(
                    self.gpu_container, 
                    text="GPU не обнаружен",
                    font=ctk.CTkFont(size=14)
                )
                self.gpu_label.pack(pady=10)
                return
            
            # УДАЛЯЕМ СТАРЫЙ ЛЕЙБЛ "Поиск GPU...", если он есть
            if hasattr(self, 'gpu_label') and self.gpu_label.winfo_exists():
                self.gpu_label.destroy()
                delattr(self, 'gpu_label')
            
            self._gpu_detected = True
            
            # --- НОВАЯ ЛОГИКА: обновляем существующие виджеты или создаем новые ---
            
            # Получаем текущие виджеты
            current_widgets = list(self.gpu_widgets.keys())
            needed_widgets = [f"gpu_{i}" for i in range(len(gpus))]
            
            # Удаляем лишние виджеты
            for widget_id in current_widgets:
                if widget_id not in needed_widgets:
                    for widget in self.gpu_widgets[widget_id]:
                        widget.destroy()
                    del self.gpu_widgets[widget_id]
            
            # Обновляем или создаем виджеты для каждого GPU
            for i, gpu in enumerate(gpus):
                gpu_id = f"gpu_{i}"
                
                # Получаем данные в зависимости от типа объекта
                if hasattr(gpu, 'name'):
                    gpu_name = gpu.name
                    gpu_load = gpu.load * 100 if hasattr(gpu, 'load') else 0
                    gpu_temp = gpu.temperature if hasattr(gpu, 'temperature') else 0
                    gpu_memory_used = gpu.memoryUsed if hasattr(gpu, 'memoryUsed') else 0
                    gpu_memory_total = gpu.memoryTotal if hasattr(gpu, 'memoryTotal') else 0
                    gpu_memory_util = gpu.memoryUtil * 100 if hasattr(gpu, 'memoryUtil') else 0
                elif isinstance(gpu, dict):
                    gpu_name = gpu.get('name', 'Unknown GPU')
                    gpu_load = gpu.get('load', 0)
                    gpu_temp = gpu.get('temperature', 0)
                    gpu_memory_used = gpu.get('memory_used', 0)
                    gpu_memory_total = gpu.get('memory_total', 0)
                    gpu_memory_util = gpu.get('memory_util', 0)
                else:
                    continue
                
                if gpu_id not in self.gpu_widgets:
                    # Создаем новый виджет
                    gpu_card_frame = ctk.CTkFrame(self.gpu_container)
                    gpu_card_frame.pack(fill="x", pady=3)
                    
                    # Строка с названием GPU и кнопкой копирования
                    gpu_name_frame = ctk.CTkFrame(gpu_card_frame, fg_color="transparent")
                    gpu_name_frame.pack(anchor="w", padx=10, pady=(5, 0), fill="x")
                    
                    name_label = ctk.CTkLabel(
                        gpu_name_frame, 
                        text=gpu_name,
                        font=ctk.CTkFont(size=14, weight="bold")
                    )
                    name_label.pack(side="left")
                    
                    copy_gpu_btn = self._create_copy_button(gpu_name_frame, gpu_name)
                    copy_gpu_btn.pack(side="left", padx=5)
                    
                    load_progress = ctk.CTkProgressBar(gpu_card_frame, height=12)
                    load_progress.pack(fill="x", padx=10, pady=5)
                    
                    info_label = ctk.CTkLabel(
                        gpu_card_frame, 
                        text="",
                        font=ctk.CTkFont(size=14)
                    )
                    info_label.pack(anchor="w", padx=10, pady=(0, 5))
                    
                    self.gpu_widgets[gpu_id] = [gpu_card_frame, name_label, load_progress, info_label]
                else:
                    # Обновляем существующий виджет
                    gpu_card_frame, name_label, load_progress, info_label = self.gpu_widgets[gpu_id]
                    
                    # Обновляем имя (на случай, если оно изменилось)
                    name_label.configure(text=gpu_name)
                    
                    # Обновляем кнопку копирования
                    if gpu_id in self._gpu_copy_btns:
                        self._gpu_copy_btns[gpu_id].configure(command=lambda: self._copy_to_clipboard(gpu_name))
                
                # Обновляем данные ВНЕ зависимости от того, создан виджет или обновлен
                _, _, load_progress, info_label = self.gpu_widgets[gpu_id]
                
                load_progress.set(gpu_load / 100 if gpu_load > 0 else 0)
                
                if gpu_memory_total > 0:
                    info_text = f"Загрузка: {gpu_load:.1f}% | Температура: {gpu_temp:.0f}°C | "
                    info_text += f"Память: {gpu_memory_util:.1f}% | VRAM: {gpu_memory_used:.0f}/{gpu_memory_total:.0f} MB"
                else:
                    info_text = f"Загрузка: {gpu_load:.1f}% | Температура: {gpu_temp:.0f}°C"
                
                info_label.configure(text=info_text)
                        
        except Exception as e:
            print(f"GPU UI update error: {e}")
            import traceback
            traceback.print_exc()
    
