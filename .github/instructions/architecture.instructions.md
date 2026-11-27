---
applyTo: "**/*.py"
---
# Arsitektur Aplikasi: Coordinator Pattern & Unidirectional Data Flow (UDF)

## 1. Struktur Folder & Hierarki
Terapkan hierarki modular: `main.py` -> `AppMainCoordinator` -> `ModuleCoordinator` (Anak).
- `model/models.py`: Satu file terpusat hasil generate ORM (definisi model & operasi database).
- `core/theme.py`: Konfigurasi tema dan konstanta global aplikasi.
- `components/`: Komponen atomik universal yang *reusable* lintas modul hasil *subclassing* kontrol Flet.
- `modules/<nama_fitur>/`: Folder mandiri per fitur dengan file ber-prefix nama fiturnya:
  - `<nama_fitur>_state.py`: Wadah data mentah (`dataclass`) tanpa dependensi Flet (penyimpan status UI sementara di RAM).
  - `<nama_fitur>_logic.py`: *Business Logic* / *Action handler*. Menerima *intent* dari View, memanggil ORM di `model/models.py`, memutasi State, dan memicu `on_change`.
  - `<nama_fitur>_view.py`: Tampilan UI (*subclassing* kontrol Flet) dengan metode `render()` untuk pembaruan reaktif.
  - `<nama_fitur>_coordinator.py`: Merakit State, Logic, dan View internal, menghubungkan `logic.on_change = view.render`, serta mengekspos `get_view()`.
  - `<nama_fitur>_components.py`: (Opsional) Komponen lokal spesifik untuk modul tersebut.
- `modules/app_main/`: Modul kerangka utama aplikasi (pengganti router terpisah) yang mengatur navigasi dan merender coordinator modul anak.
- `main.py`: *Entry point* murni (< 15 baris) yang hanya memasang `AppMainCoordinator` ke halaman menggunakan `ft.run(main)`.

## 2. Unidirectional Data Flow (UDF)
- **Alur Wajib:** Interaksi User pada `View` -> Panggil fungsi di `Logic` -> `Logic` memanggil ORM di `model/models.py` -> `Logic` memutasi `State` -> Callback `on_change` terpicu -> `View.render()` memperbarui tampilan.
- **Larangan:** Dilarang meletakkan *query* atau instruksi database di dalam `View` maupun `State`.

## 3. Konvensi Penamaan (Naming Convention)
- **Folder Modul:** `snake_case` (contoh: `modules/master_barang/`).
- **File Modul:** `snake_case` dengan prefix modul (contoh: `master_barang_state.py`, `master_barang_logic.py`).
- **Class Modul:** `PascalCase` tanpa garis bawah dengan prefix modul (contoh: `MasterBarangState`, `MasterBarangLogic`).
