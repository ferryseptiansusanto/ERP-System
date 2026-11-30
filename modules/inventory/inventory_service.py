# ---- file: modules/inventory/inventory_service.py ----
from __future__ import annotations
from uuid import UUID

from decimal import Decimal
from typing import Dict, List, Optional, Tuple

from sqlalchemy.orm import Session, joinedload

from model.models import DocumentStatus, StockMove, StockMoveLine, StockMoveType


def _warehouse_effects(move: StockMove) -> List[Tuple[UUID, int]]:
    """Return ``(warehouse_id, sign)`` pairs describing how a move affects stock."""
    if move.move_type == StockMoveType.TRANSFER:
        return [
            (move.warehouse_id, -1),
            (move.destination_warehouse_id, 1),
        ]
    if move.move_type == StockMoveType.IN:
        return [(move.warehouse_id, 1)]
    if move.move_type == StockMoveType.OUT:
        return [(move.warehouse_id, -1)]
    # ADJUSTMENT: the sign is already encoded in the quantity itself.
    return [(move.warehouse_id, 1)]


def get_on_hand(
    session: Session,
    product_id: UUID,
    warehouse_id: Optional[UUID] = None,
) -> Decimal:
    """Compute the on-hand quantity of a product (optionally per warehouse)."""
    total = Decimal("0")
    rows = (
        session.query(StockMove, StockMoveLine.quantity)
        .join(StockMoveLine, StockMoveLine.stock_move_id == StockMove.id)
        .filter(
            StockMoveLine.product_id == product_id,
            StockMove.status == DocumentStatus.DONE,
        )
        .all()
    )
    for move, quantity in rows:
        for wh_id, sign in _warehouse_effects(move):
            if warehouse_id is None or wh_id == warehouse_id:
                total += sign * quantity
    return total


def get_stock_totals(session: Session) -> Dict[UUID, Decimal]:
    """Return the on-hand quantity of every product across all warehouses."""
    totals: Dict[UUID, Decimal] = {}
    rows = (
        session.query(StockMove, StockMoveLine.product_id, StockMoveLine.quantity)
        .join(StockMoveLine, StockMoveLine.stock_move_id == StockMove.id)
        .filter(StockMove.status == DocumentStatus.DONE)
        .all()
    )
    for move, product_id, quantity in rows:
        for _warehouse_id, sign in _warehouse_effects(move):
            totals[product_id] = totals.get(product_id, Decimal("0")) + sign * quantity
    return totals


def get_stock_card_rows(
    session: Session,
    product_id: UUID,
    warehouse_id: Optional[UUID] = None,
) -> List[dict]:
    """Return movement history with a running balance for a product."""
    rows = (
        session.query(StockMove, StockMoveLine.quantity)
        .join(StockMoveLine, StockMoveLine.stock_move_id == StockMove.id)
        .options(
            joinedload(StockMove.warehouse),
            joinedload(StockMove.destination_warehouse),
        )
        .filter(
            StockMoveLine.product_id == product_id,
            StockMove.status == DocumentStatus.DONE,
        )
        .order_by(StockMove.created_at, StockMove.id)
        .all()
    )

    balance = Decimal("0")
    result: List[dict] = []
    for move, quantity in rows:
        effective = Decimal("0")
        for wh_id, sign in _warehouse_effects(move):
            if warehouse_id is None or wh_id == warehouse_id:
                effective += sign * quantity

        # Skip moves that do not touch the selected warehouse.
        if warehouse_id is not None and effective == 0:
            continue

        balance += effective
        result.append(
            {
                "move_id": move.id,
                "code": move.code,
                "move_type": move.move_type.value,
                "reference": move.reference or "",
                "warehouse_name": move.warehouse.name if move.warehouse else "-",
                "destination_warehouse_name": (
                    move.destination_warehouse.name
                    if move.destination_warehouse
                    else ""
                ),
                "quantity": effective,
                "balance": balance,
            }
        )
    return result
