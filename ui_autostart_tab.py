# ui_autostart_tab.py
# Вкладка «Автозапуск» в главном окне BestWinTweaker.
# Выводит список программ для автозапуска, обрабатывает выбор и применяет изменения по включению/отключению
# через StartupManager, затем обновляет статусы строк.

import tkinter as tk

import customtkinter as ctk


class AutostartTabMixin:
    """Методы вкладки «Автозапуск»: список, выбор и включение/отключение."""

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

