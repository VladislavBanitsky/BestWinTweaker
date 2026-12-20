# ui_about_tab.py
# Вкладка «О программе» в главном окне BestWinTweaker.
# Отображает логотип, версию приложения и ссылку на GitHub автора.

import customtkinter as ctk
from PIL import Image as PILImage

from utilities import resource_path, callback
from version import VERSION


class AboutTabMixin:
    """Вкладка «О программе»: логотип, версия и ссылка на GitHub."""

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

