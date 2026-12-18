import psutil
import platform
import datetime
import queue
import threading
import time
from PIL import Image as PILImage
import cpuinfo
import json
import re
import tkinter as tk
from tkinter import messagebox
import customtkinter as ctk
import subprocess
import ctypes
import os
import socket
import ipaddress
import concurrent.futures

from tkinter import *

# ПАТЧ ДОЛЖЕН БЫТЬ ПРИМЕНЕН ДО ИМПОРТА GPUtil!
import patch_subprocess  # <-- ПЕРВЫМ ИМПОРТОМ
# Импортируем GPUtil после патча
import GPUtil

from utilities import blur_window, get_work_area, center_window, no_show_gpu, get_disk_type, get_ddr_info, get_ddr_type, get_board_model, resource_path, callback, start_download, get_windows_version, tk_get_scaling, physical_to_logical, logical_to_physical, is_laptop
from uwpremover import *
from TweakerTools import TweakerTools
from StartupManager import StartupManager
from ConfigManager import ConfigManager
from StatusManager import StatusManager
from ProcessesManager import ProcessesManager
from NetworkScanner import NetworkScanner
from proc_colors import PROC_COLORS

# Настройка внешнего вида customtkinter
ctk.set_appearance_mode("light")
ctk.set_default_color_theme("blue")

from version import VERSION


