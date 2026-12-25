"""Split bill, refunds/credit notes, shifts, purchasing, Z-report, e-invoice payload, UPI QR."""
from datetime import datetime, date, time
from decimal import Decimal as D
from json import dumps, loads
from urllib.parse import urlencode
from sqlalchemy import select, func
from .models import *
from .billing import compute_bill, LineIn
from .services import can, audit, ensure_business_day_open

def split_bill(s, user, order, moves: dict[int, int]) -> Order:
    """Move items (order_item_id -> qty) to a new order. KOT counters move with them,
    so splitting never triggers a cancel/new KOT."""
    new = Order(
        outlet_id=order.outlet_id, order_type=order.order_type,
        table_id=order.table_id, cashier_id=user.id,
    )
    s.add(new); s.flush(); new.order_no = f"ORD-{new.created_at:%y%m%d}-{new.id:05d}"
    for oid, q in moves.items():
        oi = next(i for i in order.items if i.id == oid)
        if not 0 < q <= oi.qty: raise ValueError("Bad split quantity")
        moved_sent = max(0, q - (oi.qty - oi.kot_sent_qty))
        oi.qty -= q; oi.kot_sent_qty -= moved_sent
        s.add(OrderItem(
            order=new, item_id=oi.item_id, qty=q, unit_price=oi.unit_price, gst_rate=oi.gst_rate,
            cgst_rate=oi.cgst_rate, sgst_rate=oi.sgst_rate,
            container_charge=oi.container_charge, service_charge=oi.service_charge,
            tax_inclusive=oi.tax_inclusive, note=oi.note, kot_sent_qty=moved_sent,
        ))
    s.flush(); return new

def transfer_table_order(s, user, order: Order, destination: DiningTable) -> Order:
    if order.status not in ACTIVE_ORDER or order.table_id is None:
        raise ValueError("Only an active dine-in order can be transferred")
    if order.table_id == destination.id:
        raise ValueError("Choose a different destination table")
    occupied = s.scalar(select(Order.id).where(
        Order.table_id == destination.id, Order.status.in_(ACTIVE_ORDER)
    ).limit(1))
    if occupied or destination.status != "available":
        raise ValueError("Destination table is not available")
    source = s.get(DiningTable, order.table_id)
    order.table_id = destination.id
    source.status = "available"
    destination.status = "bill_requested" if order.status == "bill_requested" else "running"
    audit(s, user, "transfer_table", f"{order.order_no} to table {destination.name}")
    return order

def merge_table_orders(s, user, source: Order, target: Order) -> Order:
    if source.id == target.id:
        raise ValueError("Choose two different orders")
    if source.status not in ACTIVE_ORDER or target.status not in ACTIVE_ORDER:
        raise ValueError("Both orders must be active")
    if source.table_id is None or target.table_id is None:
        raise ValueError("Only dine-in orders can be merged")
    source_table = s.get(DiningTable, source.table_id)
    target_table = s.get(DiningTable, target.table_id)
    bill_requested = "bill_requested" in (source.status, target.status)
    for item in list(source.items):
        item.order = target
    for kot in s.scalars(select(Kot).where(Kot.order_id == source.id)):
        kot.order_id = target.id
    source.status = "merged"
    target.status = "bill_requested" if bill_requested else "open"
    if source_table.id != target_table.id:
        source_table.status = "available"
    target_table.status = "bill_requested" if target.status == "bill_requested" else "running"
    audit(s, user, "merge_table_orders", f"{source.order_no} into {target.order_no}")
    return target

def refund(s, user, approver, inv: Invoice, amount, reason, method="cash") -> CreditNote:
    order = s.get(Order, inv.order_id)
    ensure_business_day_open(s, outlet_id=order.outlet_id)
    if not can(approver, "refund"): raise PermissionError("Refund needs manager approval")
    done = s.scalar(select(func.coalesce(func.sum(CreditNote.amount), 0)).where(CreditNote.invoice_id == inv.id))
    if not reason.strip() or D(amount) <= 0 or D(amount) > inv.grand_total - D(done):
        raise ValueError("Invalid refund amount/reason")
    cn = CreditNote(invoice_id=inv.id, amount=D(amount), method=method, reason=reason,
                    created_by=user.id, approved_by=approver.id)
    s.add(cn); s.flush(); cn.note_no = f"CN-{cn.id:06d}"
    audit(s, user, "refund", f"{inv.invoice_no} {amount} {reason}", approver); return cn

