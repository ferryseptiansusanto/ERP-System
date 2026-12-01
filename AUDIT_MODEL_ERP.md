# LAPORAN AUDIT MODEL ERP

**Proyek:** ERP System (Python / Flet / SQLAlchemy / Alembic)
**Tanggal audit:** 1 Desember 2026
**Sifat audit:** Read-only (tidak ada file kode, skema, atau data yang diubah)
**Status dokumen:** Temuan audit — belum berisi usulan refactor (menunggu persetujuan)

---

## 1. Ringkasan Eksekutif

### 1.1 Kesimpulan utama

Model yang **benar-benar diimplementasikan** saat ini adalah:

> **Multi-Company Flat + Branch (location) scoping untuk data operasional, dengan master data global dan role-based cross-entity authority — belum Group/Holding dan belum Consolidation-grade.**

Artinya:

* Kode memang sudah memisahkan data per **`company_id`** dan per **`branch_id`** (context scoping), dan sudah ada kontrol akses per perusahaan/cabang.
* Tetapi **tidak ada entitas hukum "grup"/"holding"**, tidak ada **kepemilikan (ownership)**, tidak ada **transaksi antar-entitas (intercompany)**, tidak ada **mesin konsolidasi** (eliminasi/NCI/translasi), tidak ada **tutup buku dua level**, dan tidak ada **multi-currency** nyata.
* "Holding/Group" saat ini **hanya sebuah peran/permission flag** (`hierarchy_level == 1` + `scope_type == "GLOBAL"`), bukan entitas legal maupun reporting group.

### 1.2 Temuan paling berisiko (top 6)

| # | Temuan | Dampak | Bukti |
|---|--------|--------|-------|
| 1 | **Stock move turunan tidak diberi `company_id`/`branch_id`** saat diproses dari GRN/DO/Opname | Stok per cabang **tidak balance**; baris "orphan" muncul di tampilan konsolidasi, hilang di tampilan cabang | `modules/purchasing/goods_receipt/goods_receipt_logic.py:149-156`, `modules/sales/delivery_order/delivery_order_logic.py:159-166`, `modules/inventory/stock_opname/stock_opname_logic.py:141-148` |
| 2 | **Validasi stok tidak memakai scope** pada proses Delivery Order | DO bisa lolos validasi memakai stok entitas/cabang lain | `modules/sales/delivery_order/delivery_order_logic.py:152` |
| 3 | **Referensi lintas entitas tidak dicegah**: dokumen hanya FK ke `warehouses.id`, dropdown gudang global | Dokumen PT A bisa memakai gudang PT B → data antar-entitas tercampur | `model/models.py:665-670`, `model/models.py:1011-1013`, `modules/sales/sales_service.py:50-52`, `modules/purchasing/purchasing_service.py:50-52` |
| 4 | **Master data global**: Partner, Product, UoM, ProductCategory tanpa `company_id`, kode unik global | Pelanggan/supplier/produk satu entitas terpakai entitas lain; credit limit & harga bercampur | `model/models.py:532-552`, `model/models.py:555-566`, `model/models.py:593-648`, `modules/master_data/contact/contact_logic.py:80`, `modules/master_data/product/product_logic.py:78` |
| 5 | **Penomoran dokumen manual + unik global**; tabel `document_sequences` ada tetapi tidak dipakai | Tidak ada seri nomor per entitas/cabang; rawan duplikasi & salah input; tabel sequence menjadi dead schema | `model/models.py:211-230`, `model/models.py:1006`, `modules/sales/sales_order/sales_order_logic.py:115`, `alembic/versions/0001_baseline.py:499` |
| 6 | **Dashboard sama sekali tanpa scope** (tidak ada `company_id`/`branch_id` di `DashboardContext`) | Semua user melihat metrik global lintas entitas (jumlah user, penjualan, stok) | `modules/dashboard/dashboard_logic.py:65-73` (tidak ada filter scope di seluruh file) |

### 1.3 Ringkasan grading (10 area konsep)

| Area konsep | Status |
|---|---|
| Legal Entity | ⚠️ Sebagian (tabel `companies` ada, atribut legal minim) |
| Operational Unit | ✅ Ada (`branches`, `warehouses`) |
| Reporting Group | ❌ Tidak ada (hanya role) |
| Shareholder | ❌ Tidak ada |
| Ownership + Period | ❌ Tidak ada |
| Intercompany | ❌ Tidak ada |
| Consolidation | ❌ Tidak ada (hanya penjumlahan saldo) |
| Closing 2-level | ❌ Tidak ada |
| Multi-Currency | ⚠️ Hanya label mata uang di `companies` |
| Context Access | ✅ Ada, dengan beberapa lubang (dashboard, master data, referensi) |

---

## 2. Ruang Lingkup & Metodologi

### 2.1 Cakupan

Audit menyasar pertanyaan: *"Model multi-company / branch / group / ownership mana yang sebenarnya diterapkan kode ini?"* — bukan kualitas UI atau performa.

Objek yang diperiksa:

* Skema ORM: `model/models.py`.
* Migrasi Alembic: seluruh file di `alembic/versions/`.
* Lapisan scoping & keamanan: `core/access_scope.py`, `core/permissions.py`, `core/seed.py`, `core/database.py`, `core/base_logic.py`, `core/base_model.py`.
* Modul operasional: sales, purchasing, inventory, accounting (COA, journal, general ledger, financial report), dashboard, master data, user/role manager, `app_main`.
* Aturan arsitektur repo: `.github/copilot-instructions.md`, `.github/instructions/architecture.instructions.md`.

### 2.2 Metode

1. **Static reading** seluruh file inti + grep terarah (regex) untuk kata kunci konsep: `company`, `branch`, `group`, `holding`, `ownership`, `shareholder`, `intercompany`, `elimination`, `consolidat`, `currency`, `exchange`, `period`, `closing`, `lock`, `sequence`.
2. **Cross-check skema vs kode**: setiap kolom kunci ditelusuri sampai *call site* (filter, stamping, validasi).
3. **Cross-check migrasi vs model**: memastikan kolom/constraint yang dipakai kode benar-benar dibuat oleh rantai migrasi.
4. **Pemeriksaan rantai migrasi**: `alembic heads`.

### 2.3 Batasan (penting)

* **Tidak ada test suite** di repo (tidak ada folder `tests/`), sehingga perilaku tidak diverifikasi lewat eksekusi.
* **Database lokal `database.db` kosong (0 tabel)** — tidak ada data runtime untuk diuji; audit tidak melakukan koneksi ke PostgreSQL (tidak membaca/mengubah data produksi).
* **Tidak ada dokumen requirement** (BRD/spesifikasi) di repo; audit menilai *implementasi*, bukan *kebutuhan bisnis*.
* Snapshot repo: branch **`main`**, dengan perubahan **belum di-commit** (`core/permissions.py`, `modules/app_main/app_main_coordinator.py`, `modules/master_data/company/company_logic.py`, `modules/master_data/company/company_coordinator.py`, `alembic/versions/a6c21e90bd34_user_scope_assignments.py`) dan file migrasi **untracked** (`alembic/versions/0001_baseline.py`, `alembic/versions/b2d5a71f9c38_branch_and_access_tables.py`). Audit menilai kondisi *working tree* ini.

