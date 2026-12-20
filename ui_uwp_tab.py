# ui_uwp_tab.py
# Вкладка «Приложения UWP» в главном окне BestWinTweaker.
# Загружает удаляемые приложения UWP, отображает флажки и удаляет выбранные пакеты
# с помощью UWPRemover в фоновом потоке с опросом очереди.

import queue
import threading

import tkinter as tk
from tkinter import messagebox

import customtkinter as ctk

from uwpremover import UWPRemover


class UWPTabMixin:
    """Методы вкладки «Приложения UWP»: загрузка, отображение и удаление пакетов."""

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
            # Store the app name too, so it can be used in the confirm dialog and status.
            self.uwp_vars[app['package_name']] = (var, app.get('name', app['package_name']))
            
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
            for package_name, item in self.uwp_vars.items()
            for var, app_name in [item]  # item = (BooleanVar, app_name)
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
    
