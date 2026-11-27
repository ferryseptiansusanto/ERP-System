# ---- file: modules/login/login_state.py ----
from dataclasses import dataclass
from typing import Optional
from model.models_old import User

@dataclass
class LoginState:
    username: str = ""
    password: str = ""
    remember_me: bool = False
    is_loading: bool = False
    error_message: str = ""
    authenticated_user: Optional[User] = None