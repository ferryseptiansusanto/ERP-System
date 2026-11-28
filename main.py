# ---- file: main.py ----
import flet as ft
from core.theme import AppColors, get_app_theme
from modules.app_main.app_main_coordinator import AppMainCoordinator

def main(page: ft.Page):
    page.title = "Flet 100% Tutorial"
    page.theme = get_app_theme()
    page.bgcolor = AppColors.PAGE_BG
    page.window.width = 900
    page.window.height = 700

    AppMainCoordinator(page)

if __name__ == "__main__":
    ft.run(main)