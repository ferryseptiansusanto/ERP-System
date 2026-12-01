---
disabled: true
---
# 30 — Flet 1.x UI Rules

Target is Flet `>=1.1.4`. All 0.x APIs were removed, not deprecated. Emitting
the old syntax crashes at runtime.

## Removed APIs and replacements

| Do not use | Use instead |
| --- | --- |
| `ft.app(target=main)` | `ft.run(main)` / `ft.run_async(main)` |
| `page.go("/path")` | `page.push_route("/path")` |
| `ft.ElevatedButton` | `ft.Button` |
| `ft.ConstrainedControl` | `ft.LayoutControl` |
| `ft.InputBorder.OUTLINE` | `ft.OutlineInputBorder()` |
| `ft.InputBorder.UNDERLINE` | `ft.UnderlineInputBorder()` |
| `ft.InputBorder.NONE` | `ft.NoInputBorder()` |
| `ft.ThemeVisualDensity` | `ft.VisualDensity` |
| `ft.colors.black12`, `ft.Colors.WHITE70` | `ft.Colors.BLACK_12`, `ft.Colors.WHITE_70` |
| `DragTargetEvent.x` / `.y` | `DragTargetEvent.local_position` |
| `DragTargetEvent.offset` | `DragTargetEvent.global_position` |
| `Video.show_controls` | `Video.controls = None` |
| `Video.playlist_add()` / `remove()` | mutate `Video.playlist` directly |

`DropdownM2` is still supported — its deprecation warning was withdrawn.

## Page-level services moved out of `page`

| Removed | Replacement |
| --- | --- |
| `page.clipboard` | `ft.Clipboard()` |
| `page.shared_preferences` | `ft.SharedPreferences()` |
| `page.storage_paths` | `ft.StoragePaths()` |
| `page.browser_context_menu` | `ft.BrowserContextMenu()` |
| `page.launch_url()` / `page.can_launch_url()` / `page.url_launcher` | `ft.UrlLauncher().launch_url(...)` |

## Tabs

`ft.Tabs` no longer accepts a list of tabs:

```python
tab_bar = ft.TabBar(tabs=[ft.Tab(label="Detail"), ft.Tab(label="Lines")])
tabs = ft.Tabs(content=tab_bar, length=2)
```

`ft.Tab` has no `text` parameter — it is `label`.

## Enums and values

- Enum members are UPPERCASE: `ft.Alignment.TOP_CENTER`, `ft.Icons.SAVE`,
  `ft.Colors.BLUE_500`.
- Empty state keys are `"default"` or `ft.ControlState.DEFAULT`, never `""`.

## Lifecycle: no `update()` inside `__init__`

Flet calls `update()` automatically at the end of each event handler. Calling it
in `__init__` before the control is attached raises `RuntimeError`. When an
early update is unavoidable:

```python
try:
    self.update()
except RuntimeError:
    pass
```

`main.py` stays tiny: set window/theme, instantiate `AppMainCoordinator(page)`,
and expose `ft.run(main)`.

## Single-thread and async

Flet 1.x runs the UI on a single thread.

- Never block it with `time.sleep()`, `requests`, or a long synchronous loop.
- Use `async def` handlers with `await asyncio.sleep(...)`.
- Long work that is already synchronous (e.g. the first physical DB connection)
  is pushed to a worker via `page.run_task` + `await asyncio.to_thread(fn)`.
  This is the established pattern in `AppMainCoordinator._bootstrap`.

```python
def _schedule_bootstrap(self) -> None:
    run_task = getattr(self.page, "run_task", None)
    if callable(run_task):
        run_task(self._bootstrap)
        return
    warm_up_database()
    self.logic.mark_ready()
```

Note: module data loading (`logic.refresh()` from `get_main_view()`) is currently
synchronous. If you add a long query, wrap it in a task rather than blocking the
first paint.

## Project UI conventions

- Views subclass `ft.Container` (or `ft.Column` / `ft.Row`) and keep a single
  `render()` method that rebuilds content from `State`.
- Colors, spacing, and text styles come from `core/theme.py`
  (`AppColors`, `get_app_theme()`). Do not hardcode hex colors in modules.
- Dialogs and snackbars go through `page.show_dialog(...)`.
- Loading state is a `ft.ProgressRing` bound to `state.is_loading`.
- Errors surface through `state.error_message` / `state.success_message`
  rendered by the view; do not raise Flet dialogs from the logic layer.
- Reusable controls shared by more than one module belong in `components/`
  (currently empty, reserved). Module-specific controls go in
  `<feature>_components.py`.
- All user-facing strings are Indonesian; identifiers, comments, and docstrings
  are English.