def open_shift(s, user, opening_cash=D(0), outlet_id=1) -> Shift:
    ensure_business_day_open(s, outlet_id=outlet_id)
    if s.scalar(select(Shift).where(
        Shift.user_id == user.id, Shift.outlet_id == outlet_id, Shift.closed_at.is_(None),
    )):
        raise ValueError("Shift already open")
    sh = Shift(user_id=user.id, outlet_id=outlet_id, opening_cash=D(opening_cash)); s.add(sh); s.flush(); return sh

def close_shift(s, user, counted):
    sh = s.scalar(select(Shift).where(Shift.user_id == user.id, Shift.closed_at.is_(None)))
    if not sh: raise ValueError("No open shift")
    cash = s.scalar(select(func.coalesce(func.sum(Payment.amount), 0)).where(
        Payment.received_by == user.id, Payment.method == "cash",
        Payment.invoice_id.in_(select(Invoice.id).where(Invoice.created_at >= sh.opened_at))))
    out = s.scalar(select(func.coalesce(func.sum(CreditNote.amount), 0)).where(
        CreditNote.created_by == user.id, CreditNote.method == "cash", CreditNote.at >= sh.opened_at))
    sh.expected_cash = sh.opening_cash + D(cash) - D(out); sh.counted_cash = D(counted)
    sh.closed_at = datetime.now(); return sh.expected_cash, sh.counted_cash - sh.expected_cash

def create_po(s, supplier_id, ingredient_id, qty, unit_cost) -> PurchaseOrder:
    po = PurchaseOrder(supplier_id=supplier_id, ingredient_id=ingredient_id, qty=D(qty), unit_cost=D(unit_cost))
    s.add(po); s.flush(); return po

def receive_po(s, po):
    if po.status == "received": raise ValueError("Already received")
    s.get(Ingredient, po.ingredient_id).stock += po.qty
    s.add(StockMovement(ingredient_id=po.ingredient_id, reason="purchase", qty=po.qty)); po.status = "received"

def wastage(s, ingredient_id, qty, note=""):
    ing = s.get(Ingredient, ingredient_id); ing.stock -= D(qty)
    s.add(StockMovement(ingredient_id=ingredient_id, reason="wastage", qty=-D(qty)))

def low_stock(s): return [i for i in s.scalars(select(Ingredient)) if i.stock <= i.low_stock_at]

def z_report(s, day: date, outlet_id: int | None = None) -> dict:
    a, b = datetime.combine(day, time.min), datetime.combine(day, time.max)
    invoice_query = select(Invoice).where(Invoice.created_at.between(a, b))
    if outlet_id is not None:
        invoice_query = invoice_query.join(Order, Order.id == Invoice.order_id).where(Order.outlet_id == outlet_id)
    invs = list(s.scalars(invoice_query))
    z = {k: D(0) for k in ("taxable", "cgst", "sgst", "igst", "discount", "service_charge", "container_charge", "tip",
                           "delivery_charge", "round_off", "grand_total")}
    hsn, methods = {}, {}
    for inv in invs:
        for k in z: z[k] += getattr(inv, k)
        o = s.get(Order, inv.order_id); live = [i for i in o.items if i.qty > 0]
        bill = compute_bill([LineIn(i.qty, i.unit_price, i.gst_rate, i.tax_inclusive) for i in live], inv.discount)
        for oi, lo in zip(live, bill.lines):
            h = hsn.setdefault(oi.item.hsn_sac, {"taxable": D(0), "tax": D(0)})
            h["taxable"] += lo.taxable; h["tax"] += lo.tax
        for p in s.scalars(select(Payment).where(Payment.invoice_id == inv.id)):
            methods[p.method] = methods.get(p.method, D(0)) + p.amount
    refund_query = select(func.coalesce(func.sum(CreditNote.amount), 0)).where(CreditNote.at.between(a, b))
    if outlet_id is not None:
        refund_query = refund_query.join(Invoice, Invoice.id == CreditNote.invoice_id).join(
            Order, Order.id == Invoice.order_id
        ).where(Order.outlet_id == outlet_id)
    refunds = s.scalar(refund_query)
    return {"date": str(day), "invoices": len(invs), **z, "refunds": D(refunds),
            "net_sales": z["grand_total"] - D(refunds), "by_method": methods, "hsn": hsn}

