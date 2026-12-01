from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from model.models import User


@dataclass
class LoginState:
    username: str = ""
    password: str = ""
    remember_me: bool = False
    is_loading: bool = False
    error_message: str = ""
    success_message: str = ""
    authenticated_user: Optional[User] = None
    # Plain strings captured while the DB session is open, so the shell can
    # show them without touching a detached ORM instance.
    authenticated_user_name: str = ""
    authenticated_role_name: str = ""
