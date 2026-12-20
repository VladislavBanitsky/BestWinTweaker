# ui_common.py
# Общие вспомогательные функции для главного окна BestWinTweaker.
# Сохраняет и восстанавливает геометрию окна, копирует данные в буфер обмена, загружает данные,
# отображает верхний и нижний колонтитулы, переключает тему, отображает статус наведения и периодически выводит статистику.

import datetime
import platform
import queue
import threading

import customtkinter as ctk
from PIL import Image as PILImage

from utilities import get_work_area, center_window, resource_path
from StatusManager import StatusManager


class CommonMixin:
    """Общие методы работы с окнами: геометрия, буфер обмена, тема, верхний/нижний колонтитулы и обновления."""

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