def z_text(z: dict) -> str:
    lines = [f"Z-REPORT {z['date']}", f"Invoices: {z['invoices']}"]
    for k in ("taxable", "cgst", "sgst", "igst", "discount", "service_charge", "container_charge", "tip", "delivery_charge", "refunds", "grand_total", "net_sales"):
        lines.append(f"{k:<16}{z[k]:>12}")
    lines += [f"{m:<16}{v:>12}" for m, v in z["by_method"].items()]
    return "\n".join(lines)


def day_end_summary(s, day: date, outlet_id: int | None = None) -> dict:
    start, end = datetime.combine(day, time.min), datetime.combine(day, time.max)
    report = z_report(s, day, outlet_id)
    order_query = select(Order).where(
        Order.created_at.between(start, end), Order.status.in_(ACTIVE_ORDER)
    )
    if outlet_id is not None:
        order_query = order_query.where(Order.outlet_id == outlet_id)
    orders = list(s.scalars(order_query))
    invoice_query = select(Invoice).where(Invoice.created_at.between(start, end))
    if outlet_id is not None:
        invoice_query = invoice_query.join(Order, Order.id == Invoice.order_id).where(Order.outlet_id == outlet_id)
    invoices = list(s.scalars(invoice_query))
    unpaid_bills = 0
    outstanding = D(0)
    for invoice in invoices:
        paid = s.scalar(select(func.coalesce(func.sum(Payment.amount), 0)).where(
            Payment.invoice_id == invoice.id
        ))
        balance = max(D(0), invoice.grand_total - D(paid))
        if balance:
            unpaid_bills += 1
            outstanding += balance

    refunds_by_method: dict[str, D] = {}
    refund_query = select(CreditNote).where(CreditNote.at.between(start, end))
    if outlet_id is not None:
        refund_query = refund_query.join(Invoice, Invoice.id == CreditNote.invoice_id).join(
            Order, Order.id == Invoice.order_id
        ).where(Order.outlet_id == outlet_id)
    for note in s.scalars(refund_query):
        refunds_by_method[note.method] = refunds_by_method.get(note.method, D(0)) + note.amount
    shift_query = select(func.coalesce(func.sum(Shift.opening_cash), 0)).where(
        Shift.opened_at.between(start, end)
    )
    if outlet_id is not None:
        shift_query = shift_query.where(Shift.outlet_id == outlet_id)
    opening_cash = s.scalar(shift_query)
    cash_sales = report["by_method"].get("cash", D(0))
    cash_refunds = refunds_by_method.get("cash", D(0))
    cancelled_query = select(func.count(Order.id)).where(
        Order.created_at.between(start, end), Order.status == "cancelled",
    )
    if outlet_id is not None:
        cancelled_query = cancelled_query.where(Order.outlet_id == outlet_id)
    report.update({
        "open_orders": len(orders),
        "open_tables": len({order.table_id for order in orders if order.table_id is not None}),
        "unpaid_bills": unpaid_bills,
        "outstanding_balance": outstanding,
        "cancelled_bills": s.scalar(cancelled_query),
        "refunds_by_method": refunds_by_method,
        "opening_cash": D(opening_cash),
        "cash_sales": cash_sales,
        "cash_refunds": cash_refunds,
        "expected_cash": D(opening_cash) + cash_sales - cash_refunds,
    })
    return report


def _update_closing_totals(closing: DayClosing, report: dict) -> None:
    closing.expected_cash = closing.opening_cash + report["cash_sales"] - report["cash_refunds"]
    closing.variance = closing.actual_cash - closing.expected_cash
    if closing.variance and not closing.variance_reason.strip():
        raise ValueError("A reason is required for a cash shortage or excess.")
    report.update({
        "opening_cash": closing.opening_cash,
        "actual_cash": closing.actual_cash,
        "expected_cash": closing.expected_cash,
        "variance": closing.variance,
        "variance_reason": closing.variance_reason,
    })
    closing.report_json = dumps(report, default=str)


def prepare_day_close(s, user, day: date, opening_cash, actual_cash, variance_reason="", outlet_id=1) -> DayClosing:
    if s.scalar(select(DayClosing.id).where(
        DayClosing.business_date == day, DayClosing.outlet_id == outlet_id,
    )):
        raise ValueError("Day close has already been started for this business date.")
    report = day_end_summary(s, day, outlet_id)
    if report["open_orders"]:
        raise ValueError("Close pending orders and open tables before preparing day close.")
    opening = D(opening_cash)
    actual = D(actual_cash)
    if opening < 0 or actual < 0:
        raise ValueError("Opening and counted cash cannot be negative.")
    closing = DayClosing(
        business_date=day,
        outlet_id=outlet_id,
        prepared_by=user.id,
        opening_cash=opening,
        actual_cash=actual,
        variance_reason=variance_reason.strip(),
    )
    _update_closing_totals(closing, report)
    s.add(closing)
    s.flush()
    audit(s, user, "day_close_prepare", f"{day} variance {closing.variance}")
    return closing


