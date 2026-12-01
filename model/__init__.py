"""Model package barrel.

Importing this package registers every mapped class on ``Base.metadata``. That
is what Alembic autogenerate needs: a class that was never imported is silently
missing from the generated revision.

The layout follows ``.cline/rules/15-model-layout.md`` — one file per domain —
and ``model/models.py`` is kept only as a backward-compatible façade.
"""

from model.access import (
    UserAssignment,
    UserAssignmentBranch,
    UserAssignmentRole,
    UserBranchAccess,
    UserCompanyAccess,
    UserPermissionOverride,
)
from model.accounting import (
    ChartOfAccounts,
    JournalEntry,
    JournalEntryLine,
)
from model.auth import (
    AuditLog,
    DocumentSequence,
    Permission,
    Role,
    RolePermission,
    User,
)
from model.base import (
    AccountType,
    AuditMixin,
    Base,
    BranchScopedMixin,
    DocumentStatus,
    InvoiceType,
    PermissionEffect,
    StockMoveType,
)
from model.company import (
    Branch,
    Company,
)
from model.context import UserContextPreference
from model.inventory import (
    StockMove,
    StockMoveLine,
    StockOpname,
    StockOpnameLine,
)
from model.master_data import (
    Partner,
    Product,
    ProductCategory,
    UnitOfMeasure,
    Warehouse,
)
from model.purchasing import (
    GoodsReceipt,
    GoodsReceiptLine,
    PurchaseOrder,
    PurchaseOrderLine,
    PurchaseRequest,
    PurchaseRequestLine,
    VendorBill,
    VendorBillLine,
)
from model.sales import (
    CustomerInvoice,
    CustomerInvoiceLine,
    DeliveryOrder,
    DeliveryOrderLine,
    Quotation,
    QuotationLine,
    SalesOrder,
    SalesOrderLine,
)

# Domains without a mapped table yet; imported so the layout stays uniform.
from . import consolidation, context, group, intercompany  # noqa: F401

__all__ = [
    "AccountType",
    "AuditLog",
    "AuditMixin",
    "Base",
    "Branch",
    "BranchScopedMixin",
    "ChartOfAccounts",
    "Company",
    "CustomerInvoice",
    "CustomerInvoiceLine",
    "DeliveryOrder",
    "DeliveryOrderLine",
    "DocumentSequence",
    "DocumentStatus",
    "GoodsReceipt",
    "GoodsReceiptLine",
    "InvoiceType",
    "JournalEntry",
    "JournalEntryLine",
    "Partner",
    "Permission",
    "PermissionEffect",
    "Product",
    "ProductCategory",
    "PurchaseOrder",
    "PurchaseOrderLine",
    "PurchaseRequest",
    "PurchaseRequestLine",
    "Quotation",
    "QuotationLine",
    "Role",
    "RolePermission",
    "SalesOrder",
    "SalesOrderLine",
    "StockMove",
    "StockMoveLine",
    "StockMoveType",
    "StockOpname",
    "StockOpnameLine",
    "UnitOfMeasure",
    "User",
    "UserAssignment",
    "UserAssignmentBranch",
    "UserAssignmentRole",
    "UserBranchAccess",
    "UserCompanyAccess",
    "UserContextPreference",
    "UserPermissionOverride",
    "VendorBill",
    "VendorBillLine",
    "Warehouse",
]
