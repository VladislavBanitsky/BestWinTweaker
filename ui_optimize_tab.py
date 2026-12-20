# ui_optimize_tab.py
# Вкладка «Оптимизация» в главном окне BestWinTweaker.
# Содержит кнопки инструментов (очистка TEMP, телеметрия, DNS, обновления, индексация,
# загрузка Windows, удаление водяных знаков), а также обои Bing и диалоговое окно проверки пинга.

import ipaddress
import os
import queue
import re
import socket
import subprocess
import threading

import customtkinter as ctk
from tkinter import messagebox

from utilities import blur_window, resource_path, start_download
from TweakerTools import TweakerTools


class OptimizeTabMixin:
    """Методы вкладки «Оптимизация» и связанные с ними действия инструментов."""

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
    