def approve_day_close(s, approver, day: date, outlet_id=1) -> DayClosing:
    if not can(approver, "day_close_approve"):
        raise PermissionError("Day close approval requires manager permission.")
    closing = s.scalar(
        select(DayClosing).where(
            DayClosing.business_date == day, DayClosing.outlet_id == outlet_id,
        ).with_for_update()
    )
    if closing is None:
        raise ValueError("Prepare the day close before requesting approval.")
    if closing.status == "closed":
        raise ValueError("This business date is already closed.")
    if closing.prepared_by == approver.id:
        raise PermissionError("A different manager must approve the cashier's closing.")
    report = day_end_summary(s, day, outlet_id)
    if report["open_orders"]:
        raise ValueError("Close pending orders and open tables before approving day close.")
    _update_closing_totals(closing, report)
    closing.status = "closed"
    closing.approved_by = approver.id
    closing.closed_at = datetime.now()
    audit(s, approver, "day_close_approve", f"{day} variance {closing.variance}")
    return closing


def quick_day_close(s, user, day: date, outlet_id: int = 1) -> DayClosing:
    if not (can(user, "shift") or can(user, "day_close_approve")):
        raise PermissionError("Day end permission is required.")
    closing = s.scalar(
        select(DayClosing).where(
            DayClosing.business_date == day, DayClosing.outlet_id == outlet_id,
        ).with_for_update()
    )
    if closing is not None and closing.status == "closed":
        raise ValueError("This billing date is already closed.")
    report = day_end_summary(s, day, outlet_id)
    if report["open_orders"]:
        raise ValueError("Close pending orders and open tables before day end.")
    if closing is None:
        closing = DayClosing(
            business_date=day,
            outlet_id=outlet_id,
            prepared_by=user.id,
            approved_by=user.id,
            opening_cash=report["opening_cash"],
            actual_cash=report["expected_cash"],
            expected_cash=report["expected_cash"],
            variance=D(0),
            variance_reason="Closed via day end",
            status="closed",
            closed_at=datetime.now(),
        )
        s.add(closing)
    else:
        closing.status = "closed"
        closing.approved_by = user.id
        closing.closed_at = datetime.now()
    _update_closing_totals(closing, report)
    s.flush()
    audit(s, user, "day_end_close", f"{day} net_sales {report['net_sales']}")
    return closing


def einvoice_payload(inv, order, seller: dict, buyer: dict) -> dict:
    """INV-01 style JSON for B2B invoices. Built from our data; NOT validated against IRP."""
    live = [i for i in order.items if i.qty > 0]
    bill = compute_bill([LineIn(i.qty, i.unit_price, i.gst_rate, i.tax_inclusive) for i in live], inv.discount)
    items = []
    for n, (oi, lo) in enumerate(zip(live, bill.lines), 1):
        half = lo.tax / 2; inter = buyer.get("interstate")
        items.append({"SlNo": str(n), "PrdDesc": oi.item.name_en, "IsServc": "Y", "HsnCd": oi.item.hsn_sac,
                      "Qty": oi.qty, "Unit": "OTH", "UnitPrice": float(oi.unit_price), "TotAmt": float(lo.taxable),
                      "AssAmt": float(lo.taxable), "GstRt": float(oi.gst_rate),
                      "CgstAmt": 0 if inter else float(half), "SgstAmt": 0 if inter else float(half),
                      "IgstAmt": float(lo.tax) if inter else 0})
    return {"Version": "1.1", "TranDtls": {"TaxSch": "GST", "SupTyp": "B2B"},
            "DocDtls": {"Typ": "INV", "No": inv.invoice_no, "Dt": inv.created_at.strftime("%d/%m/%Y")},
            "SellerDtls": seller, "BuyerDtls": buyer, "ItemList": items,
            "ValDtls": {"AssVal": float(inv.taxable), "CgstVal": float(inv.cgst), "SgstVal": float(inv.sgst),
                        "IgstVal": float(inv.igst), "TotInvVal": float(inv.grand_total)}}

def upi_uri(vpa: str, name: str, amount, note="") -> str:
    return "upi://pay?" + urlencode({"pa": vpa, "pn": name, "am": f"{D(amount):.2f}", "cu": "INR", "tn": note})
