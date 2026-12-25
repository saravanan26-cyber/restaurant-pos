"""Business logic: auth, orders, delta-KOT routing, settlement, stock. UI-independent."""
import hashlib, hmac, json, os
from datetime import date, datetime
from decimal import Decimal
from sqlalchemy import select, func
from sqlalchemy.orm import Session, selectinload
from .models import *
from .billing import LineIn, compute_bill, D

# ---- auth -----------------------------------------------------------------
def hash_password(pw: str) -> str:
    salt = os.urandom(16)
    h = hashlib.scrypt(pw.encode(), salt=salt, n=2**14, r=8, p=1)
    return f"scrypt${salt.hex()}${h.hex()}"

def verify_password(pw: str, stored: str) -> bool:
    _, salt, h = stored.split("$")
    cand = hashlib.scrypt(pw.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1)
    return hmac.compare_digest(cand.hex(), h)

def login(s: Session, username: str, pw: str) -> User | None:
    u = s.scalar(select(User).options(selectinload(User.access_profile)).where(User.username == username))
    return u if u and u.active and verify_password(pw, u.password_hash) else None

def customer_favorites(s: Session, customer_id: int, limit: int = 3) -> list[MenuItem]:
    popular = s.execute(
        select(OrderItem.item_id, func.sum(OrderItem.qty).label("qty"))
        .join(Order, Order.id == OrderItem.order_id)
        .where(Order.customer_id == customer_id, Order.status == "closed", OrderItem.qty > 0)
        .group_by(OrderItem.item_id)
        .order_by(func.sum(OrderItem.qty).desc(), OrderItem.item_id)
        .limit(limit)
    )
    favorites = []
    for item_id, _ in popular:
        item = s.get(MenuItem, item_id)
        if item:
            favorites.append(item)
    return favorites

PERMS = {  # role -> modules (edit in one place; enforced by UI + services)
    "super_admin": {"*"}, "restaurant_admin": {"*"},
    "manager": {"pos", "reports", "menu", "inventory", "customers", "cancel", "discount", "reprint", "refund", "shift", "day_close_approve", "kds"},
    "cashier": {"pos", "customers", "payments", "shift"}, "auditor": {"reports"},
    "captain": {"pos"}, "kitchen": {"kds"},
}
def can(user: User, perm: str) -> bool:
    if user.access_profile is not None:
        permissions = json.loads(user.access_profile.permissions_json)
        if not isinstance(permissions, list) or not all(isinstance(item, str) for item in permissions):
            raise ValueError(f"Invalid access profile for user {user.id}")
        return "*" in permissions or perm in permissions
    p = PERMS.get(user.role, set()); return "*" in p or perm in p

def audit(s, user, action, detail="", approver=None):
    s.add(AuditLog(user_id=user.id, action=action, detail=detail,
                   approved_by=approver.id if approver else None))


def get_billing_date(s: Session, outlet_id: int | None = None) -> date:
    if outlet_id is None:
        return date.today()
    raw = s.scalar(select(OutletSetting.value).where(
        OutletSetting.outlet_id == outlet_id, OutletSetting.key == "billing_date",
    ))
    if raw:
        try:
            return date.fromisoformat(raw.strip())
        except ValueError:
            pass
    return date.today()


def set_billing_date(s: Session, outlet_id: int, value: date) -> None:
    if s.get(Outlet, outlet_id) is None:
        return
    setting = s.get(OutletSetting, (outlet_id, "billing_date"))
    if setting is None:
        s.add(OutletSetting(outlet_id=outlet_id, key="billing_date", value=value.isoformat()))
    else:
        setting.value = value.isoformat()


def _billing_timestamp(s: Session, outlet_id: int | None = None) -> datetime:
    now = datetime.now()
    billing_date = get_billing_date(s, outlet_id)
    if billing_date == now.date():
        return now
    return datetime.combine(billing_date, now.time())


def ensure_business_day_open(s, business_date: date | None = None, outlet_id: int = 1) -> None:
    day = business_date or get_billing_date(s, outlet_id)
    closing = s.scalar(select(DayClosing).where(
        DayClosing.business_date == day, DayClosing.outlet_id == outlet_id,
    ))
    if closing and closing.status in ("draft", "closed"):
        raise ValueError(f"Business date {day} is closing or already closed.")


