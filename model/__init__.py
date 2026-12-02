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
    ClosingStatus,
    DocumentStatus,
    GroupType,
    InvoiceType,
    LegalForm,
    PermissionEffect,
    StockMoveType,
    TranslationType,
)
from model.company import (
    Branch,
    Company,
)
from model.consolidation import (
    Acquisition,
    ConsolidationSnapshot,
    ExchangeRate,
    Goodwill,
    NciCalculation,
    PeriodClosing,
)
from model.context import UserContextPreference
from model.group import (
    GroupMembership,
    Ownership,
    ReportingGroup,
    Shareholder,
)
from model.intercompany import IntercompanyAccount, IntercompanyTransaction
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

__all__ = [
    "AccountType",
    "Acquisition",
    "AuditLog",
    "AuditMixin",
    "Base",
    "Branch",
    "BranchScopedMixin",
    "ChartOfAccounts",
    "ClosingStatus",
    "Company",
    "ConsolidationSnapshot",
    "CustomerInvoice",
    "CustomerInvoiceLine",
    "DeliveryOrder",
    "DeliveryOrderLine",
    "DocumentSequence",
    "DocumentStatus",
    "ExchangeRate",
    "GoodsReceipt",
    "GoodsReceiptLine",
    "Goodwill",
    "GroupMembership",
    "GroupType",
    "IntercompanyAccount",
    "IntercompanyTransaction",
    "InvoiceType",
    "JournalEntry",
    "JournalEntryLine",
    "LegalForm",
    "NciCalculation",
    "Ownership",
    "Partner",
    "PeriodClosing",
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
    "ReportingGroup",
    "Role",
    "RolePermission",
    "SalesOrder",
    "SalesOrderLine",
    "Shareholder",
    "StockMove",
    "StockMoveLine",
    "StockMoveType",
    "StockOpname",
    "StockOpnameLine",
    "TranslationType",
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
