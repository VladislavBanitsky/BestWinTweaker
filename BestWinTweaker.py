# BestWinTweaker.py
# Основная точка входа приложения BestWinTweaker.
# Создает класс главного окна из миксинов, разделенных на отдельные файлы, инициализирует
# пользовательский интерфейс и запускает основной цикл Tk. start_app.py импортирует BestWinTweaker из этого файла.
# Логика разделена по принципу разделения ответственности:
# - ui_common.py        : общие вспомогательные функции для работы с окнами (геометрия, буфер обмена, тема, верхний и нижний колонтитулы, обновления)
# - ui_monitor_tab.py   : вкладка «Мониторинг»
# - ui_processes_tab.py : вкладка «Процессы»
# - ui_optimize_tab.py  : вкладка «Оптимизация» и связанные с ней действия
# - ui_autostart_tab.py : вкладка «Автозапуск»
# - ui_uwp_tab.py       : вкладка «Приложения UWP»
# - ui_netscan_tab.py   : вкладка «Сканер сети»
# - ui_about_tab.py     : вкладка «О программе»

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

# UI
from ui_common import CommonMixin
from ui_monitor_tab import MonitorTabMixin
from ui_processes_tab import ProcessesTabMixin
from ui_optimize_tab import OptimizeTabMixin
from ui_autostart_tab import AutostartTabMixin
from ui_uwp_tab import UWPTabMixin
from ui_netscan_tab import NetScanTabMixin
from ui_about_tab import AboutTabMixin

# Настройка внешнего вида customtkinter
ctk.set_appearance_mode("light")
ctk.set_default_color_theme("blue")

from version import VERSION


class BestWinTweaker(CommonMixin, MonitorTabMixin, ProcessesTabMixin, OptimizeTabMixin,
                     AutostartTabMixin, UWPTabMixin, NetScanTabMixin, AboutTabMixin):
    """Главное окно приложения: инициализирует пользовательский интерфейс и запускает основной цикл Tk."""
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
