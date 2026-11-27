import os
from contextlib import contextmanager
from typing import Generator

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

# Muat variabel lingkungan dari file .env
load_dotenv()

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+psycopg://postgres:***REMOVED***@localhost:5432/erp_db",
)

# 1. Buat Engine koneksi ke PostgreSQL
engine = create_engine(
    DATABASE_URL,
    echo=False,          # Ubah ke True saat debugging untuk melihat raw SQL di terminal
    pool_pre_ping=True,  # Otomatis cek & perbarui koneksi jika terputus oleh server DB
    pool_size=10,        # Jumlah koneksi aktif yang disiapkan di pool
    max_overflow=20,     # Maksimal koneksi tambahan saat trafik transaksi tinggi
)

# 2. Pabrik Session (Session Factory)
SessionLocal = sessionmaker(
    bind=engine,
    autocommit=False,
    autoflush=False,
    expire_on_commit=False,  # Mencegah error saat mengakses atribut objek setelah commit
)


# 3. Context Manager untuk digunakan di *_logic.py
@contextmanager
def get_db_session() -> Generator[Session, None, None]:
    """
    Menyediakan sesi transaksi database yang aman.
    Otomatis commit jika sukses, rollback jika error, dan selalu menutup sesi.
    """
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()