class BestWinTweaker:
    """Класс графического интерфейса"""
    
    def __init__(self, initial_data):
        self.initial_data = initial_data or {}
        self.window = ctk.CTk()
        self.window.title("BestWinTweaker - Системный монитор и оптимизатор")
        center_window(self.window, 1400, 690)
        self.window.iconbitmap(resource_path('./resources/images/BestWinTweaker.ico'))
        self.network_scanner = NetworkScanner()
        blur_window(self.window)
        
        # Инициализация менеджеров
        self.config_manager = ConfigManager()
        
        # Загружаем сохраненную тему
        saved_theme = self.config_manager.get_theme()
        ctk.set_appearance_mode(saved_theme)
        
        # Восстанавливаем геометрию окна
        self._restore_window_geometry()
        
        # Переменные для обновления
        self.running = True
        self.update_interval = 2000
        self._gpu_detected = False
        self._cpu_count = psutil.cpu_count(logical=True) or 1
        
        # Флаги для потоков
        self._disk_updating = False
        self._ram_updating = False
        self._netscan_running = False
        self._disk_cache = {}
        self._ram_cache = {}
        self._copy_icon_cache = None
        
        self.original_states = {}  # словарь для снапшотов автозагрузки
        
        # Очереди для исправления ошибки Main thread is not in main loop
        self._uwp_queue = queue.Queue()
        self._uwp_remove_queue = queue.Queue()
        self._bing_queue = queue.Queue()
        self._watermark_queue = queue.Queue()
        self._ping_queue = queue.Queue()
        self._ram_queue = queue.Queue()
        self._disk_queue = queue.Queue()
        self._netscan_queue = queue.Queue()
        
        self.autostart_manager = StartupManager()
        
        # Загружаем предварительные данные
        self.preloaded_disks = self.initial_data.get('Диски', {})
        self.preloaded_ram = self.initial_data.get('Оперативная память', {})
        self.preloaded_cpu = self.initial_data.get('CPU', {})
        self.preloaded_gpu = self.initial_data.get('Видеокарта', [])
        self.preloaded_network = self.initial_data.get('Сеть', {})
        self.preloaded_board = self.initial_data.get('Материнская плата', {})
        self.preloaded_autostart = self.initial_data.get('Автозагрузка', [])
        self.preloaded_uwp = self.initial_data.get('UWP приложения', [])

        self.setup_ui()
        self.apply_preloaded_data()  # Применяем предзагруженные данные
        self.start_updates()
    
    def _restore_window_geometry(self):
        default_w, default_h = 1400, 690
        self.window.update_idletasks()

        geometry = self.config_manager.get_window_geometry()

        if not geometry:
            center_window(self.window, default_w, default_h)
            return

        # geometry хранится в логических пикселях — CTk.geometry() ждёт именно их
        x = geometry['x']
        y = geometry['y']
        w = max(geometry['width'], 800)
        h = max(geometry['height'], 500)

        # Проверка «уехавшего» окна — в логических пикселях
        work_x, work_y, work_w, work_h = get_work_area(self.window)
        if not (-work_w < x < work_w * 2 and -work_h < y < work_h * 2):
            center_window(self.window, default_w, default_h)
            return

        self.window.geometry(f"{w}x{h}+{x}+{y}")

        if geometry['maximized']:
            self.window.after(50, lambda: self.window.state('zoomed'))

        self._last_normal_geometry = None
        self.window.bind('<Configure>', self._on_window_configure, add='+')
        
    def _on_window_configure(self, event):
        """Запоминает геометрию окна в нормальном (не maximized) состоянии."""
        if event.widget is not self.window:
            return
        try:
            if self.window.state() == 'normal':
                geom = self.window.geometry()
                size, pos = geom.split('+', 1) if '+' in geom else (geom, '0+0')
                w, h = map(int, size.split('x'))
                x, y = map(int, pos.split('+'))
                self._last_normal_geometry = (x, y, w, h)
        except Exception:
            pass
    
    def _save_window_geometry(self):
        self.window.update_idletasks()
        is_maximized = self.window.state() == 'zoomed'

        if is_maximized:
            x, y, w, h = getattr(self, '_last_normal_geometry', (100, 100, 1400, 690))
        else:
            geom = self.window.geometry()   # CTk: логические пиксели
            size, pos = geom.split('+', 1) if '+' in geom else (geom, '0+0')
            w, h = map(int, size.split('x'))
            x, y = map(int, pos.split('+'))
            self._last_normal_geometry = (x, y, w, h)

        self.config_manager.set_window_geometry(x, y, w, h, maximized=is_maximized)
    
    def _load_copy_icon(self):
        """Загружает иконку копирования с поддержкой тёмной/светлой темы"""
        if hasattr(self, '_copy_icon_cache') and self._copy_icon_cache is not None:
            return self._copy_icon_cache
        
        try:
            # Загружаем две версии иконки
            light_icon_path = resource_path('./resources/images/copy.png')
            dark_icon_path = resource_path('./resources/images/copy_dark.png')
            
            light_img = PILImage.open(light_icon_path)
            dark_img = PILImage.open(dark_icon_path)
            
            light_img = light_img.resize((20, 20), PILImage.Resampling.LANCZOS)
            dark_img = dark_img.resize((20, 20), PILImage.Resampling.LANCZOS)
            
            self._copy_icon_cache = ctk.CTkImage(
                light_image=light_img,
                dark_image=dark_img,
                size=(20, 20)
            )
            return self._copy_icon_cache
        except Exception as e:
            print(f"Ошибка загрузки иконки: {e}")
            return None
    
    def _create_copy_button(self, parent, text_to_copy, tooltip="Копировать"):
        """Создает кнопку копирования с иконкой"""
        icon = self._load_copy_icon()
        
        btn = ctk.CTkButton(
            parent,
            image=icon if icon else None,
            text="" if icon else "Копировать",  # Если нет иконки, показываем текст
            width=30,
            height=25,
            font=ctk.CTkFont(size=12),
            fg_color="transparent",
            hover_color="#3a3a5a",
            command=lambda: self._copy_to_clipboard(text_to_copy)
        )
        return btn
    
    def _copy_to_clipboard(self, text):
        """Копирует текст в буфер обмена"""
        try:
            self.window.clipboard_clear()
            self.window.clipboard_append(str(text))
            self.window.update()
            self.status_manager.set_status(
                f"Скопировано: {text[:50]}{'...' if len(text) > 50 else ''}", 
                "green", 
                priority=1,
                timeout=2000
            )
        except Exception as e:
            self.status_manager.set_status(
                f"Ошибка копирования: {e}", 
                "red", 
                priority=2,
                timeout=3000
            )

    
    def apply_preloaded_data(self):
        """Применяет данные, загруженные во время заставки"""
        
        # Применяем CPU данные
        if self.preloaded_cpu and 'name' in self.preloaded_cpu:
            self.cpu_name.configure(text=self.preloaded_cpu['name'])
            cores_text = f"Ядер: {self.preloaded_cpu.get('cores_logical', 0)} логических, {self.preloaded_cpu.get('cores_physical', 0)} физических"
            self.cores_label.configure(text=cores_text)
        
        # Применяем RAM данные
        if self.preloaded_ram and 'ddr_type' in self.preloaded_ram:
            self.ram_name.configure(text=self.preloaded_ram['ddr_type'])
        
        # Применяем данные дисков
        if self.preloaded_disks:
            self._disk_cache = self.preloaded_disks
            self._update_disk_ui()
        
        # Применяем данные GPU
        if self.preloaded_gpu:
            self._update_gpu_ui(self.preloaded_gpu)
        
        # Применяем данные сети
        if self.preloaded_network:
            total_download_gb = self.preloaded_network.get('bytes_recv_gb', 0)
            total_upload_gb = self.preloaded_network.get('bytes_sent_gb', 0)
            self.total_download_label.configure(text=f"Всего скачано: {total_download_gb:.2f} GB")
            self.total_upload_label.configure(text=f"Всего отправлено: {total_upload_gb:.2f} GB")
            adapter_model = self.preloaded_network.get('adapter_model', 'Не обнаружено')
            self.network_adapter_label.configure(text=f"{adapter_model}")
            # Обновляем кнопку копирования для сети
            if hasattr(self, '_net_copy_btn'):
                self._net_copy_btn.configure(command=lambda: self._copy_to_clipboard(adapter_model))
        
        # Применяем данные материнской платы
        if self.preloaded_board and 'model' in self.preloaded_board:
            self.board_label.configure(text=self.preloaded_board['model'])
        
        # Применяем данные автозагрузки
        if self.preloaded_autostart:
            self.autostart_programs = self.preloaded_autostart
            self.load_autostart_programs()
        
        # Применяем UWP данные
        if self.preloaded_uwp:
            self.uwp_apps = self.preloaded_uwp
            self.display_uwp_apps_fixed()
        
        # Применяем данные процессов
        if self.initial_data.get('Процессы'):
            self.processes_data = self.initial_data['Процессы']
            self._update_processes_ui(self.processes_data)
    
    def setup_ui(self):
        # Главный контейнер
        self.main_container = ctk.CTkFrame(self.window)
        self.main_container.pack(fill="both", expand=True, padx=10, pady=10)

        # Верхняя панель с заголовком
        self.create_header()

        # Создание вкладок
        self.tabview = ctk.CTkTabview(self.main_container, command=self._on_tab_changed)
        self.tabview.pack(fill="both", expand=True, padx=10, pady=0)
        
        # Нижняя панель
        self.create_footer()
        
        # Вкладка мониторинга
        self.monitor_tab = self.tabview.add("Мониторинг")
        self.setup_monitor_tab()
        
        # Вкладка процессов
        self.processes_tab = self.tabview.add("Процессы")
        self.setup_processes_tab()

        # Вкладка оптимизации
        self.optimize_tab = self.tabview.add("Оптимизация")
        self.setup_optimize_tab()

        # Вкладка автозагрузки
        self.autostart_tab = self.tabview.add("Автозагрузка")
        self.setup_autostart_tab()

        # Новая вкладка: Удаление UWP-приложений
        self.uwp_tab = self.tabview.add("UWP-приложения")
        self.setup_uwp_tab()
        
        # Вкладка сетевого сканера
        self.netscan_tab = self.tabview.add("Сетевой сканер")
        self.setup_netscan_tab()

        # Вкладка О программе
        self.about_tab = self.tabview.add("О программе")
        self.setup_about_tab()

        self.load_autostart_programs()
        self.load_uwp_apps()
    
    def _on_tab_changed(self):
        """При входе на вкладку 'Процессы' — делаем полное обновление,
        если данных ещё нет или они устарели (старше 30 сек)."""
        try:
            if self.tabview.get() != "Процессы":
                return
        except Exception:
            return

        if not self._initial_load_done or self._processes_data_stale():
            self.load_processes_full()


    def _processes_data_stale(self, max_age=30):
        """Проверяет, устарел ли список процессов."""
        ts = getattr(self, '_processes_last_full_ts', 0)
        return (time.time() - ts) > max_age
    
    def setup_uwp_tab(self):
        """Настройка вкладки управления UWP-приложениями"""
        # Создаем экземпляр класса удаления
        self.uwp_remover = UWPRemover(self.window)
        
        # Заголовок
        title_label = ctk.CTkLabel(
            self.uwp_tab,
            text="Управление UWP-приложениями",
            font=ctk.CTkFont(size=24, weight="bold")
        )
        title_label.pack(pady=(5, 5))
        
        # Контейнер со скроллом
        self.uwp_container = ctk.CTkScrollableFrame(self.uwp_tab)
        self.uwp_container.pack(fill="both", expand=True, padx=10, pady=10)
        
        # Переменные
        self.uwp_apps = []
        self.uwp_vars = {}
        
        # Панель с кнопками
        control_frame = ctk.CTkFrame(self.uwp_tab)
        control_frame.pack(fill="x", padx=10, pady=5)
        
        # Кнопка удаления выбранных приложений (на том же фрейме)
        self.remove_selected_uwp_btn = ctk.CTkButton(
            control_frame,
            text="Удалить выбранные",
            command=self.remove_selected_uwp_apps,
            width=150,
            fg_color="red",
            hover_color="darkred"
        )
        self.remove_selected_uwp_btn.pack(side="left", padx=5)
        
        # Кнопка обновления
        self.refresh_uwp_btn = ctk.CTkButton(
            control_frame,
            text="Обновить список",
            command=self.load_uwp_apps,
            width=120
        )
        self.refresh_uwp_btn.pack(side="left", padx=10)

    def load_uwp_apps(self):
        """Загрузка UWP-приложений"""
        # Очищаем контейнер в главном потоке
        for widget in self.uwp_container.winfo_children():
            widget.destroy()
        
        self.status_manager.set_status(text="Загрузка списка приложений...", color="orange", priority=1)
        self.refresh_uwp_btn.configure(state="disabled")
        
        def load_in_thread():
            try:
                # Получаем приложения
                apps = self.uwp_remover.get_removable_apps()
                
                # Ключевой момент: не вызывайте window.after, просто поместите результат в очередь
                self._uwp_queue.put(("success", apps))
                
            except Exception as e:
                error_msg = f"Ошибка: {str(e)}"
                self.window.after(0, lambda: self.status_manager.set_status(text=error_msg, color="red", priority=2, timeout=5000))
                self.window.after(0, lambda: self.refresh_uwp_btn.configure(state="normal"))
        
        # Запускаем в потоке
        threading.Thread(target=load_in_thread, daemon=True).start()
        # Запускаем проверку очереди в главном потоке
        self._poll_uwp_queue()
    
    
    def _poll_uwp_queue(self):
        try:
            status, data = self._uwp_queue.get_nowait()
        except queue.Empty:
            # Очередь пуста, проверьте снова через 100 мс
            self.window.after(100, self._poll_uwp_queue)
            return

        # Выполняется в главном потоке, безопасное обновление интерфейса
        if status == "success":
            self.uwp_apps = data
            self.display_uwp_apps_fixed()
        else:
            error_msg = f"Ошибка: {data}"
            self.status_manager.set_status(error_msg, "red", priority=2, timeout=5000)
            self.refresh_uwp_btn.configure(state="normal")
    
    
    def display_uwp_apps_fixed(self):
        """Отображение UWP-приложений"""
        # Очищаем контейнер
        for widget in self.uwp_container.winfo_children():
            widget.destroy()
        
        self.uwp_vars.clear()
        
        if not self.uwp_apps:
            empty_label = ctk.CTkLabel(
                self.uwp_container,
                text="Не найдено приложений для удаления",
                font=ctk.CTkFont(size=14),
                text_color="gray"
            )
            empty_label.pack(pady=50)
            self.status_manager.set_status(text="Не найдено приложений для удаления", color="orange", priority=1, timeout=1000)
            self.refresh_uwp_btn.configure(state="normal")
            return
        
        # Статистика
        safe_count = sum(1 for app in self.uwp_apps if app['is_safe'])
        stats_text = f"Найдено: {len(self.uwp_apps)} | Можно удалить: {safe_count}"
        self.status_manager.set_status(text=stats_text, color="green", priority=1, timeout=3000)
        
        # Отображаем каждое приложение
        for app in self.uwp_apps:
            app_frame = ctk.CTkFrame(self.uwp_container)
            app_frame.pack(fill="x", padx=5, pady=3)
            
            # Чекбокс
            var = tk.BooleanVar()
            self.uwp_vars[app['package_name']] = var
            
            checkbox = ctk.CTkCheckBox(app_frame, text="", variable=var)
            checkbox.pack(side="left", padx=5)
            
            # Иконка
            icon = "✓" if app['is_safe'] else "⚠"
            icon_label = ctk.CTkLabel(
                app_frame, 
                text=icon,
                text_color="green" if app['is_safe'] else "orange",
                font=ctk.CTkFont(size=14)
            )
            icon_label.pack(side="left", padx=5)
            
            # Информация
            info_frame = ctk.CTkFrame(app_frame, fg_color="transparent")
            info_frame.pack(side="left", fill="x", expand=True)
            
            name_label = ctk.CTkLabel(
                info_frame,
                text=app['name'],
                font=ctk.CTkFont(size=12, weight="bold"),
                anchor="w"
            )
            name_label.pack(anchor="w")
            
            details = f"Версия: {app['version']}"
            if not app['is_safe']:
                details += " | Удаляйте осторожно"
            
            details_label = ctk.CTkLabel(
                info_frame,
                text=details,
                font=ctk.CTkFont(size=10),
                text_color="gray",
                anchor="w"
            )
            details_label.pack(anchor="w")
        
        self.refresh_uwp_btn.configure(state="normal")
    
    def remove_selected_uwp_apps(self):
        """Удаление всех выбранных UWP-приложений"""
        selected = [
            (package_name, app_name)
            for package_name, var in self.uwp_vars.items()
            if var.get()
        ]

        if not selected:
            messagebox.showinfo("Ничего не выбрано", "Отметьте приложения для удаления.")
            return

        names_preview = ", ".join(name for _, name in selected[:5])
        if len(selected) > 5:
            names_preview += f" и ещё {len(selected) - 5}"

        if not messagebox.askyesno(
            "Подтверждение",
            f"Удалить выбранные приложения ({len(selected)}):\n\n"
            f"{names_preview}\n\nЭто действие нельзя отменить."
        ):
            return

        self.status_manager.set_status(
            text=f"Удаление {len(selected)} приложений...",
            color="orange",
            priority=1
        )
        self.refresh_uwp_btn.configure(state="disabled")
        self.remove_selected_uwp_btn.configure(state="disabled")

        def remove_thread():
            try:
                success_count = 0
                for package_name, _ in selected:
                    if self.uwp_remover.remove_app(package_name):
                        success_count += 1
                self._uwp_remove_queue.put(("bulk_done", success_count, len(selected)))  # кладём в очередь
            except Exception as e:
                self._uwp_remove_queue.put(("error", str(e), "bulk"))

        threading.Thread(target=remove_thread, daemon=True).start()
        self._poll_uwp_remove_queue()  # опрашиваем очередь 
    
    def _poll_uwp_remove_queue(self):
        """Опрос очереди удаления UWP-приложений в главном потоке."""
        try:
            status, result, app_name = self._uwp_remove_queue.get_nowait()
        except queue.Empty:
            # Очередь пуста — проверим снова через 100 мс
            self.window.after(100, self._poll_uwp_remove_queue)
            return

        if status == "done":
            if result:
                self.status_manager.set_status(f"{app_name} удалено", "green", priority=1, timeout=3000)
                self.load_uwp_apps()
            else:
                self.status_manager.set_status(f"Ошибка при удалении {app_name}", "red", priority=2, timeout=5000)
                self.refresh_uwp_btn.configure(state="normal")
        elif status == "bulk_done":
            self.refresh_uwp_btn.configure(state="normal")
            self.remove_selected_uwp_btn.configure(state="normal")
            if result > 0:
                self.status_manager.set_status(
                    f"Удалено приложений: {result} из {app_name}",
                    "green",
                    priority=1,
                    timeout=5000
                )
                self.load_uwp_apps()
            else:
                self.status_manager.set_status(
                    "Не удалось удалить ни одного приложения",
                    "red",
                    priority=2,
                    timeout=5000
                )
        else:  # "error"
            self.refresh_uwp_btn.configure(state="normal")
            self.remove_selected_uwp_btn.configure(state="normal")
            self.status_manager.set_status(f"Ошибка: {result}", "red", priority=2, timeout=5000)
    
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

    def setup_optimize_tab(self):
        """Настройка вкладки оптимизации"""
        # Заголовок
        title_label = ctk.CTkLabel(
            self.optimize_tab,
            text="Инструменты оптимизации системы",
            font=ctk.CTkFont(size=24, weight="bold")
        )
        title_label.pack(pady=(5, 5))
        
        # Контейнер для кнопок
        buttons_container = ctk.CTkFrame(self.optimize_tab)
        buttons_container.pack(fill="both", expand=True, padx=20, pady=20)

        # Фрейм для кнопок (сетка 4x3)
        buttons_grid = ctk.CTkFrame(buttons_container)
        buttons_grid.pack(expand=True)

        # Вспомогательная функция для создания кнопки с подсказкой
        def create_tool_button(parent, text, command, tooltip, row, col, **kwargs):
            btn = ctk.CTkButton(
                parent,
                text=text,
                command=command,
                width=250,
                height=60,
                font=ctk.CTkFont(size=14),
                **kwargs
            )
            btn.grid(row=row, column=col, padx=15, pady=15)
            
            # Привязываем события наведения
            btn.bind("<Enter>", lambda e, t=tooltip: self.set_status_hover(t, True))
            btn.bind("<Leave>", lambda e: self.set_status_hover("", False))
            
            return btn

        # Кнопка очистки временных файлов
        create_tool_button(
            buttons_grid,
            "Очистить временные файлы",
            self.action_clear_temp,
            "Удаляет временные файлы Windows для освобождения места на диске",
            0, 0
        )

        # Кнопка отключения телеметрии
        create_tool_button(
            buttons_grid,
            "Отключить службы телеметрии",
            self.action_disable_telemetry,
            "Отключает сбор данных о вашей активности в Windows",
            0, 1
        )

        # Кнопка очистки DNS
        create_tool_button(
            buttons_grid,
            "Очистить DNS кэш",
            self.action_flush_dns,
            "Очищает кэш DNS для решения проблем с доступом к сайтам",
            1, 0
        )

        # Кнопка исправления обновлений
        create_tool_button(
            buttons_grid,
            "Исправить ошибки обновлений",
            self.action_fix_updates,
            "Восстанавливает службы Windows Update и очищает кэш обновлений",
            1, 1
        )

        # Кнопка управления индексацией
        self.indexing_btn_text = ctk.StringVar()
        self.update_indexing_button_text()

        self.indexing_btn = ctk.CTkButton(
            buttons_grid,
            textvariable=self.indexing_btn_text,
            command=self.action_toggle_indexing,
            width=250,
            height=60,
            font=ctk.CTkFont(size=14)
        )
        self.indexing_btn.grid(row=2, column=0, padx=15, pady=15)
        self.indexing_btn.bind("<Enter>", lambda e: self.set_status_hover(
            "Включает или отключает индексацию файлов для быстрого поиска", True))
        self.indexing_btn.bind("<Leave>", lambda e: self.set_status_hover("", False))

        # Кнопка скачивания Windows
        create_tool_button(
            buttons_grid,
            "Скачать Windows",
            self.action_win_download,
            "Открывает инструмент для скачивания официального ISO-образа Windows",
            2, 1
        )
        
        # Новая кнопка для установки обоев Bing
        self.bing_btn = create_tool_button(
            buttons_grid,
            "Установить обои Bing",
            self.action_set_bing_wallpaper,
            "Загружает и устанавливает на рабочий стол ежедневное фото от Bing",
            0, 2
        )
        
        self.remove_watermark_btn = create_tool_button(
            buttons_grid,
            "Удалить водяной знак сборки",
            self.action_remove_watermark,
            "Удаляет надписи о сборке и/или активации Windows",
            1, 2
        )
        
        create_tool_button(
            buttons_grid,
            "Проверить пинг",
            self.action_ping,
            "Проверяет доступность IP-адреса или домена и время ответа",
            2, 2
        )
        
        create_tool_button(
            buttons_grid,
            "Диспетчер устройств",
            lambda: self.action_cmd("devmgmt.msc"),
            "Открывает оснастку для управления оборудованием компьютера",
            3, 0
        )
        
        create_tool_button(
            buttons_grid,
            "Управление дисками",
            lambda: self.action_cmd("diskmgmt.msc"),
            "Открывает оснастку для управления разделами жестких дисков",
            3, 1
        )
        
        create_tool_button(
            buttons_grid,
            "Диспетчер задач",
            lambda: self.action_cmd("taskmgr"),
            "Открывает диспетчер задач для просмотра и управления процессами",
            3, 2
        )
    
    def action_cmd(self, cmd):
        """Открыть Диспетчер устройств"""
        try:
            subprocess.Popen(cmd, shell=True)
        except Exception as e:
            print(f"Ошибка: {e}")

    def action_set_bing_wallpaper(self):
        """Действие по установке обоев с Bing"""
        # Блокируем кнопку, чтобы не было множественных нажатий
        self.bing_btn.configure(state="disabled")
        self.status_manager.set_status("Загрузка и установка обоев Bing...", "orange", priority=1)
        # self.window.update()

        def set_wallpaper_thread():
            try:
                # Можно добавить выбор разрешения, но для простоты оставим UHD
                success, message = TweakerTools.set_bing_wallpaper(
                    resolution="UHD", 
                    mkt="ru-RU", 
                    index=0
                )
                
                self._bing_queue.put(("done", success, message))  # кладём результат в очередь
            except Exception as e:
                self._bing_queue.put(("error", False, f"Ошибка: {e}"))

        # Запускаем в отдельном потоке, чтобы не блокировать интерфейс
        threading.Thread(target=set_wallpaper_thread, daemon=True).start()
        self._poll_bing_queue()  # опрос очереди
    
    
    def _poll_bing_queue(self):
        """Опрос очереди установки обоев Bing в главном потоке."""
        try:
            status, success, message = self._bing_queue.get_nowait()
        except queue.Empty:
            # Очередь пуста — проверим снова через 100 мс
            self.window.after(100, self._poll_bing_queue)
            return

        # Выполняется в главном потоке — безопасное обновление интерфейса
        self.bing_btn.configure(state="normal")

        if status == "done" and success:
            self.status_manager.set_status(message, "green", priority=1, timeout=5000)
        elif status == "done":
            self.status_manager.set_status(message, "red", priority=2, timeout=5000)
        else:  # "error"
            self.status_manager.set_status(message, "red", priority=2, timeout=5000)
    
    
    def action_ping(self):
        """Открыть окно для проверки пинга"""
        ping_window = ctk.CTkToplevel(self.window)
        ping_window.after(200, lambda: ping_window.iconbitmap(resource_path('./resources/images/BestWinTweaker.ico')))
        ping_window.after(200, lambda: blur_window(ping_window))
        ping_window.title("Проверка пинга")
        ping_window.geometry("600x500")
        ping_window.resizable(False, False)

        # Центрируем окно
        ping_window.transient(self.window)
        ping_window.grab_set()
        
        # Основной контейнер
        main_frame = ctk.CTkFrame(ping_window)
        main_frame.pack(fill="both", expand=True, padx=20, pady=20)
        
        # Заголовок
        title_label = ctk.CTkLabel(
            main_frame,
            text="Проверка доступности узла",
            font=ctk.CTkFont(size=18, weight="bold")
        )
        title_label.pack(pady=(0, 15))
        
        # Поле для ввода IP
        input_frame = ctk.CTkFrame(main_frame, fg_color="transparent")
        input_frame.pack(fill="x", pady=(0, 10))
        
        ip_label = ctk.CTkLabel(
            input_frame,
            text="IP-адрес или домен:",
            font=ctk.CTkFont(size=14)
        )
        ip_label.pack(side="left", padx=(0, 10))
        
        ip_entry = ctk.CTkEntry(
            input_frame,
            placeholder_text="Например: 8.8.8.8 или google.com",
            width=300,
            font=ctk.CTkFont(size=14)
        )
        ip_entry.pack(side="left", fill="x", expand=True)
        ip_entry.insert(0, "8.8.8.8")
        
        # Кнопка запуска
        ping_button = ctk.CTkButton(
            main_frame,
            text="Проверить пинг",
            command=lambda: self._run_ping(ip_entry.get(), ping_button, output_text, result_label),
            width=200,
            height=40,
            font=ctk.CTkFont(size=14, weight="bold")
        )
        ping_button.pack(pady=10)
        
        # Разделитель
        separator = ctk.CTkFrame(main_frame, height=2, fg_color="gray")
        separator.pack(fill="x", pady=10)
        
        # Результат
        result_frame = ctk.CTkFrame(main_frame, fg_color="transparent")
        result_frame.pack(fill="both", expand=True)
        
        # Метка для краткого результата
        result_label = ctk.CTkLabel(
            result_frame,
            text="Введите IP-адрес и нажмите 'Проверить пинг'",
            font=ctk.CTkFont(size=14),
            text_color="gray"
        )
        result_label.pack(pady=(0, 5))
        
        # Текстовое поле для вывода пинга
        output_text = ctk.CTkTextbox(
            result_frame,
            font=ctk.CTkFont(size=12),
            height=250
        )
        output_text.pack(fill="both", expand=True)
        output_text.configure(state="disabled")
        
        # Фокус на поле ввода
        ip_entry.focus()
        ip_entry.select_range(0, 'end')
    
    def _run_ping(self, ip, ping_button, output_text, result_label):
        """Выполнить пинг в отдельном потоке"""
        if not ip or ip.strip() == "":
            result_label.configure(text="Введите IP-адрес или домен!", text_color="red")
            return

        # Блокируем кнопку и обновляем статус (в главном потоке)
        ping_button.configure(state="disabled", text="Проверка...")
        result_label.configure(text="Проверка доступности...", text_color="orange")

        # Очищаем вывод (в главном потоке)
        output_text.configure(state="normal")
        output_text.delete("1.0", "end")
        output_text.configure(state="disabled")

        def ping_thread():
            import subprocess
            import re
            import socket

            target = ip.strip()
            result_lines = []
            hostname = None
            is_reachable = False
            response_time = None

            try:
                # Попытка получить имя хоста
                try:
                    hostname = socket.gethostbyaddr(target)[0]
                except socket.herror:
                    try:
                        hostname = socket.gethostbyname(target)
                    except Exception:
                        hostname = None

                # Выполняем пинг
                cmd = f'ping -n 4 {target}'
                result = subprocess.run(
                    cmd,
                    shell=True,
                    capture_output=True,
                    text=True,
                    encoding='cp866',
                    timeout=10
                )

                output = result.stdout
                result_lines.append("=== РЕЗУЛЬТАТ ПИНГА ===")
                result_lines.append("")

                for line in output.split('\n'):
                    if line.strip():
                        result_lines.append(line)
                        time_match = re.search(r'время[=<](\d+)[мс]', line)
                        if time_match:
                            response_time = time_match.group(1)
                            is_reachable = True

                if is_reachable:
                    result_lines.insert(1, f"Узел: {hostname if hostname else target}")
                    result_lines.insert(2, f"Статус: ДОСТУПЕН")
                    result_lines.insert(3, f"Время ответа: ~{response_time} мс")
                    result_lines.insert(4, "")
                else:
                    result_lines.insert(1, f"Узел: {hostname if hostname else target}")
                    result_lines.insert(2, f"Статус: НЕ ДОСТУПЕН")
                    result_lines.insert(3, "")

            except subprocess.TimeoutExpired:
                result_lines.append("Превышено время ожидания ответа")
            except Exception as e:
                result_lines.append(f"Ошибка: {str(e)}")

            # Фоновый поток только кладёт результат в очередь
            self._ping_queue.put((
                result_lines,
                is_reachable,
                response_time,
                hostname if hostname else target,
            ))

        threading.Thread(target=ping_thread, daemon=True).start()

        # Опрос очереди запускается в главном потоке (потокобезопасно)
        self._poll_ping_queue(ping_button, output_text, result_label)


    def _poll_ping_queue(self, ping_button, output_text, result_label):
        """Опрос очереди пинга в главном потоке."""
        try:
            result_lines, is_reachable, response_time, host = self._ping_queue.get_nowait()
        except queue.Empty:
            # Очередь пуста — проверим снова через 100 мс
            self.window.after(100, lambda: self._poll_ping_queue(ping_button, output_text, result_label))
            return

        # Выполняется в главном потоке — безопасное обновление интерфейса
        output_text.configure(state="normal")
        output_text.delete("1.0", "end")
        output_text.insert("1.0", "\n".join(result_lines))
        output_text.configure(state="disabled")

        if is_reachable:
            host_info = f"Узел {host} доступен (время ответа: ~{response_time} мс)"
            result_label.configure(text=host_info, text_color="green")
        else:
            host_info = f"Узел {host} не доступен"
            result_label.configure(text=host_info, text_color="red")

        ping_button.configure(state="normal", text="Проверить пинг")
    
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
    
    def setup_about_tab(self):
        """Настройка вкладки О программе"""
        # Заголовок
        title_label = ctk.CTkLabel(
            self.about_tab,
            text="О программе",
            font=ctk.CTkFont(size=24, weight="bold")
        )
        title_label.pack(side="top", pady=(5, 5))
        
        # Контейнер для содержимого
        main_container = ctk.CTkFrame(self.about_tab)
        main_container.pack(fill="both", expand=True, padx=20, pady=20)
        
        # Центральный фрейм для логотипа
        logo_frame = ctk.CTkFrame(main_container, fg_color="transparent")
        logo_frame.pack(pady=0)

        try:
            logo_path = resource_path('./resources/images/BestWinTweaker.png')
            logo_img = PILImage.open(resource_path('./resources/images/BestWinTweaker.png'))
            desired_size = (256, 256)
            logo_img = logo_img.resize(desired_size, PILImage.Resampling.LANCZOS)
            logo_photo = ctk.CTkImage(light_image=logo_img, dark_image=logo_img, size=desired_size)
            logo_label = ctk.CTkLabel(logo_frame, image=logo_photo, text="")
            logo_label.image = logo_photo
            logo_label.pack()
        except Exception as e:
            print(f"Ошибка загрузки логотипа: {e}")

        ctk.CTkLabel(main_container, text="Ускорение ПК в пару кликов!", font=ctk.CTkFont(size=14)).pack()
        ctk.CTkLabel(main_container, text=f"BestWinTweaker, v. {VERSION}", font=ctk.CTkFont(size=14)).pack()
        GitHubLink = ctk.CTkLabel(main_container, text="VladislavBanitsky", cursor="hand2", font=ctk.CTkFont(size=14))
        GitHubLink.pack()
        GitHubLink.bind("<Button-1>", lambda e: callback("https://github.com/VladislavBanitsky/BestWinTweaker"))

    def setup_autostart_tab(self):
        """Настройка вкладки автозагрузки"""
        
        title_label = ctk.CTkLabel(
            self.autostart_tab,
            text="Управление автозагрузкой",
            font=ctk.CTkFont(size=24, weight="bold")
        )
        title_label.pack(pady=(5, 5))       

        # Контейнер со скроллом для списка программ
        self.autostart_container = ctk.CTkScrollableFrame(self.autostart_tab)
        self.autostart_container.pack(fill="both", expand=True, padx=20, pady=10)

        # Кнопки управления
        control_frame = ctk.CTkFrame(self.autostart_tab)
        control_frame.pack(fill="x", padx=20, pady=10)
        
        self.apply_autostart_btn = ctk.CTkButton(
            control_frame,
            text="Применить изменения",
            command=self.apply_autostart_changes,
            width=150,
            font=ctk.CTkFont(size=14, weight="bold")
        )
        self.apply_autostart_btn.pack(side="left", padx=5)
        
        self.refresh_autostart_btn = ctk.CTkButton(
            control_frame,
            text="Обновить",
            command=self.load_autostart_programs,
            width=100
        )
        self.refresh_autostart_btn.pack(side="left", padx=5)
        
        self.select_all_btn = ctk.CTkButton(
            control_frame,
            text="Выбрать все",
            command=self.select_all_autostart,
            width=120
        )
        self.select_all_btn.pack(side="left", padx=5)

        self.deselect_all_btn = ctk.CTkButton(
            control_frame,
            text="Снять все",
            command=self.deselect_all_autostart,
            width=120
        )
        self.deselect_all_btn.pack(side="left", padx=5)
        
        # Инициализация
        self.autostart_programs = []
        self.autostart_vars = {}
        self.load_autostart_programs()
        
    def load_autostart_programs(self):
        """Загружает программы автозагрузки в UI (с учетом StartupApproved)"""
        # Очищаем контейнер
        for widget in self.autostart_container.winfo_children():
            widget.destroy()

        self.status_manager.set_status("Загрузка программ автозагрузки...", "orange", priority=1)
        
        self.autostart_programs = []
        self.autostart_vars.clear()

        try:
            # Получаем полный список (реестр + папка + планировщик, с учетом StartupApproved)
            entries = self.autostart_manager.get_startup_entries()
            
            # Сохраняем для дальнейшего сравнения (снапшот)
            self.original_states = {f"{e.name}|{e.source}": e.enabled for e in entries}
            
            for entry in entries:
                # Формируем словарь для UI
                program = {
                    "display_name": entry.name,
                    "path": entry.path,
                    "source": entry.source,
                    "enabled": entry.enabled,
                    "type": "реестр" if entry.source.startswith("HK") else ("папка" if "Folder" in entry.source else "планировщик")
                }
                self.autostart_programs.append(program)

            if not self.autostart_programs:
                ctk.CTkLabel(self.autostart_container, text="Программы в автозагрузке не найдены", text_color="gray").pack(pady=50)
                self.status_manager.set_status("Программы не найдены", "gray", priority=0)
                return

            # Создаем UI для каждой программы
            for program in self.autostart_programs:
                program_frame = ctk.CTkFrame(self.autostart_container)
                program_frame.pack(fill="x", padx=10, pady=3)

                # Чекбокс
                var = tk.BooleanVar(value=program["enabled"])
                self.autostart_vars[f"{program['display_name']}|{program['source']}"] = var

                checkbox = ctk.CTkCheckBox(
                    program_frame,
                    text=program["display_name"],
                    variable=var,
                    font=ctk.CTkFont(size=13)
                )
                checkbox.pack(side="left", padx=10)

                # Статус
                status_text = "✅ Включена" if program["enabled"] else "❌ Отключена"
                status_color = "green" if program["enabled"] else "red"
                ctk.CTkLabel(program_frame, text=status_text, text_color=status_color, font=ctk.CTkFont(size=11, weight="bold")).pack(side="left", padx=10)

                # Тип
                ctk.CTkLabel(program_frame, text=program["type"], text_color="orange", font=ctk.CTkFont(size=11)).pack(side="left", padx=10)

                # Путь (сокращенный)
                path = program.get("path", "")
                if path:
                    short_path = path[:80] + "..." if len(path) > 80 else path
                    ctk.CTkLabel(program_frame, text=short_path, text_color="gray", font=ctk.CTkFont(size=9)).pack(side="right", padx=10)

            enabled_count = sum(1 for p in self.autostart_programs if p["enabled"])
            self.status_manager.set_status(f"Всего: {len(self.autostart_programs)} | Включено: {enabled_count}", "green", priority=1, timeout=3000)

        except Exception as e:
            self.status_manager.set_status(f"Ошибка загрузки: {e}", "red", priority=2, timeout=5000)
    
    def apply_autostart_changes(self):
        """Применяет изменения автозагрузки через StartupApproved"""
        self.status_manager.set_status("Применение изменений...", "orange", priority=1)
        self.window.update()

        changed_count = 0
        failed_count = 0

        for program in self.autostart_programs:
            key = f"{program['display_name']}|{program['source']}"
            
            # Получаем текущее состояние из чекбокса (чего хочет пользователь)
            desired_state = self.autostart_vars[key].get()
            
            # Получаем исходное состояние (что было при загрузке)
            original_state = self.original_states.get(key, False)

            # Если состояние не изменилось, пропускаем
            if desired_state == original_state:
                continue

            success = False
            if desired_state:
                # Пользователь хочет включить
                success = self.autostart_manager.enable_startup(
                    program["display_name"], 
                    program["source"], 
                    program["path"]
                )
            else:
                # Пользователь хочет отключить
                success = self.autostart_manager.disable_startup(
                    program["display_name"], 
                    program["source"], 
                    program["path"]
                )

            if success:
                changed_count += 1
                # Обновляем снапшот, чтобы следующее нажатие "Применить" не дублировало действие
                self.original_states[key] = desired_state
            else:
                failed_count += 1

        if changed_count > 0:
            self.status_manager.set_status(f"Успешно применено изменений: {changed_count}", "green", priority=1, timeout=3000)
        elif failed_count > 0:
            self.status_manager.set_status(f"Не удалось применить изменения", "red", priority=2, timeout=5000)
        else:
            self.status_manager.set_status("Изменений не было", "gray", priority=1, timeout=2000)

        # Перезагружаем список, чтобы обновить визуальные статусы
        self.load_autostart_programs()

    def get_program_key(self, program):
        """Получить уникальный ключ программы"""
        # Используем имя и путь для уникальности
        return f"{program['display_name']}_{program.get('path', '')}"
    
    def _update_autostart_row_status(self, program):
        """Обновляет метку статуса в существующей строке без пересоздания."""
        key = self.get_program_key(program)
        row = self._autostart_rows.get(key)
        if not row:
            return
        status_label = row["status_label"]
        if program["enabled"]:
            status_label.configure(text="✅ Включена", text_color="green")
        else:
            status_label.configure(text="❌ Отключена", text_color="red")
    
    def select_all_autostart(self):
        """Выбрать все программы"""
        for var in self.autostart_vars.values():
            var.set(True)

    def deselect_all_autostart(self):
        """Снять все программы"""
        for var in self.autostart_vars.values():
            var.set(False)

    def update_indexing_button_text(self):
        """Обновить текст кнопки индексации"""
        if TweakerTools.is_indexing_enabled():
            self.indexing_btn_text.set("Отключить индексацию дисков")
        else:
            self.indexing_btn_text.set("Включить индексацию дисков")

    def action_clear_temp(self):
        """Очистка временных файлов"""
        self.status_manager.set_status("Очистка временных файлов...", "orange", priority=1)
        self.window.update()

        deleted, error = TweakerTools.clear_temp()

        if error:
            self.status_manager.set_status(f"Ошибка: {error}", "red", priority=2, timeout=5000)
            messagebox.showerror("Ошибка", f"Не удалось очистить временные файлы:\n{error}")
        else:
            self.status_manager.set_status(f"Очищено {deleted} файлов", "green", priority=1, timeout=3000)

    def action_disable_telemetry(self):
        """Отключение телеметрии"""
        self.status_manager.set_status("Отключение служб телеметрии...", "orange", priority=1)
        self.window.update()

        disabled, errors = TweakerTools.disable_telemetry_services()

        if errors:
            self.status_manager.set_status(f"Отключено {disabled} из {disabled + len(errors)} служб", "orange", priority=1, timeout=5000)
            messagebox.showwarning("Предупреждение",
                                   f"Отключено {disabled} служб.\nНе удалось отключить: {', '.join(errors)}")
        else:
            self.status_manager.set_status(f"Отключено {disabled} служб телеметрии", "green", priority=1, timeout=3000)

    def action_flush_dns(self):
        """Очистка DNS"""
        self.status_manager.set_status("Очистка DNS кэша...", "orange", priority=1)
        self.window.update()

        success, error = TweakerTools.flush_dns()

        if success:
            self.status_manager.set_status("DNS кэш очищен", "green", priority=1, timeout=3000)
        else:
            self.status_manager.set_status("Ошибка очистки DNS", "red", priority=2, timeout=5000)
            messagebox.showerror("Ошибка", f"Не удалось очистить DNS кэш:\n{error}")

    def action_fix_updates(self):
        """Исправление обновлений"""
        self.status_manager.set_status("Исправление ошибок обновлений...", "orange", priority=1)
        self.window.update()

        success, error = TweakerTools.fix_updates()

        if success:
            self.status_manager.set_status("Запущена проверка Центр обновлений Windows", "green", priority=1, timeout=3000)
        else:
            self.status_manager.set_status("Ошибка при исправлении", "red", priority=2, timeout=5000)
            messagebox.showerror("Ошибка", f"Не удалось исправить ошибки обновлений:\n{error}")

    def action_toggle_indexing(self):
        """Переключение индексации"""
        if TweakerTools.is_indexing_enabled():
            self.status_manager.set_status("Отключение индексации...", "orange", priority=1)
            self.window.update()
            TweakerTools.disable_indexing()
            self.status_manager.set_status("Индексация дисков отключена", "green", priority=1, timeout=3000)
        else:
            self.status_manager.set_status("Включение индексации...", "orange", priority=1)
            self.window.update()
            TweakerTools.enable_indexing()
            self.status_manager.set_status("Индексация дисков включена", "green", priority=1, timeout=3000)

        self.update_indexing_button_text()

    def action_win_download(self):
        """Скачать ISO Windows"""
        start_download()
    
    def action_remove_watermark(self):
        """Удаление водяного знака сборки Windows"""
        # Подтверждение действия
        if not messagebox.askyesno(
            "Подтверждение", 
            "Эта операция удалит водяной знак сборки Windows на рабочем столе.\n\n"
            "Проводник будет перезапущен для применения изменений.\n\n"
            "Продолжить?"
        ):
            return
        
        self.status_manager.set_status("Удаление водяного знака сборки...", "orange", priority=1)
        self.remove_watermark_btn.configure(state="disabled")
        
        def remove_thread():
            try:
                success, error = TweakerTools.remove_watermark()
                self._watermark_queue.put(("done", success, error))  # кладём в очередь
            except Exception as e:
                self._watermark_queue.put(("error", False, str(e))) 
        
        threading.Thread(target=remove_thread, daemon=True).start()
        self._poll_watermark_queue()  # опрашиваем очередь
    
    def _poll_watermark_queue(self):
        """Опрос очереди удаления водяного знака в главном потоке."""
        try:
            status, success, error = self._watermark_queue.get_nowait()
        except queue.Empty:
            # Очередь пуста — проверим снова через 100 мс
            self.window.after(100, self._poll_watermark_queue)
            return

        # Выполняется в главном потоке — безопасное обновление интерфейса
        self.remove_watermark_btn.configure(state="normal")

        if status == "done" and success:
            self.status_manager.set_status(
                "✓ Водяной знак удален! Проводник перезапущен.",
                "green",
                priority=1,
                timeout=3000
            )
        else:
            error_text = error if error else "Неизвестная ошибка"
            self.status_manager.set_status(
                f"✗ Ошибка: {error_text}",
                "red",
                priority=2,
                timeout=5000
            )
            messagebox.showerror(
                "Ошибка",
                f"Не удалось удалить водяной знак:\n{error_text}\n\n"
                "Попробуйте запустить программу от имени администратора."
            )
    
    def create_header(self):
        header = ctk.CTkFrame(self.main_container, height=40)
        header.pack(fill="x", padx=10, pady=(10, 5))
        header.pack_propagate(False)

        title = ctk.CTkLabel(header, text="BestWinTweaker",
                             font=ctk.CTkFont(size=24, weight="bold"))
        title.pack(side="left", padx=20)

        # Фрейм для переключателя темы
        theme_frame = ctk.CTkFrame(header, fg_color="transparent")
        theme_frame.pack(side="right", padx=20)

        # Переключатель
        self.theme_switch = ctk.CTkSwitch(
            theme_frame,
            text="Светло",
            command=self.toggle_theme,
            width=40,
            height=20,
            switch_width=40,
            switch_height=20
        )
        self.theme_switch.pack(side="left", padx=5)
        
        # Устанавливаем состояние переключателя в соответствии с сохраненной темой
        current_theme = ctk.get_appearance_mode()
        if current_theme == "Dark":
            self.theme_switch.deselect()
            self.theme_switch.configure(text="Темно")
        else:
            self.theme_switch.select()
            self.theme_switch.configure(text="Светло")

        sys_info = ctk.CTkLabel(header,
                                text=f"{platform.system()} {platform.release()} | {platform.machine()}",
                                font=ctk.CTkFont(size=16))
        sys_info.pack(side="right", padx=20)

    def toggle_theme(self):
        current_theme = ctk.get_appearance_mode()
        
        if current_theme == "Dark":
            new_theme = "Light"
            ctk.set_appearance_mode("Light")
            self.theme_switch.configure(text="Светло")
            self.theme_switch.select()
        else:
            new_theme = "Dark"
            ctk.set_appearance_mode("Dark")
            self.theme_switch.configure(text="Темно")
            self.theme_switch.deselect()
            self.transparent_color = '#1a1a1a'
        
        # Сохраняем тему
        self.config_manager.set_theme(new_theme)
        
        # Очищаем кеш иконок для перезагрузки
        self._copy_icon_cache = None
        self._gpu_copy_btns.clear()
        
        # Перерисовываем таблицу процессов с новыми цветами
        if hasattr(self, "processes_data") and self.processes_data:
            self.filter_processes()
    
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

    def create_footer(self):
        footer = ctk.CTkFrame(self.main_container, height=30)
        footer.pack(fill="x", padx=10, pady=(5, 10))
        footer.pack_propagate(False)

        self.time_label = ctk.CTkLabel(footer, text="", font=ctk.CTkFont(size=14))
        self.time_label.pack(side="right", padx=20)

        # Статус операций
        self.status_label = ctk.CTkLabel(
            footer,
            text="Готов",
            font=ctk.CTkFont(size=12),
            text_color="gray"
        )
        self.status_label.pack(side="left", padx=20)
        self.status_manager = StatusManager(self.status_label)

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
                    import concurrent.futures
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
                    import time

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
    
    def setup_processes_tab(self):
        self.processes_manager = ProcessesManager()
        self.processes_data = []
        self.process_widgets = {}          # pid -> {'row':..., 'labels':..., 'data':...}
        self.process_sort_column = 'cpu_percent'
        self.process_sort_reverse = True
        self._processes_updating = False       # полное обновление
        self._processes_fast_updating = False  # быстрое обновление
        self._selected_process_pid = None
        self._search_after_id = None
        self._processes_refresh_job = None
        self._initial_load_done = False
        self._processes_last_full_ts = 0  # 0 → сразу «устарело»

        # ---------- Верхняя панель ----------
        title_label = ctk.CTkLabel(
            self.processes_tab,
            text="Управление процессами",
            font=ctk.CTkFont(size=24, weight="bold")
        )
        title_label.pack(pady=(5, 5))
        
        top_frame = ctk.CTkFrame(self.processes_tab)
        top_frame.pack(fill="x", padx=5, pady=(0, 5))
        btn_frame = ctk.CTkFrame(top_frame, fg_color="transparent")
        btn_frame.pack(side="right")

        # «Обновить» — ПОЛНОЕ обновление (пересобрать список процессов)
        self.refresh_processes_btn = ctk.CTkButton(
            btn_frame,
            text="Обновить список",
            command=self.load_processes_full,
            width=140,
            height=30,
        )
        self.refresh_processes_btn.pack(side="left", padx=10)

        # Чекбокс автообновления (только быстрые метрики)
        self.auto_refresh_var = tk.BooleanVar(value=False)
        self.auto_refresh_check = ctk.CTkCheckBox(
            btn_frame,
            text="Автообновление",
            variable=self.auto_refresh_var,
            command=self.toggle_auto_refresh
        )
        self.auto_refresh_check.pack(side="left", padx=5)

        # ---------- Поиск ----------
        self.process_search_var = tk.StringVar()
        self.process_search_var.trace_add('write', self._on_process_search_changed)
               
        self.process_search_entry = ctk.CTkEntry(
            top_frame,
            textvariable=self.process_search_var,
            width=300,
            height=30
        )
        self.process_search_entry.pack(side="left", padx=5, pady=5)

        ctk.CTkButton(
            top_frame,
            text="✕",
            command=lambda: self.process_search_var.set(""),
            width=30,
            height=30,
            fg_color="transparent",
            hover_color="#3a3a5a"
        ).pack(side="left", padx=2)

        # ---------- Заголовки + панель действий + список ----------
        self.create_process_actions(top_frame)
        self.create_processes_header(self.processes_tab)
                
        self.processes_container = ctk.CTkScrollableFrame(self.processes_tab, height=400)
        self.processes_container.pack(fill="both", expand=True, padx=5, pady=5)

        # ---------- Первичная загрузка + автообновление ----------
        self.load_processes_full()
        self.start_processes_auto_refresh()
    
    def _safe_after(self, delay, func, *args):
        """Безопасный вызов window.after — игнорирует вызов, если окно закрыто."""
        if not self.running:
            return None
        try:
            if not self.window.winfo_exists():
                return None
            return self.window.after(delay, func, *args)
        except (RuntimeError, tk.TclError):
            # Окно уже уничтожено — молча выходим
            return None
    
    def load_processes_full(self):
        """Полное обновление списка процессов: добавляет/удаляет строки,
        читает exe, username, cmdline и т.п.
        Вызывается ТОЛЬКО по кнопке или при первом входе.
        """
        if self._processes_updating:
            return

        self._processes_updating = True
        self.refresh_processes_btn.configure(state="disabled", text="Обновление...")

        def worker():
            try:
                processes = self.processes_manager.get_processes()
                self._safe_after(0, self._apply_full_processes, processes)
            except Exception as e:
                print(f"Full load error: {e}")
                self._safe_after(0, self._processes_load_error, str(e))

        threading.Thread(target=worker, daemon=True).start()
    
    def _apply_full_processes(self, processes):
        """Пересобирает данные и синхронизирует UI: создаёт/удаляет строки."""
        try:
            self.processes_data = processes
            self._initial_load_done = True

            filtered = self.get_filtered_processes()
            sorted_processes = self.sort_processes_list(filtered)
            visible = sorted_processes[:200]
            visible_pids = {p['pid'] for p in visible}

            # Удаляем исчезнувшие
            for pid in list(self.process_widgets.keys()):
                if pid not in visible_pids:
                    self._destroy_process_row(pid)

            # Создаём/обновляем
            for process in visible:
                pid = process['pid']
                if pid in self.process_widgets:
                    self._update_process_row(process)
                else:
                    self._create_process_row(process)

            self._reorder_process_rows(visible)
            self._processes_last_full_ts = time.time()

        except Exception as e:
            print(f"Error applying full processes: {e}")
        finally:
            self.refresh_processes_btn.configure(state="normal", text="Обновить список")
            self._processes_updating = False
    
    def load_processes_fast(self):
        """Быстрое обновление ТОЛЬКО метрик (cpu, ram, disk, status).
        Ничего не создаёт и не удаляет — только configure() у существующих меток.
        """
        if self._processes_fast_updating or self._processes_updating:
            return
        if not self._initial_load_done or not self.process_widgets:
            return

        self._processes_fast_updating = True

        def worker():
            try:
                metrics = self.processes_manager.get_processes_fast()
                self._safe_after(0, self._apply_fast_processes, metrics)
            except Exception as e:
                print(f"Fast load error: {e}")
                self._safe_after(0, self._fast_update_done)

        threading.Thread(target=worker, daemon=True).start()


    def _apply_fast_processes(self, metrics):
        """Применяет быстрые метрики к существующим строкам."""
        try:
            # Обновляем self.processes_data — чтобы детали/сортировка были актуальны
            for proc in self.processes_data:
                pid = proc['pid']
                m = metrics.get(pid)
                if m:
                    proc.update(m)

            # Обновляем только те строки, что есть в UI
            for pid, entry in self.process_widgets.items():
                proc = entry['data']
                m = metrics.get(pid)
                if m:
                    proc.update(m)
                    self._update_process_row(proc)

        except Exception as e:
            print(f"Error applying fast processes: {e}")
        finally:
            self._fast_update_done()


    def _fast_update_done(self):
        self._processes_fast_updating = False
    
    def create_processes_header(self, parent):
        """Создание заголовков таблицы процессов"""
        header_frame = ctk.CTkFrame(parent, height=35)
        header_frame.pack(fill="x", padx=5, pady=(0, 2))
        header_frame.pack_propagate(False)
        
        # Настраиваем колонки
        columns = [
            ("PID", 60, 'pid'),
            ("Имя процесса", 200, 'name'),
            ("CPU %", 80, 'cpu_percent'),
            ("Память %", 80, 'memory_percent'),
            ("Память МБ", 90, 'memory_mb'),
            ("Диск чтение", 100, 'disk_read'),
            ("Диск запись", 100, 'disk_write'),
            ("Сеть", 70, 'net_connections'),
            ("GPU %", 70, 'gpu_usage'),
            ("Статус", 80, 'status'),
        ]
        
        self.process_columns = columns
        
        for col_name, width, sort_key in columns:
            # Создаем кнопку для сортировки
            btn = ctk.CTkButton(
                header_frame,
                text=col_name,
                width=width,
                height=30,
                font=ctk.CTkFont(size=11, weight="bold"),
                anchor="w",
                command=lambda k=sort_key: self.sort_processes(k)
            )
            btn.pack(side="left", padx=1)
    
    def create_process_actions(self, actions_frame):
        """Создание панели действий с процессом"""       
        # Кнопки действий
        btn_frame = ctk.CTkFrame(actions_frame, fg_color="transparent")
        btn_frame.pack(side="right", padx=5)
        
        # Кнопка "Детали"
        self.details_btn = ctk.CTkButton(
            btn_frame,
            text="Детали",
            command=self.show_process_details,
            width=80,
            height=30,
            state="disabled"
        )
        self.details_btn.pack(side="left", padx=5)
        
        # Кнопка "Приостановить"
        self.suspend_btn = ctk.CTkButton(
            btn_frame,
            text="Пауза",
            command=self.suspend_selected_process,
            width=80,
            height=30,
            state="disabled",
            fg_color="orange",
            hover_color="darkorange"
        )
        self.suspend_btn.pack(side="left", padx=10)
        
        # Кнопка "Завершить"
        self.kill_btn = ctk.CTkButton(
            btn_frame,
            text="Завершить",
            command=self.kill_selected_process,
            width=90,
            height=30,
            state="disabled",
            fg_color="red",
            hover_color="darkred"
        )
        self.kill_btn.pack(side="left", padx=5)
    
    def load_processes(self):
        """Асинхронная загрузка списка процессов"""
        if self._processes_updating:
            return

        self._processes_updating = True
        self.refresh_processes_btn.configure(state="disabled")

        def load_in_thread():
            try:
                processes = self.processes_manager.get_processes()
                self._safe_after(0, self._update_processes_ui, processes)
            except Exception as e:
                print(f"Error loading processes: {e}")
                self._safe_after(0, self._processes_load_error, str(e))

        threading.Thread(target=load_in_thread, daemon=True).start()
    
    def _update_processes_ui(self, processes):
        """Обновление UI: обновляем существующие строки вместо пересоздания."""
        try:
            self.processes_data = processes

            # --- Фильтр + сортировка ---
            filtered = self.get_filtered_processes()
            sorted_processes = self.sort_processes_list(filtered)
            visible = sorted_processes[:200]
            visible_pids = {p['pid'] for p in visible}

            # --- Удаляем исчезнувшие строки ---
            for pid in list(self.process_widgets.keys()):
                if pid not in visible_pids:
                    self._destroy_process_row(pid)

            # --- Обновляем существующие / создаём новые ---
            for process in visible:
                pid = process['pid']
                if pid in self.process_widgets:
                    self._update_process_row(process)
                else:
                    self._create_process_row(process)

            # --- Порядок строк в контейнере (переупаковка) ---
            # pack() сам переупорядочит, если мы вызываем pack_forget + pack заново,
            # но это дорого. Проще: если сортировка изменилась — оставляем как есть.
            # Для корректного порядка при изменении сортировки — перепакуем.
            self._reorder_process_rows(visible)

            self.refresh_processes_btn.configure(state="normal")
        except Exception as e:
            print(f"Error updating processes UI: {e}")
        finally:
            self._processes_updating = False
    
    def _create_process_row(self, process):
        """Создаёт строку процесса и сохраняет ссылки на все её метки."""
        pid = process['pid']

        row_frame = ctk.CTkFrame(
            self.processes_container,
            height=32,
            fg_color=PROC_COLORS["row_bg"],
            corner_radius=4,
        )
        row_frame.pack(fill="x", padx=2, pady=1)
        row_frame.pack_propagate(False)

        row_frame.bind("<Button-1>", lambda e, p=pid: self.select_process(p))
        row_frame.bind("<Enter>", lambda e, w=row_frame, p=pid: self._on_row_hover(w, p, True))
        row_frame.bind("<Leave>", lambda e, w=row_frame, p=pid: self._on_row_hover(w, p, False))

        # Колонки: (ширина, ключ для обновления)
        columns = [
            ("pid",             60),
            ("name",            200),
            ("cpu_percent",     80),
            ("memory_percent",  80),
            ("memory_mb",       90),
            ("disk_read",       100),
            ("disk_write",      100),
            ("net_connections", 70),
            ("gpu_usage",       70),
            ("status",          80),
        ]

        labels = {}
        for key, width in columns:
            lbl = ctk.CTkLabel(
                row_frame,
                text="",
                width=width,
                anchor="w",
                font=ctk.CTkFont(size=11),
            )
            lbl.pack(side="left", padx=1)
            lbl.bind("<Button-1>", lambda e, p=pid: self.select_process(p))
            labels[key] = lbl

        self.process_widgets[pid] = {
            'row': row_frame,
            'labels': labels,
            'data': process,
        }
        self._update_process_row(process)
        return self.process_widgets[pid]
    
    def _destroy_process_row(self, pid):
        """Удаляет строку процесса из UI."""
        entry = self.process_widgets.pop(pid, None)
        if entry:
            entry['row'].destroy()


    def _reorder_process_rows(self, visible):
        """Переставляет строки в контейнере в порядке visible.

        Вызывается только если порядок действительно изменился.
        """
        if not visible:
            return

        # Запоминаем текущий порядок
        current_pids = [p['pid'] for p in visible if p['pid'] in self.process_widgets]
        existing_order = []
        for child in self.processes_container.winfo_children():
            for pid, entry in self.process_widgets.items():
                if entry['row'] is child:
                    existing_order.append(pid)
                    break

        if existing_order == current_pids:
            return  # порядок не изменился — ничего не делаем

        # Иначе — перепаковываем
        for pid in current_pids:
            entry = self.process_widgets.get(pid)
            if entry:
                entry['row'].pack_forget()
        for pid in current_pids:
            entry = self.process_widgets.get(pid)
            if entry:
                entry['row'].pack(fill="x", padx=2, pady=1)
    
    def _update_process_row(self, process):
        """Обновляет существующую строку процесса — БЕЗ пересоздания виджетов."""
        pid = process['pid']
        entry = self.process_widgets.get(pid)
        if not entry:
            return

        entry['data'] = process
        labels = entry['labels']

        # --- Статус ---
        status_map = {
            'running':  (PROC_COLORS["status_running"],  "Работает"),
            'sleeping': (PROC_COLORS["status_sleep"],    "Спит"),
            'stopped':  (PROC_COLORS["status_stopped"],  "Остановлен"),
            'zombie':   (PROC_COLORS["status_zombie"],   "Зомби"),
        }
        status_color, status_text = status_map.get(
            process.get('status', 'unknown'),
            (PROC_COLORS["status_sleep"], str(process.get('status', ''))[:10])
        )

        # --- Значения ---
        cpu = process.get('cpu_percent', 0.0) / self._cpu_count
        mem_pct = process.get('memory_percent', 0.0)
        mem_mb = process.get('memory_mb', 0.0)

        disk_read = process.get('disk_read', 0) / (1024 * 1024)
        disk_write = process.get('disk_write', 0) / (1024 * 1024)

        gpu = process.get('gpu_usage', 0.0)
        net = process.get('net_connections', 0)

        # --- Обновляем текст и цвет ---
        labels['pid'].configure(text=str(pid), text_color=PROC_COLORS["text_pid"])
        labels['name'].configure(
            text=(process.get('name', '') or '')[:25],
            text_color=PROC_COLORS["text_default"]
        )
        labels['cpu_percent'].configure(
            text=f"{cpu:.1f}",
            text_color=self._get_load_color(cpu)
        )
        labels['memory_percent'].configure(
            text=f"{mem_pct:.1f}",
            text_color=self._get_load_color(mem_pct)
        )
        labels['memory_mb'].configure(
            text=f"{mem_mb:.0f}",
            text_color=PROC_COLORS["text_mem"]
        )
        labels['disk_read'].configure(
            text=f"{disk_read:.1f} МБ" if disk_read > 0 else "0",
            text_color=PROC_COLORS["text_disk_read"]
        )
        labels['disk_write'].configure(
            text=f"{disk_write:.1f} МБ" if disk_write > 0 else "0",
            text_color=PROC_COLORS["text_disk_write"]
        )
        labels['net_connections'].configure(
            text=str(net),
            text_color=PROC_COLORS["text_net"]
        )
        labels['gpu_usage'].configure(
            text=f"{gpu:.1f}" if gpu > 0 else "0",
            text_color=PROC_COLORS["text_gpu"]
        )
        labels['status'].configure(
            text=status_text,
            text_color=status_color
        )
    
    def _on_row_hover(self, widget, pid, entering):
        if pid == self._selected_process_pid:
            return
        widget.configure(
            fg_color=PROC_COLORS["row_hover"] if entering else PROC_COLORS["row_bg"]
        )
    
    def _get_load_color(self, percent):
        if percent >= 80:
            return PROC_COLORS["load_crit"]
        elif percent >= 50:
            return PROC_COLORS["load_high"]
        elif percent >= 20:
            return PROC_COLORS["load_mid"]
        else:
            return PROC_COLORS["load_low"]
    
    def _processes_load_error(self, error):
        """Обработка ошибки загрузки процессов"""
        self.status_manager.set_status(f"Ошибка: {error}", "red", priority=2, timeout=5000)
        self.refresh_processes_btn.configure(state="normal")
        self._processes_updating = False
    
    def get_filtered_processes(self):
        search_text = self.process_search_var.get().lower().strip()
        show_system_var = getattr(self, 'show_system_var', None)
        show_system = show_system_var.get() if show_system_var else False

        filtered = []
        for p in self.processes_data:
            name = p.get('name', '')

            # is_always_hidden больше не нужен — их уже нет в processes_data
            if not show_system and ProcessesManager.is_system(name):
                continue

            if not search_text:
                filtered.append(p)
                continue

            if (search_text in name.lower()
                    or search_text in str(p['pid'])
                    or search_text in p.get('exe', '').lower()):
                filtered.append(p)

        return filtered
    
    def sort_processes(self, column):
        """Сортировка процессов по колонке"""
        if self.process_sort_column == column:
            self.process_sort_reverse = not self.process_sort_reverse
        else:
            self.process_sort_column = column
            self.process_sort_reverse = True
        
        self.filter_processes()
    
    def sort_processes_list(self, processes):
        """Сортировка списка процессов"""
        try:
            return sorted(
                processes,
                key=lambda x: x.get(self.process_sort_column, 0),
                reverse=self.process_sort_reverse
            )
        except Exception:
            return processes
    
    def _on_process_search_changed(self, *args):
        """Дебаунс поиска: не фильтруем на каждый ввод символа."""
        if self._search_after_id is not None:
            try:
                self.window.after_cancel(self._search_after_id)
            except Exception:
                pass
        self._search_after_id = self.window.after(300, self.filter_processes)


    def filter_processes(self):
        """Поиск — перерисовка из уже имеющихся данных (без сети и без psutil).
        Список процессов берём из self.processes_data — он актуален.
        """
        self._search_after_id = None
        if not self.processes_data:
            return

        filtered = self.get_filtered_processes()
        sorted_processes = self.sort_processes_list(filtered)
        visible = sorted_processes[:200]
        visible_pids = {p['pid'] for p in visible}

        for pid in list(self.process_widgets.keys()):
            if pid not in visible_pids:
                self._destroy_process_row(pid)

        for process in visible:
            pid = process['pid']
            if pid in self.process_widgets:
                self._update_process_row(process)
            else:
                self._create_process_row(process)

        self._reorder_process_rows(visible)
    
    def select_process(self, pid):
        """Выбор процесса в таблице."""
        self._selected_process_pid = pid

        for p, entry in self.process_widgets.items():
            row = entry['row']
            if p == pid:
                row.configure(fg_color=PROC_COLORS["row_selected"])
            else:
                row.configure(fg_color=PROC_COLORS["row_bg"])

        process = next((p for p in self.processes_data if p['pid'] == pid), None)
        if process:
            self.status_manager.set_status(f"Выбран: {process['name']} (PID: {pid})", "green", priority=1, timeout=3000)
            self.details_btn.configure(state="normal")
            self.kill_btn.configure(state="normal")
            self.suspend_btn.configure(
                text="Продолжить" if process.get('status') == 'stopped' else "Пауза",
                state="normal"
            )
    
    def show_process_details(self):
        """Показать детали выбранного процесса"""
        if not self._selected_process_pid:
            return
        
        pid = self._selected_process_pid
        details = self.processes_manager.get_process_details(pid)
        
        if not details:
            messagebox.showerror("Ошибка", "Не удалось получить информацию о процессе")
            return
        
        # Создаем окно с деталями
        details_window = ctk.CTkToplevel(self.window)
        details_window.title(f"Детали процесса: {details['name']}")
        details_window.geometry("700x600")
        details_window.transient(self.window)
        details_window.grab_set()
        
        # Основной контейнер
        main_frame = ctk.CTkFrame(details_window)
        main_frame.pack(fill="both", expand=True, padx=20, pady=20)
        
        # Заголовок
        ctk.CTkLabel(
            main_frame,
            text=f"📋 {details['name']}",
            font=ctk.CTkFont(size=20, weight="bold")
        ).pack(anchor="w", pady=(0, 15))
        
        # Информация в виде сетки
        info_frame = ctk.CTkFrame(main_frame)
        info_frame.pack(fill="x", pady=10)
        
        info_items = [
            ("PID", str(details['pid'])),
            ("Имя", details['name']),
            ("Путь", details['exe'] or "Недоступно"),
            ("Пользователь", details['username'] or "Недоступно"),
            ("Статус", details['status']),
            ("CPU", f"{details['cpu_percent']:.1f}%"),
            ("Память", f"{details['memory_mb']:.1f} MB ({details['memory_percent']:.1f}%)"),
            ("Потоков", str(details['num_threads'])),
        ]
        
        for i, (label, value) in enumerate(info_items):
            row = i // 2
            col = i % 2
            
            item_frame = ctk.CTkFrame(info_frame, fg_color="transparent")
            item_frame.grid(row=row, column=col, sticky="w", padx=10, pady=5)
            
            ctk.CTkLabel(
                item_frame,
                text=f"{label}:",
                font=ctk.CTkFont(size=12, weight="bold"),
                width=100,
                anchor="w"
            ).pack(side="left")
            
            ctk.CTkLabel(
                item_frame,
                text=value,
                font=ctk.CTkFont(size=12),
                anchor="w"
            ).pack(side="left", padx=5)
        
        # Командная строка
        cmd_frame = ctk.CTkFrame(main_frame)
        cmd_frame.pack(fill="x", pady=10)
        
        ctk.CTkLabel(
            cmd_frame,
            text="Командная строка:",
            font=ctk.CTkFont(size=12, weight="bold")
        ).pack(anchor="w", padx=10, pady=(10, 5))
        
        cmd_text = ctk.CTkTextbox(cmd_frame, height=60, font=ctk.CTkFont(size=11))
        cmd_text.pack(fill="x", padx=10, pady=(0, 10))
        cmd_text.insert("1.0", details['cmdline'] or "Недоступно")
        cmd_text.configure(state="disabled")
        
        # Сетевые соединения
        if details['connections']:
            conn_frame = ctk.CTkFrame(main_frame)
            conn_frame.pack(fill="both", expand=True, pady=10)
            
            ctk.CTkLabel(
                conn_frame,
                text=f"Сетевые соединения ({len(details['connections'])}):",
                font=ctk.CTkFont(size=12, weight="bold")
            ).pack(anchor="w", padx=10, pady=(10, 5))
            
            conn_scroll = ctk.CTkScrollableFrame(conn_frame, height=150)
            conn_scroll.pack(fill="both", expand=True, padx=10, pady=(0, 10))
            
            for conn in details['connections']:
                conn_row = ctk.CTkFrame(conn_scroll)
                conn_row.pack(fill="x", pady=1)
                
                ctk.CTkLabel(
                    conn_row,
                    text=f"{conn['laddr']} → {conn['raddr']} [{conn['status']}]",
                    font=ctk.CTkFont(size=11)
                ).pack(anchor="w", padx=5)
        
        # Кнопка закрытия
        ctk.CTkButton(
            main_frame,
            text="Закрыть",
            command=details_window.destroy,
            width=100
        ).pack(pady=10)
    
    def kill_selected_process(self):
        if not self._selected_process_pid:
            return

        process = next((p for p in self.processes_data
                        if p['pid'] == self._selected_process_pid), None)
        if not process:
            return

        if not messagebox.askyesno(
            "Подтверждение",
            f"Завершить процесс '{process['name']}' (PID: {process['pid']})?\n\n"
            "Это может привести к потере несохранённых данных."
        ):
            return

        success = self.processes_manager.kill_process(self._selected_process_pid, force=True)
        if success:
            self.status_manager.set_status(
                f"Процесс '{process['name']}' завершён", "green", priority=1, timeout=3000
            )
            self._selected_process_pid = None
            self.status_manager.set_status("Процесс не выбран", "gray", priority=1, timeout=3000)
            self.details_btn.configure(state="disabled")
            self.suspend_btn.configure(state="disabled")
            self.kill_btn.configure(state="disabled")

            # После kill — пересобираем список (процесс исчез)
            self.load_processes_full()
        else:
            self.status_manager.set_status(
                "Не удалось завершить процесс", "red", priority=2, timeout=3000
            )
            messagebox.showerror("Ошибка", "Не удалось завершить процесс.\n"
                                            "Возможно, требуются права администратора.")
    
    def suspend_selected_process(self):
        """Приостановить/возобновить выбранный процесс"""
        if not self._selected_process_pid:
            return
        
        process = next((p for p in self.processes_data if p['pid'] == self._selected_process_pid), None)
        if not process:
            return
        
        if process['status'] == 'stopped':
            # Возобновляем
            success = self.processes_manager.resume_process(self._selected_process_pid)
            action = "возобновлен"
        else:
            # Приостанавливаем
            success = self.processes_manager.suspend_process(self._selected_process_pid)
            action = "приостановлен"
        
        if success:
            self.status_manager.set_status(
                f"Процесс '{process['name']}' {action}",
                "green",
                priority=1,
                timeout=3000
            )
            self.load_processes()
        else:
            self.status_manager.set_status(
                f"Не удалось изменить состояние процесса",
                "red",
                priority=2,
                timeout=3000
            )
    
    def toggle_auto_refresh(self):
        if self.auto_refresh_var.get():
            self.start_processes_auto_refresh()
        else:
            self.stop_processes_auto_refresh()


    def start_processes_auto_refresh(self):
        """Автообновление теперь вызывает load_processes_fast()."""
        self.stop_processes_auto_refresh()

        def loop():
            if not self.running:
                return
            try:
                current_tab = self.tabview.get()
            except Exception:
                current_tab = None

            if (self.auto_refresh_var.get()
                    and current_tab == "Процессы"
                    and self._initial_load_done):
                self.load_processes_fast()

            # Раз в 2.5 сек — быстрое обновление цифр
            self._processes_refresh_job = self.window.after(2500, loop)

        self._processes_refresh_job = self.window.after(2500, loop)


    def stop_processes_auto_refresh(self):
        if self._processes_refresh_job is not None:
            try:
                self.window.after_cancel(self._processes_refresh_job)
            except Exception:
                pass
            self._processes_refresh_job = None
    
    def update_time_info(self):
        try:
            current_time_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            self.time_label.configure(text=f"{current_time_str}")
        except Exception as e:
            print(f"Time update error: {e}")
    
    def set_status_hover(self, text, is_hover=True):
        """Устанавливает статус при наведении на кнопку"""
        if is_hover:
            self.status_manager.show_hover(text, delay=200)
        else:
            # Восстанавливаем статус "Готово"
            self.status_manager.hide_hover()
    
    def start_updates(self):
        """Запуск периодических обновлений в главном потоке (безопасно для Tkinter)."""
        self._gpu_updating = False
        # Первый запуск — сразу, дальше цикл через after
        self.window.after(0, self._update_stats_tick)

    def _update_stats_tick(self):
        """Один тик обновления статистики. Выполняется в главном потоке."""
        if not self.running:
            return

        try:
            self.update_cpu_info()
            self.update_network_info()
            self.update_gpu_info()
            self.update_time_info()

            self.update_ram_async()
            self.update_disk_async()
        except Exception as e:
            print(f"Error in update tick: {e}")

        # Планируем следующий тик
        if self.running:
            self.window.after(self.update_interval, self._update_stats_tick)

    def run(self):
        self.window.protocol("WM_DELETE_WINDOW", self.on_closing)
        self.window.mainloop()

    def on_closing(self):
         # Сохраняем геометрию ДО уничтожения окна
        try:
            self._save_window_geometry()
        except Exception as e:
            pass
        
        self._netscan_cancel = True
        self._netscan_running = False
        self.running = False
        self.stop_processes_auto_refresh()
        # Отменяем все запланированные after-задачи
        try:
            for job in self.window.tk.call('after', 'info'):
                try:
                    self.window.after_cancel(job)
                except Exception:
                    pass
        except Exception:
            pass

        # Даём потокам завершиться
        time.sleep(0.1)

        try:
            self.window.quit()
            self.window.destroy()
        except Exception:
            pass