---

## 3. Model Konseptual Pembanding (definisi yang dipakai)

Agar klasifikasi tidak ambigu, istilah di bawah dipakai secara ketat:

1. **Legal Entity (entitas hukum)** — badan hukum yang berdiri sendiri: punya NPWP, alamat, laporan keuangan sendiri, dapat dituntut/dituntut. Harus dapat menjadi unit pelaporan.
2. **Operational Unit** — unit kerja tak berbadan hukum di bawah entitas: cabang, pabrik, gudang, divisi, cost center.
3. **Reporting Group (grup pelaporan)** — kumpulan entitas hukum di bawah satu pengendalian (holding), yang laporan keuangannya digabung menjadi satu laporan konsolidasi.
4. **Shareholder (pemegang saham)** — pihak (badan/individu) yang memiliki persentase saham pada entitas.
5. **Ownership + Period** — kepemilikan **berbasis waktu** (berlaku dari–sampai), karena persentase dapat berubah (akuisisi, dilusi, divestasi) dan konsolidasi harus mengikuti periode.
6. **Intercompany** — transaksi antara dua entitas dalam satu grup (jual-beli, pinjaman, biaya alokasi), harus dapat **diidentifikasi otomatis** dan **dieliminasi** saat konsolidasi.
7. **Consolidation (konsolidasi)** — penggabungan laporan entitas: penjumlahan + **eliminasi intercompany** + **penyesuaian kepemilikan** (NCI/ekuitas) + (jika multi-currency) **translasi kurs**.
8. **Closing 2-level** — tutup buku **level 1: per entitas** (soft/hard close per periode) dan **level 2: per grup** (konsolidasi periode berjalan, lock grup), dengan hak akses berbeda.
9. **Multi-Currency** — transaksi dicatat dalam mata uang transaksi + **nilai dasar (functional/reporting currency)**, memakai **tabel kurs per tanggal**, dengan revaluasi/translasi.
10. **Context Access (scoping)** — mekanisme teknis: konteks aktif (entitas/cabang) disuntikkan ke setiap query dan ke setiap baris baru (stamping), sehingga isolasi data tidak bergantung pada disiplin developer.


---

## 4. Temuan per Area

Setiap area disajikan: **(a) apa yang ada**, **(b) bukti**, **(c) batasannya**.

### 4.1 Legal Entity — `companies`

**Ada:**

* Tabel `companies` dengan `code` (unik global), `name`, `tax_id` (unik global, nullable), `address`, `phone`, `email`, `currency_code` (default `IDR`), dan `is_active` (dari `AuditMixin`).
* Entitas dipakai sebagai *scope* utama seluruh transaksi (`BranchScopedMixin.company_id`).
* CRUD perusahaan: **create/delete** hanya untuk admin global (`_require_global_admin`), sedangkan **update** cukup butuh permission `update` + akses ke perusahaan tersebut (`_require_company_management`); `code` **dapat diubah** selama tetap unik.

**Bukti:** `model/models.py:267-288`; `modules/master_data/company/company_logic.py` (baris 129-201 pembuatan/ubah/hapus, 471-488 validasi unik `code`/`tax_id`, 566-576 `_require_company_management`/`_require_global_admin`); migrasi `alembic/versions/0001_baseline.py` dan `alembic/versions/0fef682f46ab_initial_erp_tables.py`.

**Batasan:**

* Tidak ada atribut legal yang biasanya wajib untuk entitas hukum: **bentuk badan hukum**, **NPWP per cabang/NITKU**, **alamat pajak terpisah**, **tanggal pendirian**, **mata uang fungsional vs pelaporan**, **kalender fiskal**, **status konsolidasi**.
* `currency_code` hanya **string bebas** (tidak ada tabel mata uang/kurs) → tidak dapat dipakai untuk konversi.
* Tidak ada penanda "entitas ini anak dari entitas lain" → **tidak ada hierarki entitas**.

### 4.2 Operational Unit — `branches` & `warehouses`

**Ada:**

* `branches(id, company_id NOT NULL, code, name, is_active)`; kombinasi `(company_id, code)` unik → **cabang milik entitas**.
* `warehouses(id, company_id NOT NULL, branch_id NULL, code, name, ...)` → gudang milik entitas, **opsional** milik cabang.
* Konteks aplikasi: pengguna memilih **PT** lalu **Cabang** (atau "Semua Cabang"), lalu modul difilter memakai `AccessScope`.

**Bukti:** `model/models.py:291-310`, `model/models.py:503-529`; `modules/app_main/app_main_coordinator.py:445-460` (pilihan "Semua Cabang"); `core/access_scope.py:51-79`.

**Batasan:**

* **Tidak ada divisi/departemen/cost center** sebagai unit operasional (hanya cabang + gudang).
* `warehouses` memiliki **FK komposit** `(branch_id, company_id) → branches(id, company_id)` sehingga gudang tidak dapat menunjuk cabang milik perusahaan lain (integritas antar-kolom **dijaga** di sini); namun `branch_id` boleh `NULL` (gudang level perusahaan).
* Tidak ada "operational unit" yang bisa menjadi **profit center** dalam laporan keuangan (jurnal tidak punya dimensi cabang).

### 4.3 Reporting Group / Holding

**Ada:**

* Konsep "Holding" muncul sebagai **role**: `Role.hierarchy_level == 1` dan `scope_type == "GLOBAL"`, lalu UI menampilkan opsi **"Semua PT (Konsolidasi Grup)"**.
* `AccessScope.for_all_companies(user)` → query tanpa filter `company_id`.

**Bukti:** `core/seed.py:17-22` (role bawaan: `admin` level **1**/`GLOBAL`; `manager` level 3/`BRANCH`; `kasir` level 4/`BRANCH` — **tidak ada** role bawaan ber-scope `COMPANY`), `core/permissions.py` (`is_holding_admin`), `modules/app_main/app_main_coordinator.py:350-357` (label "Semua PT (Konsolidasi Grup)"), `core/access_scope.py:73-78`.

**Batasan (temuan kunci):**

* **Tidak ada tabel grup/holding**, tidak ada `parent_company_id`, tidak ada `company_group`/`group_member`.
* "Konsolidasi Grup" = **sekadar menghapus filter `company_id`**; tidak ada definisi keanggotaan grup. Siapa pun dengan role level 1 + GLOBAL otomatis melihat **seluruh** perusahaan di database.
* Konsekuensi: grup tidak bisa dibatasi (mis. PT A & PT B satu grup, PT C grup lain), dan tidak ada laporan konsolidasi resmi.

### 4.4 Shareholder & Ownership + Period

**Ada:** tidak ada.

**Bukti:** pencarian `shareholder|ownership|pemegang saham|kepemilikan|equity_holder|nci|non.?controlling` pada seluruh repo → **nol** definisi tabel/kolom. Tidak ada tabel di `model/models.py` maupun di file migrasi.

