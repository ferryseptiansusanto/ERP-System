import logging
import os
from contextlib import contextmanager
from typing import Generator

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

# Muat variabel lingkungan dari file .env
load_dotenv()

# Credentials are NEVER hardcoded here: `.env` is git-ignored and
# `.env.example` documents the expected shape.
DATABASE_URL = os.getenv("DATABASE_URL")
if not DATABASE_URL:
    raise RuntimeError(
        "DATABASE_URL belum diset. Salin .env.example menjadi .env lalu isi "
        "kredensial database Anda."
    )

# Setiap kali koneksi diambil dari pool, `pool_pre_ping` mengirim satu query
# "ping" ke server. Pada database remote (latensi tinggi) ini menambah satu
# round-trip penuh per sesi, sehingga aplikasi terasa berat. Nonaktifkan secara
# default dan cukup andalkan `pool_recycle` untuk menyegarkan koneksi lama.
POOL_PRE_PING = os.getenv("DB_POOL_PRE_PING", "false").lower() in (
    "1",
    "true",
    "yes",
)

# 1. Buat Engine koneksi ke PostgreSQL
engine = create_engine(
    DATABASE_URL,
    echo=False,            # Ubah ke True saat debugging untuk melihat raw SQL di terminal
    pool_pre_ping=POOL_PRE_PING,
    pool_size=5,           # Aplikasi desktop: cukup koneksi kecil
    max_overflow=10,       # Maksimal koneksi tambahan saat trafik transaksi tinggi
    pool_recycle=1800,     # Segarkan koneksi setelah 30 menit
    pool_timeout=10,       # Jangan menggantung terlalu lama saat pool penuh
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

    Commit hanya dijalankan bila memang ada perubahan. Untuk operasi baca
    (SELECT), commit tidak diperlukan dan hanya membuang satu round-trip ke
    server — sangat terasa pada database dengan latensi tinggi.
    """
    session = SessionLocal()
    try:
        yield session
        if session.new or session.dirty or session.deleted:
            session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def warm_up_database() -> None:
    """Establish the first physical connection ahead of the first real query.

    Connecting to a remote server can take seconds (TCP handshake + auth).
    Calling this from a worker thread lets the UI paint first, so the initial
    connection cost is hidden from the user.
    """
    try:
        connection = engine.connect()
        connection.close()
    except Exception:
        logging.getLogger(__name__).exception("Database warm-up failed")