# ---- orders ---------------------------------------------------------------
def start_order(
    s: Session, user: User, order_type: str, table_id: int | None = None,
    outlet_id: int | None = None, allow_shared: bool = False,
) -> Order:
    if order_type == "dine_in":
        if not table_id: raise ValueError("Dine-in needs a table")
        table = s.get(DiningTable, table_id)
        if outlet_id is not None and table.hall.outlet_id != outlet_id:
            raise ValueError("That table belongs to a different outlet.")
        outlet_id = table.hall.outlet_id
        if not allow_shared:
            live = s.scalar(select(Order).where(Order.table_id == table_id,
                                                Order.status.in_(ACTIVE_ORDER)))
            if live:                                # reopen instead of duplicating
                if live.status == "held": live.status = "open"
                return live
        s.get(DiningTable, table_id).status = "running"
    else:
        outlet_id = outlet_id or 1
    ensure_business_day_open(s, outlet_id=outlet_id)
    o = Order(
        order_type=order_type, table_id=table_id, cashier_id=user.id, outlet_id=outlet_id,
        created_at=_billing_timestamp(s, outlet_id),
    )
    s.add(o); s.flush()
    o.order_no = f"ORD-{o.created_at:%y%m%d}-{o.id:05d}"
    return o

def effective_tax_rate(s: Session, item: MenuItem) -> Decimal:
    enabled = s.get(Setting, "tax_enabled")
    if enabled and enabled.value.lower() == "false":
        return D(0)
    if not item.gst_applicable:
        return D(0)
    rate = s.get(Setting, "tax_rate")
    return D(rate.value) if rate and rate.value else item.gst_rate

def add_item(s, order: Order, item: MenuItem, qty=1, note="", price: Decimal | None = None):
    for oi in order.items:   # merge only if unchanged & not yet part of a different note
        if oi.item_id == item.id and oi.note == note and oi.qty > 0:
            oi.qty += qty; return oi
    oi = OrderItem(order=order, item_id=item.id, qty=qty, note=note,
                   unit_price=price if price is not None else item.price,
                   gst_rate=effective_tax_rate(s, item),
                   cgst_rate=item.cgst_rate if item.cgst_rate or not item.gst_applicable else effective_tax_rate(s, item) / 2,
                   sgst_rate=item.sgst_rate if item.sgst_rate or not item.gst_applicable else effective_tax_rate(s, item) / 2,
                   container_charge=item.container_charge,
                   service_charge=item.service_charge,
                   tax_inclusive=item.tax_inclusive)
    s.add(oi); return oi

def cancel_item(s, user, approver, oi: OrderItem, qty: int, reason: str):
    if not reason.strip(): raise ValueError("Cancel reason required")
    if not can(approver, "cancel"): raise PermissionError("Cancel needs manager approval")
    oi.qty = max(0, oi.qty - qty)
    audit(s, user, "cancel_item", f"{oi.item.name_en} x{qty} ({reason}) order {oi.order.order_no}", approver)

# ---- KOT: only NEW or CHANGED quantities are ever sent --------------------
def generate_kots(s: Session, order: Order, user: User) -> list[Kot]:
    groups: dict[int | None, list] = {}
    for oi in order.items:
        delta = oi.qty - oi.kot_sent_qty
        if delta == 0: continue
        kid = oi.item.kitchen_id or oi.item.category.kitchen_id
        groups.setdefault(kid, []).append((oi, delta))
    kots = []
    first = not order.kot_sent_any()   # decide once, before any qty is marked sent
    for kid, rows in groups.items():
        adds = [(oi, d) for oi, d in rows if d > 0]
        cans = [(oi, -d) for oi, d in rows if d < 0]
        for kind, part in (("new" if first else "additional", adds), ("cancel", cans)):
            if not part: continue
            k = Kot(order_id=order.id, kitchen_id=kid, kind=kind, created_by=user.id)
            for oi, q in part:
                k.lines.append(KotLine(name=oi.item.name_en, qty=q, note=oi.note))
            s.add(k); s.flush(); k.kot_no = f"KOT-{k.id:06d}"; kots.append(k)
        for oi, _ in rows: oi.kot_sent_qty = oi.qty
    return kots
Order.kot_sent_any = lambda self: any(i.kot_sent_qty for i in self.items)

# ---- billing & settlement -------------------------------------------------
def bill_for(
    order: Order, discount=D(0), service_pct=D(0), interstate=False, global_service_enabled=False,
):
    live = [i for i in order.items if i.qty > 0]
    return compute_bill([
        LineIn(
            i.qty, i.unit_price, i.gst_rate, i.tax_inclusive,
            cgst_rate=i.cgst_rate if i.cgst_rate or i.sgst_rate else None,
            sgst_rate=i.sgst_rate if i.cgst_rate or i.sgst_rate else None,
            container_charge=i.container_charge, service_charge=i.service_charge,
        )
        for i in live
    ], discount, service_pct, interstate, global_service_enabled=global_service_enabled)

