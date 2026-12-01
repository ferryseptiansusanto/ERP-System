---
disabled: true
---
# 41 — Testing Convention

## Framework & Tools

| Tool | Fungsi |
| --- | --- |
| `pytest` | Test runner |
| `pytest-cov` | Coverage report |
| `factory_boy` | Test data factory |
| `pytest-mock` | Mocking (jika perlu) |

## Coverage

- Minimal **80%** per modul baru.
- Test wajib untuk:
  - Logic (business rules).
  - Query (scoping, filter).
  - Ownership & consolidation (khusus ERP).
  - Migrasi (`upgrade` + `downgrade`).

## Jenis Test

### 1. Unit Test (Logic)

Test business logic tanpa database (atau dengan mock session).

    def test_calculate_effective_ownership():
        # A -> B 60%, B -> C 100%
        # Effective C = 60%
        result = calculate_effective_ownership(...)
        assert result == Decimal("60.000")

### 2. Integration Test (Database)

Test query & transaksi dengan database test (PostgreSQL test DB).

    def test_scope_apply_filters_by_company(db_session):
        scope = AccessScope(company_id=company_a_id)
        query = db_session.query(Product)
        result = scope.apply(query, Product).all()
        assert all(p.company_id == company_a_id for p in result)

### 3. E2E Test (UI / Coordinator)

Test alur dari View → Logic → State → render. Bisa pakai `flet` test runner
atau mock page.

    def test_product_create_flow(mock_page):
        coordinator = ProductCoordinator(page=mock_page)
        coordinator.logic.create_product(sku="P001", name="Test")
        assert coordinator.state.success_message != ""

## Struktur Folder

    tests/
    ├── conftest.py              # fixture: db_session, scope, user
    ├── factories/               # factory_boy factories
    │   ├── company_factory.py
    │   ├── product_factory.py
    │   └── user_factory.py
    ├── unit/                    # unit test (logic, tanpa DB)
    │   ├── test_ownership.py
    │   └── test_consolidation.py
    ├── integration/             # integration test (DB)
    │   ├── test_scoping.py
    │   └── test_intercompany.py
    └── e2e/                     # e2e test (coordinator)
        └── test_product_module.py

## Aturan

1. **Setiap task** wajib ada test (happy path + edge case + negative case).
2. **Test harus bisa jalan otomatis** (CI).
3. **Jangan skip test** — jika test gagal, fix dulu.
4. **Jangan hapus test** yang sudah ada tanpa alasan jelas.
5. **Test data** pakai factory, jangan hardcode.
6. **Database test** pakai PostgreSQL (bukan SQLite) agar konsisten.

## Contoh Fixture (`conftest.py`)

    import pytest
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from core.database import Base

    @pytest.fixture(scope="session")
    def engine():
        return create_engine("postgresql+psycopg://test:test@localhost/test_db")

    @pytest.fixture
    def db_session(engine):
        Base.metadata.create_all(engine)
        Session = sessionmaker(bind=engine)
        session = Session()
        yield session
        session.rollback()
        session.close()
        Base.metadata.drop_all(engine)

## Referensi

- `40-code-style.md` — error handling.
- `20-database.md` — session & scoping.