**Batasan:** kepemilikan tidak dapat direpresentasikan sama sekali; karenanya NCI, akuisisi, divestasi, dan konsolidasi berbasis persentase tidak mungkin dihitung.

### 4.5 Intercompany

**Ada:** tidak ada penanda intercompany.

**Bukti:**

* `Partner` tidak punya relasi ke `Company` (hanya `is_customer`/`is_vendor`, `tax_id`, `credit_limit`, `payment_term_days`, `is_active`) → **entitas grup tidak dapat didaftarkan sebagai pelanggan/supplier internal secara terstruktur**: `model/models.py:532-552`.
* Tidak ada kolom `is_intercompany`, `counterparty_company_id`, atau tabel `intercompany_transactions` di seluruh model/migrasi.
* Dokumen penjualan/pembelian/jurnal tidak menyimpan entitas lawan: `model/models.py:1001-1028` (SalesOrder), `model/models.py:1157-1180` (JournalEntry).

**Batasan:** eliminasi intercompany tidak dapat diotomasi; laporan grup **double counting** jika entitas saling bertransaksi (lihat 4.8).

### 4.6 Consolidation

**Ada:** agregasi saldo per akun dalam scope.

**Bukti:** `modules/accounting/financial_report/financial_report_logic.py:71-118` — laporan membangun baris per akun dari `get_account_balance` untuk seluruh entitas dalam scope (`apply_with_shared` pada COA di baris 76, saldo per akun di baris 88); `modules/accounting/accounting_service.py:43-76` — `get_account_balance` hanya memfilter `JournalEntry.status == DONE` + `scope.apply(...)`; tidak ada dimensi grup/eliminasi.

**Batasan:**

* Tidak ada **jurnal eliminasi**, **penyesuaian NCI**, atau **jurnal penyesuaian konsolidasi**.
* Tidak ada **mapping COA antar-entitas**: COA bersifat per-company dengan baris template bersama (`company_id IS NULL`), sehingga laporan grup mengandalkan **kode akun identik** di semua entitas — rapuh dan tidak dapat menangani perbedaan COA.
* Tidak ada tanda "periode konsolidasi" atau "status konsolidasi".
* Tidak ada **translasi mata uang**; penjumlahan lintas mata uang dilakukan apa adanya.


### 4.7 Context Access (scoping) — mekanisme inti

**Ada (kekuatan utama repo ini):**

* `AccessScope` sebagai objek konteks: `for_company`, `for_branch`, `for_all_companies`, `unresolved`.
* `apply(query, model)` → filter `company_id`/`branch_id`; `apply_with_shared` → entitas aktif + baris `company_id IS NULL` (dipakai COA).
* `stamp()` → mengisi `company_id`/`branch_id` saat insert; `require_branch()` → menolak operasi tulis tanpa cabang aktif.
* `BaseLogic` menerima `scope` dan `_mutate` melakukan commit/refresh; `scope_from_location` membangun scope dari konteks UI.
* Model memakai `BranchScopedMixin` (company_id nullable, branch_id nullable, **composite FK** `(branch_id, company_id) → branches`).

**Bukti:** `core/access_scope.py:27-190`; `model/models.py:313-341`; `core/base_logic.py`.

**Lubang yang ditemukan:**

1. **Fail-open default**: `AccessScope.unresolved()` menghasilkan `is_unrestricted = True` → **tanpa filter**. Modul yang lupa diberi scope akan diam-diam melihat/menulis lintas entitas tanpa error. `core/access_scope.py:41-44, 89-99`.
2. **NULL = tak terlihat tapi tetap terhitung**: baris dengan `company_id NULL` (legacy, hasil backfill `c4f7b21d8e05`) **tersembunyi** di scope cabang tetapi **ikut terjumlah** di scope konsolidasi (`is_consolidated`) → laporan tidak konsisten antar-level.
3. **Modul yang tidak memakai scope sama sekali**:
   * Dashboard: seluruh query agregat tanpa filter entitas (`modules/dashboard/dashboard_logic.py`, `DashboardContext` hanya berisi user/profil/tanggal).
   * Master gudang: `modules/master_data/warehouse/warehouse_logic.py` memuat semua gudang lintas entitas.
   * Dropdown gudang di sales/purchasing/inventory: `modules/sales/sales_service.py:50-52`, `modules/purchasing/purchasing_service.py:50-52`, `modules/inventory/stock_move/stock_move_logic.py` (pemuatan gudang).
   * Master Partner/Product/UoM/Category: memang global (lihat 4.10).
4. **Stamping tidak wajib**: `stamp()` mengembalikan `None` bila scope unrestricted/tanpa entitas; insert tetap berhasil (kolom nullable) → data "yatim" dapat lahir dari jalur mana pun.

### 4.8 Pelaporan keuangan & risiko double counting

**Ada:**

* Jurnal umum manual (`JournalEntry` + lines, debit/kredit, harus seimbang) — `modules/accounting/journal/journal_logic.py:85-105`.
* Buku besar per akun & neraca saldo per entitas/cabang melalui `scope.apply(JournalEntry)`.
* Laporan keuangan (**neraca + laba rugi**, lihat docstring `financial_report_logic.py:49`) dari saldo akun dalam scope.

**Bukti:** `modules/accounting/accounting_service.py:43-86`; `modules/accounting/financial_report/financial_report_logic.py:71-118`; `modules/accounting/journal/journal_logic.py`.

**Temuan:**

1. **Penjualan/pembelian/persediaan tidak otomatis membentuk jurnal.** `JournalEntry(...)` hanya dibuat di `journal_logic.py:99` (input manual). Tidak ada posting otomatis dari invoice, GRN, DO, atau stock move → laporan keuangan tidak merefleksikan transaksi operasional, dan P&L per entitas tidak dapat diandalkan tanpa entri manual.
2. **Konsolidasi = penjumlahan**, tanpa eliminasi akun intercompany → penjualan internal grup dihitung dua kali (pendapatan entitas penjual + beban entitas pembeli).
3. **Tidak ada dimensi cabang pada jurnal**: `JournalEntry` memakai `BranchScopedMixin` sehingga cabang tercatat, tetapi laporan konsolidasi per PT menjumlahkan seluruh cabang; tidak ada laporan laba-rugi per cabang sebagai profit center yang dijamin konsisten.
4. **Tidak ada pemetaan akun grup** (lihat 4.6).

### 4.9 Penomoran dokumen (entity-level numbering)

**Ada:**

* Tabel `document_sequences(id, branch_id NOT NULL, doc_type, prefix, next_number, ...)` dengan `UniqueConstraint(branch_id, doc_type)`.
* Model dokumen memakai `code` **unik global** (satu kolom `unique=True`) dan **diisi manual oleh pengguna**.

