from typing import Any, Callable, Optional
from core.base_logic import BaseLogic
from model.models import db, User
from modules.user_manager.user_state import UserState


class LoginLogic(BaseLogic):
    def __init__(self, state: UserState, on_change: Callable[[], None]):
        super().__init__(state, on_change)

    
  
        
    