"""Stock rules. All changes to balances go through conditional UPDATEs so two simultaneous orders can
never both take the last unit; the CHECK constraints on inventory_balances are the backstop."""

import uuid

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.catalog.models import Product
from app.core.db import utcnow
from app.inventory.models import InventoryBalance, StockMovement, Warehouse
from app.orders.models import Order, StockReservation


class OutOfStock(Exception):
    def __init__(self, product_name: str, available: int) -> None:
        super().__init__(product_name)
        self.product_name = product_name
        self.available = available


class StockConflict(Exception):
    """Stock changed underneath us, or an adjustment would break a rule."""


def get_default_warehouse(db: Session, tenant_id: uuid.UUID) -> Warehouse:
    wh = db.scalar(select(Warehouse).where(Warehouse.tenant_id == tenant_id, Warehouse.is_default.is_(True)))
    if wh is None:
        wh = db.scalar(select(Warehouse).where(Warehouse.tenant_id == tenant_id, Warehouse.name == "Main"))
        if wh is None:
            wh = Warehouse(tenant_id=tenant_id, name="Main", is_default=True)
            db.add(wh)
        else:
            wh.is_default = True
        db.flush()
    return wh


def available_units(db: Session, tenant_id: uuid.UUID, product_id: uuid.UUID, variant_id: uuid.UUID | None = None) -> int:
    """Free units of a plain product (variant_id None) or of one variant."""
    return int(
        db.scalar(
            select(func.coalesce(func.sum(InventoryBalance.on_hand - InventoryBalance.reserved), 0)).where(
                InventoryBalance.tenant_id == tenant_id, InventoryBalance.product_id == product_id,
                InventoryBalance.variant_id == variant_id,
            )
        )
        or 0
    )


def adjust_stock(
    db: Session, *, tenant_id: uuid.UUID, product: Product, warehouse: Warehouse, delta: int, reason: str | None,
    actor_user_id: uuid.UUID | None, variant_id: uuid.UUID | None = None,
) -> InventoryBalance:
    """Adds or removes units. Cannot drop on-hand below what open orders have reserved."""
    bal = db.scalar(
        select(InventoryBalance).where(
            InventoryBalance.tenant_id == tenant_id,
            InventoryBalance.product_id == product.id,
            InventoryBalance.warehouse_id == warehouse.id,
            InventoryBalance.variant_id == variant_id,
        )
    )
    if bal is None:
        bal = InventoryBalance(
            tenant_id=tenant_id, product_id=product.id, variant_id=variant_id, warehouse_id=warehouse.id, on_hand=0, reserved=0,
        )
        db.add(bal)
        db.flush()

    res = db.execute(
        update(InventoryBalance)
        .where(InventoryBalance.id == bal.id, InventoryBalance.on_hand + delta >= InventoryBalance.reserved)
        .values(on_hand=InventoryBalance.on_hand + delta, updated_at=utcnow())
        .execution_options(synchronize_session=False)
    )
    if res.rowcount != 1:
        raise StockConflict("Stock cannot go below the units already reserved for open orders.")
    product.track_inventory = True  # tracking starts with the first stock entry
    db.add(StockMovement(
        tenant_id=tenant_id, product_id=product.id, variant_id=variant_id, warehouse_id=warehouse.id, delta=delta, kind="adjustment",
        reason=reason, actor_user_id=actor_user_id,
    ))
    db.refresh(bal)
    return bal


def reserve(
    db: Session, *, tenant_id: uuid.UUID, order: Order, order_item_id: uuid.UUID, product: Product, quantity: int,
    variant_id: uuid.UUID | None = None, display_name: str | None = None,
) -> None:
    """Sets aside `quantity` units across warehouses, or raises OutOfStock (the caller abandons the transaction)."""
    balances = db.scalars(
        select(InventoryBalance)
        .where(InventoryBalance.tenant_id == tenant_id, InventoryBalance.product_id == product.id, InventoryBalance.variant_id == variant_id)
        .order_by((InventoryBalance.on_hand - InventoryBalance.reserved).desc(), InventoryBalance.id)
    ).all()

    remaining = quantity
    for bal in balances:
        free = bal.on_hand - bal.reserved
        take = min(free, remaining)
        if take <= 0:
            continue
        res = db.execute(
            update(InventoryBalance)
            .where(InventoryBalance.id == bal.id, InventoryBalance.on_hand - InventoryBalance.reserved >= take)
            .values(reserved=InventoryBalance.reserved + take, updated_at=utcnow())
            .execution_options(synchronize_session=False)
        )
        if res.rowcount != 1:  # someone else took it between our read and write
            raise OutOfStock(display_name or product.name, available_units(db, tenant_id, product.id, variant_id))
        db.add(StockReservation(
            tenant_id=tenant_id, order_id=order.id, order_item_id=order_item_id, product_id=product.id, variant_id=variant_id,
            warehouse_id=bal.warehouse_id, quantity=take, status="reserved",
        ))
        remaining -= take
        if remaining == 0:
            break
    if remaining > 0:
        raise OutOfStock(display_name or product.name, available_units(db, tenant_id, product.id, variant_id))


