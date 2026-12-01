# ---- file: modules/master_data/product/product_logic.py ----
from __future__ import annotations
from uuid import UUID

import logging
from typing import TYPE_CHECKING, Callable, List, Optional

from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from core.base_logic import BaseLogic
from core.database import get_db_session
from core.parsing import parse_decimal
from model.models import Product, ProductCategory, UnitOfMeasure
from modules.master_data.product.product_state import (
    CategoryOption,
    ProductSnapshot,
    ProductState,
    UomOption,
)

if TYPE_CHECKING:
    from core.permissions import EffectivePermissions

logger = logging.getLogger(__name__)


class ProductLogic(BaseLogic):
    """Business logic and data access for the Product module."""

    module_id = "master_data_product"

    def __init__(
        self,
        state: ProductState,
        on_change: Callable[[], None],
        permissions: Optional["EffectivePermissions"] = None,
    ) -> None:
        super().__init__(state, on_change, permissions=permissions)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def refresh(self) -> None:
        """Load categories, units, and products from the database."""
        self.state.is_loading = True
        self._notify()
        try:
            with get_db_session() as session:
                self.state.categories = self._load_categories(session)
                self.state.uoms = self._load_uoms(session)
                self.state.products = self._load_products(session)
        except Exception:
            logger.exception("Failed to load product data")
            self.state.error_message = "Gagal memuat data master produk."
        finally:
            self.state.is_loading = False
        self._notify()

    def set_search(self, query: str) -> None:
        """Update the search filter and reload the product list."""
        self.state.search_query = (query or "").strip()
        self.refresh()

    def create_product(
        self,
        sku: str,
        name: str,
        description: str,
        category_id: Optional[UUID],
        uom_id: Optional[UUID],
        is_sellable: bool,
        is_purchasable: bool,
        standard_cost: str,
        sale_price: str,
        is_active: bool,
    ) -> None:
        sku = sku.strip()
        name = name.strip()
        description = description.strip()

        def mutate(session: Session) -> None:
            self._require("create")
            if not sku or not name:
                raise ValueError("SKU dan nama produk wajib diisi.")
            cost = parse_decimal(standard_cost, "Harga pokok")
            price = parse_decimal(sale_price, "Harga jual")
            if session.query(Product).filter(Product.sku == sku).first():
                raise ValueError(f"SKU '{sku}' sudah digunakan.")
            session.add(
                Product(
                    sku=sku,
                    name=name,
                    description=description or None,
                    category_id=category_id,
                    uom_id=uom_id,
                    is_sellable=is_sellable,
                    is_purchasable=is_purchasable,
                    standard_cost=cost,
                    sale_price=price,
                    is_active=is_active,
                )
            )

        self._mutate(mutate, f"Produk '{name}' berhasil ditambahkan.")

    def update_product(
        self,
        product_id: Optional[UUID],
        name: str,
        description: str,
        category_id: Optional[UUID],
        uom_id: Optional[UUID],
        is_sellable: bool,
        is_purchasable: bool,
        standard_cost: str,
        sale_price: str,
        is_active: bool,
    ) -> None:
        name = name.strip()
        description = description.strip()

        def mutate(session: Session) -> None:
            self._require("update")
            if not name:
                raise ValueError("Nama produk wajib diisi.")
            cost = parse_decimal(standard_cost, "Harga pokok")
            price = parse_decimal(sale_price, "Harga jual")
            product = self._get_product(session, product_id)
            product.name = name
            product.description = description or None
            product.category_id = category_id
            product.uom_id = uom_id
            product.is_sellable = is_sellable
            product.is_purchasable = is_purchasable
            product.standard_cost = cost
            product.sale_price = price
            product.is_active = is_active

        self._mutate(mutate, "Data produk berhasil diperbarui.")

    def delete_product(self, product_id: UUID) -> None:
        def mutate(session: Session) -> None:
            self._require("delete")
            product = self._get_product(session, product_id)
            session.delete(product)

        self._mutate(mutate, "Produk berhasil dihapus.")

    # ------------------------------------------------------------------
    # Data access helpers
    # ------------------------------------------------------------------
    def _load_products(self, session: Session) -> List[ProductSnapshot]:
        query = session.query(Product).options(
            joinedload(Product.category), joinedload(Product.uom)
        )
        search = self.state.search_query.strip()
        if search:
            like = f"%{search}%"
            query = query.filter(
                or_(
                    Product.sku.ilike(like),
                    Product.name.ilike(like),
                    Product.description.ilike(like),
                )
            )
        products = query.order_by(Product.name).all()
        return [self._to_snapshot(product) for product in products]

    def _load_categories(self, session: Session) -> List[CategoryOption]:
        categories = session.query(ProductCategory).order_by(ProductCategory.name).all()
        return [
            CategoryOption(id=category.id, code=category.code, name=category.name)
            for category in categories
        ]

    def _load_uoms(self, session: Session) -> List[UomOption]:
        uoms = session.query(UnitOfMeasure).order_by(UnitOfMeasure.name).all()
        return [
            UomOption(id=uom.id, code=uom.code, name=uom.name) for uom in uoms
        ]

    def _get_product(self, session: Session, product_id: UUID) -> Product:
        product = session.get(Product, product_id)
        if product is None:
            raise ValueError("Produk tidak ditemukan.")
        return product

    @staticmethod
    def _to_snapshot(product: Product) -> ProductSnapshot:
        return ProductSnapshot(
            id=product.id,
            sku=product.sku,
            name=product.name,
            description=product.description or "",
            category_id=product.category_id,
            category_name=product.category.name if product.category else "-",
            uom_id=product.uom_id,
            uom_name=product.uom.name if product.uom else "-",
            is_sellable=product.is_sellable,
            is_purchasable=product.is_purchasable,
            standard_cost=product.standard_cost,
            sale_price=product.sale_price,
            is_active=product.is_active,
        )

    # ------------------------------------------------------------------
    # Mutation wrapper (transaction + messaging)
    # ------------------------------------------------------------------
    def _mutate(
        self, operation: Callable[[Session], None], success_message: str
    ) -> None:
        self.state.error_message = ""
        self.state.success_message = ""
        try:
            # Group mode (konsolidasi) bersifat read-only untuk semua penulisan.
            self.require_writable()
            with get_db_session() as session:
                operation(session)
        except ValueError as exc:
            self.state.error_message = str(exc)
            logger.warning("Product operation rejected: %s", exc)
        except IntegrityError as exc:
            self.state.error_message = (
                "Data duplikat atau melanggar aturan integritas."
            )
            logger.warning("Product operation integrity error: %s", exc)
        except Exception:
            logger.exception("Unexpected error during product operation")
            self.state.error_message = "Terjadi kesalahan tak terduga."
        else:
            self.state.success_message = success_message
        self.refresh()

    def _notify(self) -> None:
        if self.on_change:
            self.on_change()
