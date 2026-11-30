from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional, Tuple

import flet as ft

from core.theme import AppColors
from modules.dashboard.dashboard_logic import DashboardLogic
from modules.dashboard.dashboard_state import (
    DashboardAction,
    DashboardMetric,
    DashboardSection,
)


class DashboardView(ft.Column):
    """Landing view that renders the dashboard of the logged-in role."""

    def __init__(
        self,
        logic: DashboardLogic,
        on_action: Optional[Callable[[DashboardAction], None]] = None,
    ) -> None:
        super().__init__(expand=True, spacing=16, scroll=ft.ScrollMode.AUTO)
        self.logic = logic
        self.on_action = on_action

        self._tone_colors: Dict[str, Tuple[Any, Any]] = {
            "primary": (AppColors.PRIMARY_LIGHT, AppColors.PRIMARY),
            "success": (AppColors.SUCCESS_BG, AppColors.SUCCESS),
            "warning": (AppColors.WARNING_BG, AppColors.WARNING),
            "danger": (AppColors.ERROR_BG, AppColors.ERROR),
            "neutral": (AppColors.NEUTRAL_BG, AppColors.TEXT_SECONDARY),
        }

        self.logic.on_change = self.render
        self.render()

    # ------------------------------------------------------------------
    # Builders
    # ------------------------------------------------------------------
    def _build_hero(self) -> ft.Control:
        state = self.logic.state
        greeting = f"{state.greeting}, {state.user_name}".strip().rstrip(",")

        return ft.Container(
            bgcolor=AppColors.CARD_BG,
            border_radius=10,
            border=ft.Border.all(1, AppColors.CARD_BORDER),
            padding=20,
            content=ft.Row(
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    ft.Row(
                        spacing=14,
                        controls=[
                            ft.Container(
                                width=48,
                                height=48,
                                border_radius=24,
                                bgcolor=AppColors.PRIMARY_LIGHT,
                                alignment=ft.Alignment.CENTER,
                                content=ft.Icon(
                                    ft.Icons.SPACE_DASHBOARD,
                                    color=AppColors.PRIMARY,
                                    size=26,
                                ),
                            ),
                            ft.Column(
                                tight=True,
                                spacing=3,
                                controls=[
                                    ft.Text(
                                        state.title,
                                        size=18,
                                        weight=ft.FontWeight.BOLD,
                                        color=AppColors.TEXT_PRIMARY,
                                    ),
                                    ft.Text(
                                        greeting,
                                        size=12,
                                        color=AppColors.TEXT_SECONDARY,
                                    ),
                                ],
                            ),
                        ],
                    ),
                    ft.Container(
                        bgcolor=AppColors.SURFACE_ALT,
                        border_radius=14,
                        padding=ft.Padding.symmetric(horizontal=12, vertical=6),
                        content=ft.Row(
                            spacing=6,
                            controls=[
                                ft.Icon(
                                    ft.Icons.BADGE,
                                    size=16,
                                    color=AppColors.PRIMARY,
                                ),
                                ft.Text(
                                    state.role_name or state.role_code.title(),
                                    size=12,
                                    weight=ft.FontWeight.W_500,
                                    color=AppColors.TEXT_PRIMARY,
                                ),
                            ],
                        ),
                    ),
                ],
            ),
        )

    def _build_error_banner(self) -> ft.Control:
        return ft.Container(
            bgcolor=AppColors.ERROR_BG,
            border=ft.Border.all(1, AppColors.ERROR_BORDER),
            border_radius=6,
            padding=10,
            content=ft.Row(
                spacing=8,
                controls=[
                    ft.Icon(ft.Icons.ERROR_OUTLINE, color=AppColors.ERROR, size=18),
                    ft.Text(
                        self.logic.state.error_message,
                        color=AppColors.ERROR,
                        size=12,
                        expand=True,
                    ),
                ],
            ),
        )

    def _build_metric_card(self, metric: DashboardMetric) -> ft.Control:
        bgcolor, accent = self._tone_colors.get(
            metric.tone, self._tone_colors["neutral"]
        )
        return ft.Container(
            width=250,
            bgcolor=AppColors.CARD_BG,
            border_radius=10,
            border=ft.Border.all(1, AppColors.CARD_BORDER),
            padding=16,
            content=ft.Column(
                tight=True,
                spacing=8,
                controls=[
                    ft.Row(
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        controls=[
                            ft.Text(
                                metric.label,
                                size=12,
                                color=AppColors.TEXT_SECONDARY,
                            ),
                            ft.Container(
                                width=32,
                                height=32,
                                border_radius=8,
                                bgcolor=bgcolor,
                                alignment=ft.Alignment.CENTER,
                                content=ft.Icon(
                                    metric.icon, color=accent, size=18
                                ),
                            ),
                        ],
                    ),
                    ft.Text(
                        metric.value,
                        size=22,
                        weight=ft.FontWeight.BOLD,
                        color=AppColors.TEXT_PRIMARY,
                    ),
                    ft.Text(
                        metric.caption,
                        size=11,
                        color=AppColors.TEXT_MUTED,
                    ),
                ],
            ),
        )

    def _build_action_card(self, action: DashboardAction) -> ft.Control:
        return ft.Container(
            width=250,
            bgcolor=AppColors.CARD_BG,
            border_radius=10,
            border=ft.Border.all(1, AppColors.CARD_BORDER),
            padding=14,
            on_click=lambda _, target=action: self._handle_action(target),
            content=ft.Row(
                spacing=12,
                controls=[
                    ft.Container(
                        width=36,
                        height=36,
                        border_radius=8,
                        bgcolor=AppColors.PRIMARY_LIGHT,
                        alignment=ft.Alignment.CENTER,
                        content=ft.Icon(
                            action.icon, color=AppColors.PRIMARY, size=20
                        ),
                    ),
                    ft.Column(
                        tight=True,
                        spacing=2,
                        expand=True,
                        controls=[
                            ft.Text(
                                action.label,
                                size=13,
                                weight=ft.FontWeight.W_600,
                                color=AppColors.TEXT_PRIMARY,
                            ),
                            ft.Text(
                                action.description,
                                size=11,
                                color=AppColors.TEXT_MUTED,
                            ),
                        ],
                    ),
                    ft.Icon(
                        ft.Icons.CHEVRON_RIGHT,
                        size=18,
                        color=AppColors.TEXT_MUTED,
                    ),
                ],
            ),
        )

    def _build_section(self, section: DashboardSection) -> ft.Control:
        if not section.rows:
            body: ft.Control = ft.Container(
                padding=ft.Padding.symmetric(vertical=16),
                alignment=ft.Alignment.CENTER,
                content=ft.Text(
                    section.empty_message,
                    size=12,
                    color=AppColors.TEXT_MUTED,
                ),
            )
        else:
            body = ft.Row(
                scroll=ft.ScrollMode.AUTO,
                controls=[
                    ft.DataTable(
                        columns=[
                            ft.DataColumn(
                                label=ft.Text(
                                    column,
                                    size=12,
                                    weight=ft.FontWeight.W_600,
                                    color=AppColors.TABLE_HEADER_TEXT,
                                )
                            )
                            for column in section.columns
                        ],
                        rows=[
                            ft.DataRow(
                                cells=[
                                    ft.DataCell(
                                        ft.Text(
                                            cell,
                                            size=12,
                                            color=AppColors.TABLE_ROW_TEXT,
                                        )
                                    )
                                    for cell in row
                                ]
                            )
                            for row in section.rows
                        ],
                    )
                ],
            )

        return ft.Container(
            bgcolor=AppColors.CARD_BG,
            border_radius=10,
            border=ft.Border.all(1, AppColors.CARD_BORDER),
            padding=16,
            content=ft.Column(
                tight=True,
                spacing=10,
                controls=[
                    ft.Text(
                        section.title,
                        size=14,
                        weight=ft.FontWeight.BOLD,
                        color=AppColors.TEXT_PRIMARY,
                    ),
                    ft.Divider(height=1, color=AppColors.DIVIDER),
                    body,
                ],
            ),
        )

    # ------------------------------------------------------------------
    # Rendering
    # ------------------------------------------------------------------
    def render(self) -> None:
        state = self.logic.state
        controls: List[ft.Control] = [self._build_hero()]

        if state.error_message:
            controls.append(self._build_error_banner())

        if state.metrics:
            controls.append(
                ft.Text(
                    "Ringkasan",
                    size=14,
                    weight=ft.FontWeight.BOLD,
                    color=AppColors.TEXT_PRIMARY,
                )
            )
            controls.append(
                ft.Row(
                    wrap=True,
                    spacing=16,
                    run_spacing=16,
                    controls=[
                        self._build_metric_card(metric) for metric in state.metrics
                    ],
                )
            )

        if state.actions:
            controls.append(
                ft.Text(
                    "Akses Cepat",
                    size=14,
                    weight=ft.FontWeight.BOLD,
                    color=AppColors.TEXT_PRIMARY,
                )
            )
            controls.append(
                ft.Row(
                    wrap=True,
                    spacing=16,
                    run_spacing=16,
                    controls=[
                        self._build_action_card(action) for action in state.actions
                    ],
                )
            )

        for section in state.sections:
            controls.append(self._build_section(section))

        self.controls = controls

        try:
            self.update()
        except RuntimeError:
            pass

    def _handle_action(self, action: DashboardAction) -> None:
        if self.on_action:
            self.on_action(action)