**Bukti:** `model/models.py:211-230` (`DocumentSequence`); `model/models.py:1006` (SalesOrder), `:1056` (DeliveryOrder), `:1103` (CustomerInvoice), `:661` (StockMove), `:1162` (JournalEntry), dst.; `modules/sales/sales_order/sales_order_logic.py:115` (kode dari input user, validasi duplikat global); `modules/inventory/stock_move/stock_move_logic.py:111-144`; tabel `document_sequences` dibuat di `alembic/versions/0fef682f46ab_initial_erp_tables.py:54` dan diubah menjadi per-cabang di `alembic/versions/b2d5a71f9c38_branch_and_access_tables.py:95-113` — **tidak ada pemakaian di kode aplikasi**.

**Temuan:**

* **Tidak ada penomoran per entitas/cabang**: dokumen PT A dan PT B berbagi satu ruang nomor global. Untuk grup usaha ini praktis salah (setiap entitas butuh seri sendiri, sering dipisah per tahun/pajak).
* **Tabel `document_sequences` = dead schema**: dibuat migrasi, tidak pernah dibaca/ditulis kode.
* **Nomor bergantung pada input manual**: tidak ada jaminan format, celah, atau urutan; `unique=True` hanya mencegah duplikat persis.
* **Kode turunan** (`GRN-{receipt.code}`, `DO-{order.code}`, `ADJ-{opname.code}`) mewarisi kelemahan ini.


### 4.10 Master data: milik siapa?

| Master | Cakupan | Bukti |
|---|---|---|
| Company | global (admin) | `model/models.py:267-288` |
| Branch | per company | `model/models.py:291-310` |
| Warehouse | per company, opsional per branch | `model/models.py:503-529` |
| Chart of Accounts | per company **+ template `company_id IS NULL`** | `model/models.py:569-590`, `core/access_scope.py:107-121` |
| Partner (customer+vendor) | **global**, kode & `tax_id` unik global | `model/models.py:532-552` |
| Product/Category/UoM | **global**, SKU/kode unik global | `model/models.py:555-648` |
| User | per entitas via assignment (bukan via kolom) | `model/models.py:390-427` |

**Temuan:**

* Partner & Product bersifat **shared lintas entitas**. Untuk grup usaha ini berarti: `credit_limit`, `payment_term_days`, harga default, dan status aktif **berlaku untuk semua PT** — tidak ada kontrol kredit per entitas, dan satu entitas dapat mengubah data yang dipakai entitas lain.
* Nama pelanggan/supplier **internal grup** tidak dibedakan dari pihak ketiga → tidak bisa dipakai untuk deteksi intercompany.
* COA punya mekanisme template (bagus), tetapi **tidak ada kewajiban** setiap entitas memiliki COA lengkap; akun bisa hanya berasal dari template global, sehingga perubahan template berdampak lintas entitas.
* `companies.tax_id` unik global → **satu NPWP tidak boleh dipakai dua entitas**, sementara NPWP cabang (NITKU) tidak dimodelkan sama sekali.

### 4.11 Multi-Currency / FX

**Ada:** hanya `companies.currency_code` (String, default `IDR`) — `model/models.py:281-283`.

**Tidak ada:**

* Tabel mata uang & kurs (`currencies`, `exchange_rates`).
* Kolom mata uang pada dokumen/baris (SO, PO, invoice, jurnal) atau kolom nilai dasar (`amount_base`/`amount_idr`).
* Logika konversi/translasi/revaluasi.
* Rounding policy per mata uang.

**Bukti:** pencarian `currency`, `kurs`, `exchange`, `fx`, `rate` di `model/`, `modules/`, `core/` → hanya `currency_code` pada `Company`, format `Rp` pada dashboard (`modules/dashboard/dashboard_logic.py:88-91`), dan kolom harga bertipe `Numeric(18,4)` tanpa mata uang (`model/models.py:1043-1045`).

**Dampak:** selama semua entitas IDR, tidak terasa; begitu ada entitas USD/SGD, laporan grup **menjumlahkan angka beda mata uang** dan tidak ada jejak audit kurs.

### 4.12 Fiscal Period & Closing

**Ada:** tidak ada.

**Bukti:** pencarian `fiscal|periode|tutup buku|closing|period_lock|is_closed` di seluruh repo → **nol hasil**. Tanggal dokumen hanya `Date` tanpa validasi periode (`model/models.py:1007`, `:1163`). Status dokumen hanya `DRAFT/SUBMITTED/APPROVED/PARTIAL/DONE/CANCELLED` (`model/models.py:71-78`).

**Dampak:**

* Tidak ada **soft close** (entitas mengunci periodenya) maupun **hard close** (grup mengunci setelah konsolidasi) → konsep "closing 2 level" tidak dapat dibangun tanpa skema baru.
* Backdated entry bebas masuk ke periode yang sudah dilaporkan → laporan entitas & grup dapat berubah retroaktif tanpa kontrol.
* Karena tidak ada periode, tidak ada pula "saldo awal tahun" yang terkunci.


### 4.13 Governance: peran, approval, audit trail

**Ada:**

* Role + permission granular (`core/permissions.py`); role bawaan `admin` (level 1, GLOBAL), `manager` (level 3, BRANCH), `kasir` (level 4, BRANCH) — tidak ada role bawaan level COMPANY (`core/seed.py:17-22`).
* Assignment scope user: `UserAssignment(user_id, scope_type, company_id, branch_id, ...)` — sumber kebenaran baru, sementara tabel legacy `user_company_access`/`user_branch_access` masih ada.
* `AuditMixin` (id, is_active, created_at, updated_at, **created_by_id**) pada model transaksi.
* Tabel `audit_logs` (`AuditLog`).

**Bukti:** `model/models.py:44-63` (`AuditMixin`), `model/models.py:233-259` (`AuditLog`), `model/models.py:344-427` (akses legacy + assignment), `alembic/versions/a6c21e90bd34_user_scope_assignments.py`, `core/permissions.py`.

**Temuan:**

1. **Jejak audit praktis kosong**: `AuditLog` **tidak pernah ditulis** (tidak ada pemanggilan `AuditLog(...)` di modul), dan `created_by_id` **tidak pernah diisi** (tidak ada penulisan `created_by_id` di `modules/` maupun `core/`). Yang tersisa hanya `created_at`/`updated_at`.
2. **Tidak ada alur approval**: status `SUBMITTED`/`APPROVED`/`PARTIAL` **tidak pernah di-set** oleh modul mana pun (hanya dibaca dashboard sebagai "open"). Proses bisnis melompat `DRAFT → DONE` lewat `validate_*` oleh satu orang (`goods_receipt_logic.py:141`, `delivery_order_logic.py:142`, `stock_opname_logic.py:129`) → tidak ada segresi tugas (four-eyes) di dalam entitas, apalagi antar-entitas.
3. **Otoritas lintas entitas berbasis peran, bukan keanggotaan**: `is_holding_admin` = role level 1 **dan** akses scope GLOBAL; superadmin bypass total. Tidak ada konsep "direktur grup hanya untuk grup X".
4. **Dua sumber kebenaran akses**: tabel legacy `user_company_access`/`user_branch_access` **dan** `user_assignments`; migrasi menyatakan legacy ditinggalkan, tetapi `company_logic.py:291-320` masih membacanya.
5. **Data master dapat berubah tanpa jejak**: `code`, `tax_id`, `address`, `currency_code`, dan `is_active` perusahaan dapat diubah tanpa audit log (`company_logic.py:160-193`); perubahan hanya tercatat pada `updated_at`.