def settle(s, order, user, payments: list[tuple[str, Decimal, str]],
           discount=D(0), approver=None, service_pct=D(0), interstate=False, customer_gstin="",
           tip=D(0), delivery_charge=D(0), global_service_enabled=False):
    ensure_business_day_open(s, outlet_id=order.outlet_id)
    if order.status == "closed": raise ValueError("Already settled")   # idempotent
    if discount and not (approver and can(approver, "discount")):
        raise PermissionError("Discount needs approval")
    b = bill_for(order, discount, service_pct, interstate, global_service_enabled)
    due = b.grand_total + D(tip) + D(delivery_charge)   # tip/delivery sit outside the GST base
    paid = sum((D(a) for _, a, _ in payments), D(0))
    cash = sum((D(a) for m, a, _ in payments if m == "cash"), D(0))
    if paid < due or paid - due > cash:
        raise ValueError("Payments must cover the total; only cash can give change")
    inv = Invoice(order_id=order.id, taxable=b.taxable, cgst=b.cgst, sgst=b.sgst, igst=b.igst,
                  discount=b.discount, service_charge=b.service_charge, container_charge=b.container_charge,
                  round_off=b.round_off,
                  grand_total=due, tip=D(tip), delivery_charge=D(delivery_charge), customer_gstin=customer_gstin,
                  discount_approved_by=approver.id if approver else None,
                  created_at=_billing_timestamp(s, order.outlet_id))
    s.add(inv); s.flush(); inv.invoice_no = f"INV-{inv.created_at:%y}-{inv.id:06d}"
    change = paid - due                      # book cash net of change so the till reconciles
    for m, a, ref in payments:
        a = D(a)
        if m == "cash" and change > 0:
            cut = min(a, change); a -= cut; change -= cut
        s.add(Payment(invoice_id=inv.id, method=m, amount=a, reference=ref, received_by=user.id))
    order.status = "closed"
    if order.table:
        table_id = order.table_id
        other_open = s.scalar(select(Order.id).where(
            Order.table_id == table_id, Order.id != order.id, Order.status.in_(ACTIVE_ORDER)
        ).limit(1))
        if other_open:
            table = s.get(DiningTable, table_id)
            table.status = "bill_requested" if s.scalar(select(Order.id).where(
                Order.table_id == table_id, Order.status == "bill_requested"
            ).limit(1)) else "running"
        else:
            order.table.status = "cleaning"
    deduct_stock(s, order)
    return inv

def deduct_stock(s, order):
    for oi in order.items:
        for r in s.scalars(select(RecipeLine).where(RecipeLine.item_id == oi.item_id)):
            if s.scalar(select(StockMovement).where(StockMovement.order_id == order.id,
                        StockMovement.ingredient_id == r.ingredient_id, StockMovement.reason == "sale")):
                continue    # never deduct twice
            q = r.qty * oi.qty
            s.add(StockMovement(ingredient_id=r.ingredient_id, order_id=order.id, reason="sale", qty=-q))
            s.get(Ingredient, r.ingredient_id).stock -= q

KOT_FLOW = ("pending", "preparing", "ready", "served")
def advance_kot(s, k: Kot):
    i = KOT_FLOW.index(k.status)
    if i < len(KOT_FLOW) - 1: k.status = KOT_FLOW[i + 1]
    if k.status == "ready":   # notify hall staff (idea from DineOut RMS)
        o = s.get(Order, k.order_id)
        s.add(StaffCall(table_id=o.table_id, kind="order_ready"))

def assign_kot(s, head: User, k: Kot, chef: User):
    if head.role not in ("kitchen", "manager", "restaurant_admin", "super_admin"):
        raise PermissionError("Only kitchen head/manager can assign")
    k.assigned_to = chef.id

def raise_call(s, table_id, kind="help"): s.add(StaffCall(table_id=table_id, kind=kind))

def add_feedback(s, order_id, rating: int, comment=""):
    if not 1 <= rating <= 5: raise ValueError("Rating 1-5")
    s.add(Feedback(order_id=order_id, rating=rating, comment=comment))

def sales_trend(s, by="month"):
    """Sales per month/year from invoices (DB-agnostic)."""
    out = {}
    for inv in s.scalars(select(Invoice)):
        k = f"{inv.created_at:%Y-%m}" if by == "month" else f"{inv.created_at:%Y}"
        out[k] = out.get(k, D(0)) + inv.grand_total
    return dict(sorted(out.items()))

def queue_print(s, kind: str, ref_id: int, printer_id, payload: str, reprint_by: User | None = None):
    """Persist first, print later. job_key makes retries/restarts idempotent."""
    key = f"{kind}:{ref_id}" + (f":re{s.scalar(select(func.count()).select_from(PrintJob).where(PrintJob.job_key.like(f'{kind}:{ref_id}%')))}" if reprint_by else "")
    j = s.scalar(select(PrintJob).where(PrintJob.job_key == key))
    if j: return j
    if reprint_by:
        if not can(reprint_by, "reprint"): raise PermissionError("Reprint needs permission")
        audit(s, reprint_by, "reprint", key)
    j = PrintJob(job_key=key, printer_id=printer_id, kind=kind, payload=payload); s.add(j); return j

def pct_discount(order, pct) -> Decimal:
    from .billing import r2
    return r2(sum((i.qty * i.unit_price for i in order.items if i.qty > 0), D(0)) * D(pct) / 100)
