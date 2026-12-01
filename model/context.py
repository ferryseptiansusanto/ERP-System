"""User context preference domain: active entity/branch/group per user.

No table is mapped yet; the active context currently lives in session state in
``core/context.py``. The file exists so the domain has an obvious home, as
required by ``.cline/rules/15-model-layout.md``.
"""

from __future__ import annotations

__all__: list[str] = []
