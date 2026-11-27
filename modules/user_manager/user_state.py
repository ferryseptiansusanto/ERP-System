# ---- file: modules/login/login_state.py ----
from dataclasses import dataclass
from typing import Optional
from model.models import User

@dataclass
class UserState:
    username: str = ""
    password: str = ""
    nama_lengkap: str = ""
    role: str = ""
    active: bool = False
    