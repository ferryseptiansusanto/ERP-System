# ---- file: model/models.py ----
from dataclasses import dataclass
from typing import Optional

@dataclass
class User:
    id: int
    username: str
    nama_lengkap: str
    role: str  # Contoh: "Admin", "Kasir", "Manager"

class DatabaseORM:
    def __init__(self):
        # Data dummy user untuk simulasi login
        self._users = [
            {"user": User(1, "admin", "Budi Santoso", "Admin"), "password": "123"},
            {"user": User(2, "kasir1", "Siti Aminah", "Kasir"), "password": "123"},
        ]

    def authenticate_user(self, username: str, password: str) -> Optional[User]:
        for record in self._users:
            if record["user"].username == username and record["password"] == password:
                return record["user"]
        return None

db = DatabaseORM()