### 4.14 Kesehatan migrasi & konsistensi skema

**Temuan:**

* **Dua root migrasi → 2 head.** Hasil `python -m alembic heads`:
  ```
  0001_baseline (head)
  c4f7b21d8e05 (head)
  ```
  Rantai lama: `0fef682f46ab → bb72c5290238 → 9c51c3472398 → ad3c630f2d37 → b8ad897aea84 → b2d5a71f9c38 → a6c21e90bd34 → c4f7b21d8e05`. Rantai kedua: `0001_baseline` dengan `down_revision = None`. Dua root membuat `alembic upgrade head` ambigu/gagal dan berisiko menghasilkan skema divergen.
* `0001_baseline.py` berstatus **untracked** dan **menduplikasi** tabel yang sudah dibuat rantai lama — contoh `document_sequences` dibuat di `0001_baseline.py:173` **dan** `0fef682f46ab_initial_erp_tables.py:54`.
* **Tipe khusus PostgreSQL** (`postgresql.UUID`) dipakai di migrasi (mis. `b2d5a71f9c38:98`), sementara `core/database.py:15-20` mewajibkan `DATABASE_URL` PostgreSQL — tidak ada jalur SQLite yang sah (file `database.db` kosong/tidak dipakai).
* **Backfill `company_id`** (`c4f7b21d8e05`) membuat kolom nullable dan mengisi data lama dari cabang; hasilnya baris `company_id IS NULL` tetap mungkin ada dan berperilaku asimetris (lihat 4.7).
* **Tidak ada `create_all`** di repo: skema hanya terbentuk lewat Alembic — benar secara praktik, tetapi berarti kesehatan rantai migrasi adalah **prasyarat** menjalankan aplikasi.



---

## 5. Tabel Pemetaan Model (Konsep → Kondisi → Bukti)

| # | Konsep | Status | Bukti utama | Catatan |
|---|--------|--------|-------------|---------|
| 1 | **Legal Entity** | ⚠️ Sebagian | `model/models.py:267-288`; `core/access_scope.py:51-64` | `companies` ada & jadi scope utama, tetapi atribut legal minim dan tidak dapat menjadi anak dari entitas lain |
| 2 | **Operational Unit** | ✅ Ada | `model/models.py:291-310` (branches), `:503-529` (warehouses); `app_main_coordinator.py:445-460` | Cabang & gudang terikat entitas; **tidak** ada divisi/cost center |
| 3 | **Reporting Group** | ❌ Tidak ada | `core/seed.py:17-22`; `app_main_coordinator.py:345-357`; `access_scope.py:73-78` | "Konsolidasi Grup" = filter `company_id` dihapus; tidak ada tabel grup/keanggotaan |
| 4 | **Shareholder** | ❌ Tidak ada | grep `shareholder/pemegang saham/ownership` → 0 hasil; tidak ada tabel di `model/` & `alembic/` | Kepemilikan tidak dapat dicatat |
| 5 | **Ownership + Period** | ❌ Tidak ada | idem (4) | Tidak ada `effective_from/to`; tidak ada histori akuisisi/divestasi |
| 6 | **Intercompany** | ❌ Tidak ada | `model/models.py:532-552` (Partner tanpa `company_id`); `:1001-1028`; `:1157-1171` | Entitas grup tidak dapat ditandai sebagai counterparty internal; tidak ada flag/akun pasangan |
| 7 | **Consolidation (eliminasi/NCI/translasi)** | ❌ Tidak ada | `financial_report_logic.py:71-118`; `accounting_service.py:43-76` | Hanya penjumlahan saldo per kode akun; tanpa jurnal eliminasi, NCI, mapping COA, translasi |
| 8 | **Closing 2-level** | ❌ Tidak ada | grep `fiscal/periode/closing/period_lock` → 0 hasil; `models.py:71-78` | Tidak ada periode fiskal, lock, maupun saldo awal terkunci |
| 9 | **Multi-Currency** | ⚠️ Hanya label | `model/models.py:278-280`; `dashboard_logic.py:88-91` | `currency_code` tidak dipakai di transaksi; tidak ada kurs/nilai dasar |
| 10 | **Context Access** | ✅ Ada (berlubang) | `core/access_scope.py:27-190`; `model/models.py:313-341`; `core/permissions.py` | Fail-open `unresolved()`, dashboard & master gudang tanpa scope, referensi gudang lintas entitas tidak dijaga |

### 5.1 Dimensi multi-entitas tambahan (di luar 10 konsep)

| Dimensi | Kondisi | Bukti |
|---|---|---|
| Isolasi data operasional | ✅ via `company_id`/`branch_id` + composite FK | `models.py:313-341` |
| Stamping otomatis baris baru | ⚠️ manual (`**self.scope.stamp()`), tidak dipaksa | `sales_order_logic.py:122`, `journal_logic.py:99-100` |
| Penomoran per entitas | ❌ manual + unik global; `document_sequences` tidak dipakai | `models.py:661-1162` (12 kolom `code` `unique=True`), `models.py:211-230` |
| Master data | ❌ Partner/Product global | `models.py:532-648` |
| COA | ⚠️ per entitas + template global | `models.py:569-590` |
| Referensi lintas entitas | ❌ tidak dijaga (FK tunggal ke `warehouses.id`) | `models.py:665-670`, `:1011-1013`; `sales_order_logic.py:113-114` |
| Autorisasi antar entitas | ⚠️ berbasis role level, bukan membership grup | `permissions.py` (`is_holding_admin`), `seed.py:17-22` |
| Jejak audit | ❌ `AuditLog` tidak dipakai, `created_by_id` tidak diisi | `models.py:44-63`, `:233-259` |

---

## 6. Anti-Pattern Checklist

Legenda: **P0** = merusak integritas data multi-entitas sekarang; **P1** = menghalangi kebutuhan grup; **P2** = risiko/utang teknis.