def _open_reservations(db: Session, order: Order) -> list[StockReservation]:
    return list(db.scalars(
        select(StockReservation).where(
            StockReservation.tenant_id == order.tenant_id, StockReservation.order_id == order.id, StockReservation.status == "reserved"
        )
    ))


def release_for_order(db: Session, order: Order) -> None:
    """Returns reserved units to the shelf (order cancelled or expired)."""
    for r in _open_reservations(db, order):
        db.execute(
            update(InventoryBalance)
            .where(
                InventoryBalance.tenant_id == r.tenant_id, InventoryBalance.product_id == r.product_id,
                InventoryBalance.warehouse_id == r.warehouse_id, InventoryBalance.reserved >= r.quantity,
                InventoryBalance.variant_id == r.variant_id,
            )
            .values(reserved=InventoryBalance.reserved - r.quantity, updated_at=utcnow())
            .execution_options(synchronize_session=False)
        )
        r.status = "released"


def consume_for_order(db: Session, order: Order) -> None:
    """Units leave the building (order dispatched): on-hand and reserved both drop."""
    for r in _open_reservations(db, order):
        res = db.execute(
            update(InventoryBalance)
            .where(
                InventoryBalance.tenant_id == r.tenant_id, InventoryBalance.product_id == r.product_id,
                InventoryBalance.warehouse_id == r.warehouse_id, InventoryBalance.reserved >= r.quantity,
                InventoryBalance.on_hand >= r.quantity, InventoryBalance.variant_id == r.variant_id,
            )
            .values(on_hand=InventoryBalance.on_hand - r.quantity, reserved=InventoryBalance.reserved - r.quantity, updated_at=utcnow())
            .execution_options(synchronize_session=False)
        )
        if res.rowcount != 1:
            raise StockConflict("Reserved stock no longer matches the shelf; check inventory before dispatching.")
        db.add(StockMovement(
            tenant_id=r.tenant_id, product_id=r.product_id, variant_id=r.variant_id, warehouse_id=r.warehouse_id, delta=-r.quantity,
            kind="sale", order_id=order.id,
        ))
        r.status = "consumed"


def units_sold_and_returned(db: Session, order: Order) -> tuple[int, int]:
    rows = db.execute(
        select(StockMovement.kind, func.coalesce(func.sum(func.abs(StockMovement.delta)), 0)).where(
            StockMovement.tenant_id == order.tenant_id, StockMovement.order_id == order.id, StockMovement.kind.in_(("sale", "return")),
        ).group_by(StockMovement.kind)
    ).all()
    totals = {k: int(v) for k, v in rows}
    return totals.get("sale", 0), totals.get("return", 0)


def restock_for_order(db: Session, order: Order, *, actor_user_id: uuid.UUID | None) -> int:
    """Puts the units dispatched for this order back on the shelf they left. Staff choose this when the goods
    physically came back; a refund of money alone never moves stock. Returns the number of units restored."""
    sales = list(db.scalars(select(StockMovement).where(
        StockMovement.tenant_id == order.tenant_id, StockMovement.order_id == order.id, StockMovement.kind == "sale",
    )))
    restored = 0
    for m in sales:
        qty = abs(m.delta)
        res = db.execute(
            update(InventoryBalance)
            .where(
                InventoryBalance.tenant_id == m.tenant_id, InventoryBalance.product_id == m.product_id,
                InventoryBalance.warehouse_id == m.warehouse_id, InventoryBalance.variant_id == m.variant_id,
            )
            .values(on_hand=InventoryBalance.on_hand + qty, updated_at=utcnow())
            .execution_options(synchronize_session=False)
        )
        if res.rowcount != 1:
            raise StockConflict("The shelf record for this item no longer exists; add the stock back with a manual adjustment.")
        db.add(StockMovement(
            tenant_id=m.tenant_id, product_id=m.product_id, variant_id=m.variant_id, warehouse_id=m.warehouse_id, delta=qty,
            kind="return", reason="Refunded order returned", order_id=order.id, actor_user_id=actor_user_id,
        ))
        restored += qty
    return restored
