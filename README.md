# Modular ERP System (Mid-Market Edition)

Sistem Enterprise Resource Planning (ERP) modular yang dirancang khusus untuk skala usaha menengah ke atas (*mid-market*). Dibangun dari nol menggunakan **Python**, **Flet UI**, **SQLAlchemy 2.0**, dan **PostgreSQL** dengan pendekatan *Clean Architecture* agar mudah dikustomisasi, diuji, dan diperluas seiring pertumbuhan bisnis.

---

## 🚀 Tech Stack Utama

* **Bahasa Pemrograman:** Python 3.11+
* **Antarmuka Pengguna (UI):** [Flet](https://flet.dev/) (Flutter-powered UI for Python — mendukung *Desktop* & *Web*)
* **ORM (Object-Relational Mapper):** [SQLAlchemy 2.0+](https://www.sqlalchemy.org/) (*Modern Mapped Style*)
* **Database Engine:** [PostgreSQL](https://www.postgresql.org/) (ACID-compliant, dukungan presisi tinggi `NUMERIC`)
* **Database Migration:** [Alembic](https://alembic.sqlalchemy.org/)
* **Validasi Data:** [Pydantic v2](https://docs.pydantic.dev/)
* **Keamanan:** `passlib` / `bcrypt` / `argon2-cffi`
* **Dokumen & Laporan:** `WeasyPrint` / `ReportLab` (PDF) & `OpenPyXL` (Excel)

---

## 🏗️ Arsitektur & Struktur Proyek

Proyek ini memisahkan fondasi sistem (`core`), skema database terpusat (`model`), komponen UI bersama (`shared_ui`), dan modul bisnis (`modules`) yang bersifat mandiri (*decoupled*).

```text
erp_project/
├── .env                         # Konfigurasi database & environment
├── alembic.ini                  # Konfigurasi migrasi database
├── main.py                      # Entry point aplikasi Flet UI & inisialisasi modul
├── alembic/                     # Riwayat perubahan skema database
│
├── core/                        # Fondasi sistem & kontrak arsitektur
│   ├── database.py              # Engine, SessionLocal, dan Base SQLAlchemy
│   ├── security.py              # Hashing password & manajemen sesi login
│   ├── event_bus.py             # Pub/Sub Event Bus untuk komunikasi antar-modul
│   ├── theme.py                 # Desain sistem terpusat (Color palette, Typography, Spacing)
│   ├── base_model.py            # Mixin tabel (id, created_at, updated_at, is_active)
│   ├── base_logic.py            # Base class untuk operasi CRUD & transaksi database umum
│   └── base_module.py           # Interface/Contract standar pendaftaran modul (menu, route, event)
│
├── model/                       # Skema Database Terpusat (Single Source of Truth)
│   ├── __init__.py              # Ekspos semua model agar terbaca otomatis oleh Alembic
│   └── models.py                # Definisi seluruh tabel SQLAlchemy
│
├── modules/                     # Modul-modul aplikasi (Pola 4-File)
│   ├── app_main/                # Shell utama aplikasi (Sidebar, Topbar, Navigation, Workspace)
│   │   ├── app_main_state.py
│   │   ├── app_main_logic.py
│   │   ├── app_main_coordinator.py
│   │   └── app_main_view.py
│   │
│   ├── auth/                    # Modul Autentikasi & Manajemen Role (RBAC)
│   │   └── ... (state, logic, coordinator, view)
│   │
│   ├── master_data/             # Modul Kontak (Customer/Vendor), Produk, UoM, Gudang
│   │   └── ... (state, logic, coordinator, view)
│   │
│   ├── inventory/               # Modul Stok, Multi-Gudang, Stock Opname & Kartu Stok
│   │   └── ... (state, logic, coordinator, view)
│   │
│   ├── purchasing/              # Modul Pembelian (PR, PO, Goods Receipt, Vendor Bill)
│   │   └── ... (state, logic, coordinator, view)
│   │
│   ├── sales/                   # Modul Penjualan (Quotation, SO, Delivery Order, Invoice)
│   │   └── ... (state, logic, coordinator, view)
│   │
│   └── accounting/              # Modul Akuntansi (COA, Journal, Buku Besar, Laporan Keuangan)
│       └── ... (state, logic, coordinator, view)
│
└── shared_ui/                   # Komponen Flet reusable (DataTable, Dialog, FormInput, Toast)
```

---

## 🧩 Pola Desain 4-File per Modul (MVVM + Coordinator)

Setiap modul di dalam direktori `modules/` wajib mengikuti pola 4 file utama untuk menjaga pemisahan tanggung jawab (*Separation of Concerns*):

```text
[ View ] ──(User Action)──▶ [ Coordinator ] ──(Panggil Proses)──▶ [ Logic ]
   ▲                               │                                  │
   │                               ▼                                  ▼
   └────(Render Ulang UI)──── [ State ] ◀───(Update Data)───── [ SQLAlchemy / DB ]
```

1. **`*_state.py` (State Management):**
   Menyimpan data dan status layar saat ini (misal: daftar data tabel, item terpilih, status *loading*, pesan *error*). Murni objek Python (`dataclass`), bebas dari kode UI maupun *query* database.
2. **`*_logic.py` (Business Logic & Data Access):**
   Turunan dari `BaseLogic`. Mengelola transaksi database menggunakan *session* SQLAlchemy, menerapkan aturan bisnis, dan memublikasikan *event* ke `event_bus` saat transaksi selesai.
3. **`*_coordinator.py` (Orchestrator / Controller):**
   Menghubungkan aksi pengguna dari `View` ke `Logic`, memperbarui `State`, memerintahkan `View` melakukan *re-render*, serta mendengarkan *event* dari modul lain melalui `event_bus`.
4. **`*_view.py` (Presentation / Flet UI):**
   Berisi murni komponen visual Flet yang merender tampilan berdasarkan `State` dan gaya dari `core/theme.py`.

---

## 📦 Cakupan Modul (Roadmap Fase 1 - MVP)

### 1. Core System (`core/` & `auth/`)
* **Auth & RBAC:** Manajemen pengguna, peran (*role*), dan hak akses granular per modul/aksi.
* **Audit Trail:** Pencatatan otomatis jejak pembuatan, perubahan, dan penghapusan data.
* **Event Bus:** Mekanisme *Publish/Subscribe* agar modul saling terintegrasi tanpa saling bergantung secara langsung (*loosely coupled*).

### 2. Basic Business Modules
* **Master Data:** Pengelolaan data tunggal untuk *Partner* (Customer/Vendor), Produk/Jasa, Satuan Ukur (UoM & konversi), serta Gudang.
* **Inventory & Warehouse:** Manajemen multi-gudang, stok masuk/keluar, transfer antar-gudang, *stock opname*, dan kartu stok (*stock ledger*).
* **Purchasing (Procure-to-Pay):** *Purchase Request* (PR), *Purchase Order* (PO), penerimaan barang (*Goods Receipt*), dan tagihan pemasok (*Vendor Bill*).
* **Sales (Order-to-Cash):** Penawaran (*Quotation*), *Sales Order* (SO), surat jalan (*Delivery Order*), dan faktur penjualan (*Customer Invoice*).
* **Finance & Accounting:** *Chart of Accounts* (COA), jurnal otomatis dari transaksi operasional maupun jurnal manual, piutang/hutang (AR/AP), kas & bank, serta laporan keuangan dasar (Laba Rugi, Neraca, Arus Kas).

---

## 🛠️ Panduan Instalasi & Pengembangan

### 1. Prasyarat
* Python 3.11 atau lebih baru
* PostgreSQL 15+ terinstal dan berjalan
* Git

### 2. Setup Lingkungan Kerja
```bash
# Clone repositori
git clone <url-repositori-anda>
cd erp_project

# Buat dan aktifkan virtual environment
python -m venv venv
# Windows:
venv\Scripts\activate
# Linux / macOS:
source venv/bin/activate

# Instal dependensi
pip install flet sqlalchemy psycopg[binary] alembic pydantic python-dotenv passlib[bcrypt] openpyxl
```

### 3. Konfigurasi Environment
Buat file `.env` di *root* direktori proyek:
```env
APP_NAME="Modular ERP System"
APP_ENV=development
DATABASE_URL=postgresql+psycopg://username:password@localhost:5432/erp_db
SECRET_KEY=ganti_dengan_kunci_rahasia_yang_aman
```

### 4. Migrasi Database (Alembic)
```bash
# Generate skrip migrasi otomatis dari model
alembic revision --autogenerate -m "initial_schema"

# Terapkan skema ke PostgreSQL
alembic upgrade head
```

### 5. Menjalankan Aplikasi
```bash
# Mode Desktop
flet run main.py

# Mode Web
flet run --web main.py
```

---

## 📜 Aturan Pengembangan (Coding Standards)

1. **Presisi Keuangan & Stok:** Selalu gunakan tipe data `Numeric(18, 4)` di SQLAlchemy dan `Decimal` di Python untuk seluruh perhitungan harga, pajak, jurnal akuntansi, dan kuantitas stok. **Dilarang menggunakan `float`.**
2. **Transaksi Atomik:** Setiap proses bisnis lintas tabel wajib dibungkus dalam satu blok `with get_db_session() as session:` dari `core/database.py` — context manager meng-commit hanya bila ada perubahan dan *rollback* otomatis jika terjadi kegagalan. Jangan memanggil `session.commit()` / `session.rollback()` manual.
3. **Skema Terpusat:** Semua tabel baru didefinisikan di dalam `model/` agar hubungan relasi (*Foreign Key*) terjaga dan terdeteksi otomatis oleh Alembic.
4. **Komunikasi Lintas Modul:** Gunakan `core/event_bus.py` untuk memicu proses antar-modul (contoh: konfirmasi pengiriman di modul *Sales* memicu pengurangan stok di *Inventory* dan jurnal HPP di *Accounting*).
5. **Instalasi Modul**

file .env 
DATABASE_URL=postgresql+psycopg://postgres:password@host:5432/erp_db

uv add flet sqlalchemy alembic "psycopg[binary]" pydantic python-dotenv passlib bcrypt openpyxl weasyprint
uv run alembic init alembic
uv run alembic revision --autogenerate -m "initial_erp_tables"
uv run alembic upgrade head

uv run alembic revision --autogenerate -m "tambah_modul_baru"
uv run alembic upgrade head