| # | Sev | Anti-pattern | Bukti | Dampak |
|---|-----|--------------|-------|--------|
| A1 | **P0** | Stock move turunan dibuat **tanpa** `company_id`/`branch_id` | `goods_receipt_logic.py:149-156`; `delivery_order_logic.py:159-166`; `stock_opname_logic.py:141-148` | Baris yatim: tak terlihat di scope cabang, ikut di konsolidasi → stok per entitas salah, rekonsiliasi mustahil |
| A2 | **P0** | Validasi stok tidak memakai scope | `delivery_order_logic.py:152` (`get_on_hand(session, product, warehouse)`) | DO dapat memakai stok milik entitas/cabang lain |
| A3 | **P0** | Tidak ada guard referensi lintas entitas (dokumen ↔ gudang/partner) | `models.py:665-670`, `:1011-1013`; `sales_order_logic.py:111-114` (`session.get(Warehouse, id)` tanpa cek company) | Dokumen PT A dapat menunjuk gudang PT B; data antar-entitas tercampur tanpa error |
| A4 | **P0** | Master data global tanpa pemilik entitas | `models.py:532-552` (Partner), `:593-648` (Product/Category), `:555-566` (UoM) | Perubahan satu entitas berdampak ke semua; credit limit & termin bersama; tidak ada penanda pelanggan internal |
| A5 | **P0** | Dashboard tanpa scope apa pun | `dashboard_logic.py:65-73` dan seluruh builder metrik | Metrik global (user, penjualan, stok) terekspos ke semua pengguna |
| A6 | **P1** | "Konsolidasi Grup" hanya penghapusan filter | `access_scope.py:73-78`; `app_main_coordinator.py:350-357` | Label menyesatkan; laporan grup menjumlahkan entitas tanpa eliminasi/kurs → potensi double counting |
| A7 | **P1** | Tidak ada grup/holding/ownership | (lihat §5 baris 3–5) | Konsolidasi resmi, NCI, dan laporan pemegang saham tidak mungkin dibangun |
| A8 | **P1** | Tidak ada penanda intercompany | `models.py:532-552`, `:1157-1171` | Eliminasi transaksi internal tidak dapat diotomasi |
| A9 | **P1** | Tidak ada periode fiskal / lock | grep nol hasil; `models.py:71-78` | Backdated posting bebas; laporan dapat berubah retroaktif; tidak ada dasar closing 2 level |
| A10 | **P1** | Penomoran manual + unik global, `document_sequences` mati | 12 kolom `code unique=True` (`models.py:661…1162`); `sales_order_logic.py:105-116`; `models.py:211-230` | Tidak ada seri per entitas/cabang/tahun; risiko duplikasi & salah input; tidak dapat diaudit per entitas |
| A11 | **P1** | Multi-currency hanya label | `models.py:278-280`; harga `Numeric(18,4)` tanpa mata uang (`models.py:1043-1045`) | Entitas beda mata uang tidak dapat digabung; tidak ada jejak kurs |
| A12 | **P1** | Tidak ada posting otomatis ke GL | `JournalEntry` hanya dibuat di `journal_logic.py:99` | Laporan keuangan terpisah dari operasi; P&L per entitas tidak andal |
| A13 | **P2** | Scope fail-open (`unresolved`) | `access_scope.py:41-44`, `:89-105` | Modul baru/refactor yang lupa pass scope → tidak ada isolasi, tanpa error |
| A14 | **P2** | Scope nullable + FK komposit nullable → baris `NULL` ambigu | `models.py:313-341`; migrasi `c4f7b21d8e05` | Baris yatim tak terlihat di cabang tetapi terjumlah di konsolidasi |
| A15 | **P2** | Master gudang & dropdown gudang lintas entitas | `warehouse_logic.py` (memuat semua); `sales_service.py:50-52`; `purchasing_service.py:50-52` | Pilihan gudang perusahaan lain muncul; mempermudah A3 |
| A16 | **P2** | Tidak ada approval/SoD; otoritas lintas entitas dari role | `dashboard_logic.py:48-62`; `validate_*` di GRN/DO/Opname; `permissions.py` | Tidak ada four-eyes; satu role dapat menguasai semua entitas |
| A17 | **P2** | Audit trail kosong | `AuditLog` tak pernah ditulis; `created_by_id` tak pernah diisi | Tidak dapat menjawab "siapa mengubah apa" — masalah tata kelola grup |
| A18 | **P2** | Dua head migrasi + baseline untracked yang menduplikasi skema | `alembic heads` = 2 head; `0001_baseline.py:173` vs `0fef682f46ab:54` | `upgrade head` gagal/ambigu; risiko skema divergen antar-environment |
| A19 | **P2** | Dua sumber kebenaran hak akses (legacy + assignment) | `models.py:344-427`; `company_logic.py:291-320` | Potensi konflik hak akses dan bug "user tidak melihat PT padahal punya assignment" |
| A20 | **P2** | Hapus perusahaan men-*cascade* COA & assignment | `models.py:575-577` (`ondelete="CASCADE"`), `:286-288` | Menghapus entitas dapat menghapus jejak akuntansi (dibatasi FK jurnal, tetapi tetap berisiko) |


---

## 7. Klasifikasi Model Saat Ini

### 7.1 Label klasifikasi

> **Multi-Company Flat + Branch (single-tier), dengan master data global dan context-scoped access — belum Group/Holding, belum Consolidation-grade.**

Padanan istilah: *multi-tenant by row (`company_id`) dengan sub-tenant (`branch_id`)*, tanpa hierarki entitas dan tanpa dimensi kepemilikan.

### 7.2 Justifikasi (berbasis bukti)

| Kriteria pembeda | Multi-Company Flat + Branch (kondisi repo) | Bukti |
|---|---|---|
| Ada >1 entitas hukum dalam satu database? | **Ya**, satu tabel `companies` datar (tanpa parent) | `models.py:267-288` |
| Entitas diisolasi per baris (row-level tenancy)? | **Ya**, `company_id` di semua tabel operasional | `models.py:313-341` |
| Ada sub-unit operasional? | **Ya**: `branches` (wajib milik company) & `warehouses` (opsional per branch) | `models.py:291-310`, `:503-529` |
| Scope dipaksakan oleh mesin, bukan disiplin? | **Sebagian**: `AccessScope.apply/stamp`, tetapi fail-open & tidak semua modul memakainya | `access_scope.py:41-44`, `dashboard_logic.py` |
| Ada hierarki entitas (holding → anak → cucu)? | **Tidak** | `models.py:267-288` (tanpa `parent_company_id`) |
| Ada kepemilikan saham & periodenya? | **Tidak** | grep nol hasil |
| Ada identifikasi & eliminasi intercompany? | **Tidak** | `models.py:532-552`, `financial_report_logic.py:71-118` |
| Ada konsolidasi (NCI, mapping COA, kurs)? | **Tidak** | `financial_report_logic.py:71-118` |
| Ada tutup buku 2 level? | **Tidak** | grep nol hasil |
| Multi-currency nyata? | **Tidak** (hanya label `currency_code`) | `models.py:278-280` |

### 7.3 Mengapa BUKAN label lain

* **BUKAN single-entity**: ada tabel `companies` + `branch_id` + scope + isolasi baris.
* **BUKAN "Multi-Company + Group/Holding"**: tidak ada entitas grup, tidak ada relasi induk–anak, tidak ada keanggotaan grup. "Holding" hanyalah nama role (level 1 GLOBAL).
* **BUKAN "Consolidation-ready"**: konsolidasi memerlukan ownership, intercompany, mapping COA, eliminasi, dan translasi — keempatnya tidak ada. Yang ada hanya `SUM` saldo per akun di seluruh entitas.
* **BUKAN "Branch = entitas"**: cabang tidak punya NPWP/laporan sendiri dan selalu terikat `company_id`; jadi percabangan 2 level (company → branch) sesuai "Multi-Company + Branch".

