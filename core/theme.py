# ---- file: core/theme.py ----
"""Centralized color palette and Flet theme for the application.

Every module should import ``AppColors`` from this file instead of
hardcoding colors, so the look & feel can be tuned in one place.
"""
import flet as ft


class AppColors:
    """Default colors used across all application modules."""

    # Brand / primary
    PRIMARY = ft.Colors.BLUE_700
    PRIMARY_LIGHT = ft.Colors.BLUE_50
    PRIMARY_DARK = "#1E88E5"
    PRIMARY_TEXT_ON_LIGHT = ft.Colors.BLUE_900

    # Neutral surfaces
    DARK_SURFACE = "#1A1C23"
    HEADER_CHIP_BG = "#374151"
    PAGE_BG = "#F4F5F7"
    CARD_BG = ft.Colors.WHITE
    SURFACE_ALT = ft.Colors.GREY_50
    CARD_BORDER = ft.Colors.GREY_300
    DIVIDER = ft.Colors.GREY_200

    # Text
    TEXT_PRIMARY = ft.Colors.BLACK_87
    TEXT_SECONDARY = ft.Colors.GREY_700
    TEXT_MUTED = ft.Colors.GREY_600
    TEXT_ON_DARK = ft.Colors.WHITE
    TEXT_ON_DARK_MUTED = ft.Colors.WHITE_70

    # Semantic (success / error)
    SUCCESS = ft.Colors.GREEN_700
    SUCCESS_BG = ft.Colors.GREEN_50
    SUCCESS_BORDER = ft.Colors.GREEN_300
    SUCCESS_ACTION = ft.Colors.GREEN_400
    SUCCESS_ON_DARK = ft.Colors.GREEN_ACCENT

    ERROR = ft.Colors.RED_700
    ERROR_BG = ft.Colors.RED_50
    ERROR_BORDER = ft.Colors.RED_300
    DANGER = ft.Colors.RED_400

    WARNING = ft.Colors.ORANGE_800
    WARNING_BG = ft.Colors.ORANGE_50
    NEUTRAL_BG = ft.Colors.GREY_100

    # Tables
    TABLE_HEADER_BG = ft.Colors.GREY_200
    TABLE_HEADER_TEXT = ft.Colors.BLACK_87
    TABLE_ROW_TEXT = ft.Colors.BLACK_87

    # Status badges
    ACTIVE_BG = ft.Colors.GREEN_600
    INACTIVE_BG = ft.Colors.GREY_600

    # Accent
    ACCENT = ft.Colors.PINK_ACCENT
    ACCENT_SOFT = ft.Colors.PINK_300


def get_app_theme() -> ft.Theme:
    """Build the global Flet theme using the central color palette."""
    color_scheme = ft.ColorScheme(
        primary=AppColors.PRIMARY,
        on_primary=AppColors.TEXT_ON_DARK,
        surface=AppColors.CARD_BG,
        on_surface=AppColors.TEXT_PRIMARY,
        error=AppColors.ERROR,
        on_error=AppColors.TEXT_ON_DARK,
    )
    return ft.Theme(
        color_scheme_seed=ft.Colors.BLUE,
        color_scheme=color_scheme,
        canvas_color=AppColors.PAGE_BG,
        scaffold_bgcolor=AppColors.PAGE_BG,
        card_bgcolor=AppColors.CARD_BG,
        visual_density=ft.VisualDensity.COMPACT,
    )