### 7.4 Konsekuensi praktis dari klasifikasi ini

1. Repo **sudah layak** untuk beberapa PT dengan pembukuan terpisah dan pelaporan per PT **selama** (a) semua orang tahu master data dibagi, dan (b) laporan grup hanya dipakai sebagai *management view*, bukan laporan konsolidasi resmi.
2. Repo **belum layak** untuk: laporan konsolidasi (PSAK 65/IFRS 10), kepemilikan saham & NCI, transaksi antar-entitas dengan eliminasi, tutup buku bertingkat, atau entitas dengan mata uang berbeda.
3. Ada **cacat integritas** (A1–A5) yang membuat klaim "multi-company" belum sepenuhnya benar hari ini: data stok, dashboard, dan referensi gudang masih bocor antar-entitas.


---

## 8. Gap terhadap Model Target (Group / Consolidation-grade)

Tabel ini **memetakan jarak** dari kondisi saat ini ke model target yang biasanya diminta grup usaha. Kolom "Target" sengaja dinyatakan secara konseptual (bukan desain tabel), karena desain belum disetujui.

| Area | Kebutuhan model target | Kondisi sekarang | Gap | Risiko jika dibiarkan | Prioritas |
|---|---|---|---|---|---|
| Entitas & hierarki | Entitas hukum dapat punya induk & level | `companies` datar, tanpa `parent` | Tidak ada hierarki entitas | Tidak bisa membentuk grup; tidak bisa membatasi "grup X" | Tinggi |
| Grup pelaporan | Objek grup + keanggotaan entitas | "Holding" = role level 1 + GLOBAL | Tidak ada objek grup | Siapa pun ber-role holding melihat semua PT; tidak ada grup terbatas | Tinggi |
| Kepemilikan | Shareholder + % + periode berlaku | Tidak ada | Tidak ada data kepemilikan | NCI, akuisisi, divestasi, laporan pemegang saham mustahil | Tinggi |
| Intercompany | Penanda counterparty internal + akun pasangan | Partner global tanpa relasi ke `companies` | Tidak ada penanda/akun intercompany | Penjualan internal dihitung dua kali di laporan grup | Tinggi |
| Konsolidasi | Jurnal eliminasi, penyesuaian NCI, mapping COA | `SUM` saldo per kode akun | Tidak ada mesin & data pendukung | Laporan grup tidak dapat diaudit / tidak sesuai standar | Tinggi |
| Mata uang | Kurs per tanggal, nilai transaksi + nilai dasar, translasi | `companies.currency_code` saja | Tidak ada kurs & nilai dasar | Entitas beda mata uang tidak dapat digabung | Sedang–Tinggi |
| Periode & closing | Periode fiskal, soft close entitas, hard close grup | Tidak ada periode & lock | Tidak ada dasar closing 2 level | Backdated entry mengubah laporan yang sudah terbit | Tinggi |
| Penomoran | Seri per entitas/cabang/tahun, otomatis | Manual, unik global; `document_sequences` mati | Tidak ada seri per entitas | Nomor tidak mencerminkan entitas; rawan duplikasi/salah input | Sedang |
| Master data | Kepemilikan data (global vs per entitas) eksplisit | Semua global (kecuali gudang & COA) | Tidak ada kebijakan kepemilikan master | Perubahan lintas entitas tak terkendali; kredit & harga bercampur | Sedang |
| Akses & approval | Membership grup + four-eyes per entitas | Role level + scope; tanpa approval | Tidak ada approval & pemisahan tugas | Penyalahgunaan wewenang lintas entitas | Sedang |
| Audit trail | Log perubahan & siapa melakukannya | `AuditLog` kosong, `created_by_id` kosong | Tidak ada jejak audit efektif | Tidak dapat menjawab pertanyaan auditor | Sedang |
| Integritas referensi | Dokumen hanya boleh menunjuk master entitas yang sama | FK tunggal, dropdown global | Tidak ada guard lintas entitas | Data antar-entitas tercampur (A1–A5) | **Tinggi (P0)** |
| Kesehatan migrasi | Satu head, riwayat konsisten | 2 head, baseline untracked duplikat | Rantai migrasi ambigu | Deploy gagal / skema divergen | Sedang |


---

## 9. Area Belum Terverifikasi, Rekomendasi Awal & Pertanyaan Klarifikasi

### 9.1 Area yang belum dapat diverifikasi dalam audit ini

| # | Area | Alasan belum terverifikasi | Cara verifikasi yang disarankan (read-only) |
|---|---|---|---|
| U1 | Perilaku runtime isolasi data | Tidak ada test suite; tidak ada data di `database.db`; tidak ada koneksi ke PostgreSQL | Menyiapkan DB uji + skrip read-only yang membuat 2 PT × 2 cabang, lalu memeriksa hasil `apply()`/`stamp()` |
| U2 | Distribusi baris `company_id IS NULL` di data nyata | Tidak ada akses data produksi (audit read-only kode) | Query agregat `count(*) where company_id is null` per tabel (hanya baca) |
| U3 | Apakah dokumen nyata benar-benar mencampur entitas (A3) | Butuh data & constraint check | Query: join dokumen ↔ `warehouses` cek `doc.company_id <> wh.company_id` |
| U4 | Dampak riil A1 (stock move yatim) terhadap saldo stok | Butuh data | Query stok per gudang vs jumlah `stock_moves` ber-`company_id` |
| U5 | Skema aktual DB vs model | Butuh koneksi DB | `alembic current`, `alembic check`, atau `pg_dump --schema-only` |
| U6 | Rencana bisnis grup (kebutuhan konsolidasi) | Tidak ada dokumen requirement di repo | Wawancara pemilik proses (lihat 9.3) |
| U7 | Kebutuhan pajak per cabang (NITKU/PPN) | Tidak ada modul pajak & tidak ada dokumen | Konfirmasi ke tim pajak/akuntan |
| U8 | Kinerja query scope (`company_id` index) | Tidak ada `EXPLAIN` (butuh DB) | `EXPLAIN ANALYZE` pada query laporan utama |

### 9.2 Rekomendasi awal (konseptual — belum berupa desain refactor)

**R0 — Jangan refactor sebelum keputusan model target.** Perubahan skema untuk "grup" sangat berbeda antara *management view* dan *laporan konsolidasi resmi*; salah memilih target akan menggandakan pekerjaan.

**R1 — Perbaiki integritas multi-entitas (P0) lebih dulu, terlepas dari target akhir.** Ini bug, bukan fitur baru:
* A1: pastikan setiap baris stok turunan mewarisi entitas/cabang dokumen sumber.
* A2: validasi stok & mutasi memakai scope aktif.
* A3: tolak referensi master lintas entitas (gudang/partner) pada dokumen.
* A4/A5: beri keputusan eksplisit untuk master data (global vs per entitas) dan scope-kan dashboard.

**R2 — Tetapkan kebijakan penomoran sekarang** (per entitas / per cabang / per entitas+cabang+tahun) karena penomoran bersifat *sulit diubah setelah ada data*. Tabel `document_sequences` yang sudah ada dapat menjadi bahan, tetapi belum tentu kuncinya sesuai (saat ini `branch_id NOT NULL`, bukan `company_id`).

**R3 — Rapikan rantai migrasi (A18)** sebelum perubahan skema besar: satukan ke satu head, putuskan apakah `0001_baseline` dipertahankan atau dibuang, dan pastikan environment uji dapat `upgrade head` dari nol.

**R4 — Lengkapi fondasi tata kelola** yang dibutuhkan apa pun model targetnya: isi `created_by_id`/`AuditLog`, aktifkan alur approval (minimal status `SUBMITTED → APPROVED → DONE`), dan tetapkan satu sumber kebenaran hak akses (legacy vs assignment).

**R5 — Jika target memang grup/konsolidasi**, siapkan *prasyarat* secara berurutan: objek grup & keanggotaan → kepemilikan + periode → penanda & akun intercompany → periode fiskal + closing 2 level → mapping COA → mesin eliminasi/NCI → (bila perlu) kurs & translasi. Urutan ini tidak boleh dibalik: konsolidasi tanpa kepemilikan/intercompany hanya akan menghasilkan angka yang salah dengan tampilan rapi.

**R6 — Perjelas istilah di UI.** Label "Semua PT (Konsolidasi Grup)" saat ini menyiratkan laporan konsolidasi; sebaiknya dibedakan antara *tampilan gabungan manajemen* dan *laporan konsolidasi* (yang belum ada).


### 9.3 Pertanyaan klarifikasi (dibutuhkan sebelum desain)

1. **Target pelaporan grup**: apakah perlu *laporan konsolidasi resmi* (PSAK 65/IFRS 10), atau cukup *tampilan gabungan manajemen*? Ini menentukan apakah ownership/intercompany/eliminasi wajib.
2. **Struktur kepemilikan**: berapa entitas dan berapa persentase kepemilikan? Apakah ada entitas anak sebagian (NCI), asosiasi, atau ventura bersama?
3. **Perubahan kepemilikan**: apakah persentase berubah dari waktu ke waktu (akuisisi/divestasi) sehingga perlu ownership per periode?
4. **Intercompany**: apakah entitas saling bertransaksi (jual-beli, pinjaman, alokasi biaya)? Apakah perlu eliminasi otomatis, atau cukup *flag* untuk dieliminasi manual?
5. **Mata uang**: apakah semua entitas IDR, atau ada USD/SGD? Jika ada, apakah perlu translasi laporan (kurs penutupan/rata-rata) atau cukup kurs transaksi?
6. **Closing**: apakah perlu tutup buku 2 level (soft close per entitas → lock grup)? Siapa yang berwenang membuka kembali periode?
7. **Master data**: produk/pelanggan/supplier harus **dibagi seluruh grup** (shared) atau **milik entitas** masing-masing (dengan kemungkinan duplikat)? Bagaimana kebijakan credit limit lintas entitas?
8. **Penomoran**: seri per entitas, per cabang, atau per entitas+cabang+tahun? Apakah nomor harus mengikuti format dokumen pajak/faktur?
9. **Pajak**: apakah perlu NPWP per cabang (NITKU) dan laporan PPN/PPh per entitas/cabang?
10. **Tata kelola akses**: apakah role level 1 GLOBAL tetap boleh melihat **semua** PT tanpa assignment, atau harus dibatasi per grup? Apakah perlu approval berjenjang (four-eyes) di dalam entitas?
11. **Migrasi**: apakah `alembic/versions/0001_baseline.py` (untracked, squashed baseline) memang akan menggantikan rantai lama, atau dibuang? Perlu keputusan sebelum menyentuh skema.
12. **Data lama**: apakah ada data produksi dengan `company_id`/`branch_id` NULL (hasil backfill `c4f7b21d8e05`) yang harus dirapikan bersamaan?

### 9.4 Kesimpulan audit

* Audit **selesai** pada tingkat *static code & schema review*; **tidak ada** file kode, migrasi, atau data yang diubah.
* Kesimpulan utama: model saat ini = **Multi-Company Flat + Branch**, dengan context scoping yang layak tetapi **belum** memiliki fondasi grup/kepemilikan/konsolidasi/closing, dan masih memiliki **cacat integritas P0** yang membuat isolasi antar-entitas belum konsisten.
* Langkah berikutnya **menunggu persetujuan**: (a) jawaban atas pertanyaan 9.3, lalu (b) keputusan target model, baru (c) penyusunan desain refactor bertahap (skema, migrasi, API/logic, UI, pengujian).

---

## Lampiran A — Bukti perintah yang dijalankan

```text
python -m alembic heads
0001_baseline (head)
c4f7b21d8e05 (head)

python -m alembic history
<base> -> 0001_baseline (head), Baseline schema (single squashed revision).
a6c21e90bd34 -> c4f7b21d8e05 (head), Add company_id to branch-scoped operational tables.
b2d5a71f9c38 -> a6c21e90bd34, Add hierarchical roles and scoped user assignments.
b8ad897aea84 -> b2d5a71f9c38, Create branch and user access tables missing from the baseline.
ad3c630f2d37 -> b8ad897aea84, accounting_tables
9c51c3472398 -> ad3c630f2d37, sales_tables
bb72c5290238 -> 9c51c3472398, purchasing_tables
0fef682f46ab -> bb72c5290238, inventory_tables
<base> -> 0fef682f46ab, initial_erp_tables
```

Grep konsep (hasil relevan):

| Pola | Hasil |
|---|---|
| `fiscal\|periode\|tutup buku\|closing` | **0 hasil** |
| `shareholder\|ownership\|pemegang saham` | **0 hasil** |
| `intercompany\|elimination\|consolidat` (sebagai entitas/skema) | hanya label UI & docstring, tidak ada tabel/kolom |
| `DocumentSequence\|document_sequences\|next_number` | hanya `model/models.py:211-230` + file migrasi (**tidak dipakai kode aplikasi**) |
| `created_by_id` (penulisan) | **0 hasil** di `core/` & `modules/` |
| `JournalEntry(` | hanya `modules/accounting/journal/journal_logic.py:99` |
| `StockMove(` | `stock_move_logic.py:135`, `stock_opname_logic.py:141`, `goods_receipt_logic.py:149`, `delivery_order_logic.py:159` (tiga terakhir **tanpa** `**self.scope.stamp()`) |
| `unique=True` pada `model/models.py` | 12 kolom `code` dokumen (baris 661–1162) unik **global** |

> Catatan: semua temuan di laporan ini berasal dari pembacaan kode + riwayat migrasi. Tidak ada kesimpulan yang bergantung pada data produksi; area yang memerlukan data ditandai eksplisit di §9.1.

| Approval / SoD | ❌ `SUBMITTED`/`APPROVED` tidak pernah di-set | `dashboard_logic.py:48-62` (hanya dibaca); `validate_*` di GRN/DO/Opname |
