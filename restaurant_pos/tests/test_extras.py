import os, random, pytest
from datetime import date
from decimal import Decimal as D
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.models import *
from app.billing import compute_bill, LineIn
from app import services as S, extras as X

@pytest.fixture
def env():
    e = create_engine("sqlite://"); Base.metadata.create_all(e)
    with Session(e) as s:
        u = User(username="m", full_name="M", role="manager", password_hash="x")
        cu = User(username="c", full_name="C", role="cashier", password_hash="x"); s.add_all([u, cu]); s.flush()
        k = Kitchen(name="K"); s.add(k); s.flush()
        c = Category(name_en="C", kitchen_id=k.id); s.add(c); s.flush()
        it = MenuItem(sku="1", name_en="Biryani", category_id=c.id, price=D("200"), gst_rate=D("5"), hsn_sac="9963")
        s.add(it); s.flush(); yield s, u, cu, it

def test_billing_invariants_random():
    rnd = random.Random(int(os.getenv("SEED", "1")))
    for _ in range(400):
        lines = [LineIn(rnd.randint(1, 9), D(rnd.randint(1, 50000)) / 100, D(rnd.choice([0, 5, 12, 18])), rnd.random() < .5)
                 for _ in range(rnd.randint(1, 6))]
        gross = sum(l.qty * l.unit_price for l in lines)
        disc = D(rnd.randint(0, int(gross * 100))) / 100
        b = compute_bill(lines, disc, D(rnd.choice([0, 5, 10])), rnd.random() < .5, rnd.random() < .5)
        tax = sum(l.tax for l in b.lines)
        assert b.cgst + b.sgst + b.igst == tax and b.discount == disc
        assert b.taxable + tax + b.service_charge + b.round_off == b.grand_total
        assert all(l.taxable >= 0 and l.tax >= 0 for l in b.lines)

def test_split_tip_change_refund_zreport(env):
    s, mgr, cashier, it = env
    o = S.start_order(s, cashier, "counter"); oi = S.add_item(s, o, it, 3); s.flush(); S.generate_kots(s, o, cashier)
    new = X.split_bill(s, cashier, o, {oi.id: 1})
    assert S.generate_kots(s, o, cashier) == [] and S.generate_kots(s, new, cashier) == []   # split never re-sends KOT
    X.open_shift(s, cashier, D("100"))
    due = S.bill_for(o).grand_total + D("20") + D("30")
    inv = S.settle(s, o, cashier, [("cash", due + D("50"), "")], tip=D("20"), delivery_charge=D("30"))
    assert inv.grand_total == due and sum(p.amount for p in s.query(Payment)) == due   # change not booked
    with pytest.raises(PermissionError): X.refund(s, cashier, cashier, inv, 10, "x")
    X.refund(s, cashier, mgr, inv, D("10"), "cold food")
    with pytest.raises(ValueError): X.refund(s, cashier, mgr, inv, inv.grand_total, "too much")
    exp, diff = X.close_shift(s, cashier, D("100") + due - D("10"))
    assert exp == D("100") + due - D("10") and diff == 0
    z = X.z_report(s, date.today())
    assert z["invoices"] == 1 and z["refunds"] == D("10") and z["by_method"]["cash"] == due and z["hsn"]["9963"]["taxable"] == D("400.00")
    assert "Z-REPORT" in X.z_text(z)
    with pytest.raises(ValueError): S.settle(s, o, cashier, [("cash", due, "")])   # no double payment


def test_day_end_reconciliation_approval_and_business_date_lock(env):
    s, manager, cashier, item = env
    day = date.today()
    X.open_shift(s, cashier, D("100.00"))
    order = S.start_order(s, cashier, "counter")
    S.add_item(s, order, item, 1)
    invoice = S.settle(s, order, cashier, [("cash", D("210.00"), "")])
    X.refund(s, manager, manager, invoice, D("10.00"), "Cash refund")

    summary = X.day_end_summary(s, day)
    assert summary["invoices"] == 1
    assert summary["by_method"]["cash"] == D("210.00")
    assert summary["refunds_by_method"]["cash"] == D("10.00")
    assert summary["expected_cash"] == D("300.00")

    with pytest.raises(ValueError, match="reason"):
        X.prepare_day_close(s, cashier, day, D("100"), D("305"))
    closing = X.prepare_day_close(s, cashier, day, D("100"), D("305"), "Cash drawer over by five")
    assert closing.status == "draft"
    assert closing.expected_cash == D("300.00")
    assert closing.variance == D("5.00")
    with pytest.raises(ValueError, match="closing or already closed"):
        S.start_order(s, cashier, "counter")
    with pytest.raises(ValueError, match="closing or already closed"):
        X.refund(s, manager, manager, invoice, D("1"), "Late refund")

    with pytest.raises(PermissionError, match="manager permission"):
        X.approve_day_close(s, cashier, day)
    X.approve_day_close(s, manager, day)
    assert closing.status == "closed"
    assert closing.approved_by == manager.id
    with pytest.raises(ValueError, match="closing or already closed"):
        S.start_order(s, cashier, "counter")


def test_day_close_requires_a_different_manager_to_approve(env):
    s, manager, _, _ = env
    day = date.fromordinal(date.today().toordinal() - 1)
    X.prepare_day_close(s, manager, day, D(0), D(0))
    with pytest.raises(PermissionError, match="different manager"):
        X.approve_day_close(s, manager, day)

    second_manager = User(
        username="manager2", full_name="Second Manager", role="manager", password_hash="x",
    )
    s.add(second_manager)
    s.flush()
    X.approve_day_close(s, second_manager, day)


def test_day_close_cannot_be_prepared_with_an_open_order(env):
    s, _, cashier, item = env
    order = S.start_order(s, cashier, "counter")
    S.add_item(s, order, item, 1)
    with pytest.raises(ValueError, match="pending orders and open tables"):
        X.prepare_day_close(s, cashier, date.today(), D(0), D(0))


def test_inventory_einvoice_upi(env):
    s, mgr, cashier, it = env
    ing = Ingredient(name="Rice", stock=D(10), low_stock_at=D(5)); sup = Supplier(name="S"); s.add_all([ing, sup]); s.flush()
    X.wastage(s, ing.id, D(6)); assert X.low_stock(s) == [ing]
    po = X.create_po(s, sup.id, ing.id, D(20), D(40)); X.receive_po(s, po)
    assert ing.stock == D(24)
    with pytest.raises(ValueError): X.receive_po(s, po)
    o = S.start_order(s, cashier, "counter"); S.add_item(s, o, it, 2); s.flush()
    inv = S.settle(s, o, cashier, [("upi", S.bill_for(o).grand_total, "txn1")])
    p = X.einvoice_payload(inv, o, {"Gstin": "27AAAAA0000A1Z5"}, {"Gstin": "27BBBBB0000B1Z5"})
    assert p["ValDtls"]["TotInvVal"] == float(inv.grand_total) and p["ItemList"][0]["HsnCd"] == "9963"
    assert "am=10.50" in X.upi_uri("a@upi", "S", D("10.5"))

def test_table_transfer_merge_and_customer_favorites(env):
    s, mgr, cashier, item = env
    hall = Hall(name="Dining room"); s.add(hall); s.flush()
    first = DiningTable(hall_id=hall.id, name="A1")
    second = DiningTable(hall_id=hall.id, name="A2")
    third = DiningTable(hall_id=hall.id, name="A3")
    s.add_all([first, second, third]); s.flush()

    target = S.start_order(s, cashier, "dine_in", first.id)
    S.add_item(s, target, item, 1)
    s.flush(); S.generate_kots(s, target, cashier)
    X.transfer_table_order(s, cashier, target, second)
    assert target.table_id == second.id
    assert first.status == "available" and second.status == "running"

    source = S.start_order(s, cashier, "dine_in", third.id)
    S.add_item(s, source, item, 2)
    s.flush(); source_kots = S.generate_kots(s, source, cashier)
    X.merge_table_orders(s, cashier, source, target)
    s.flush()
    assert source.status == "merged" and third.status == "available"
    assert sum(line.qty for line in target.items) == 3
    assert s.get(Kot, source_kots[0].id).order_id == target.id

    customer = Customer(name="Repeat Guest", phone="1234567890")
    s.add(customer); s.flush()
    target.customer_id = customer.id
    assert S.customer_favorites(s, customer.id) == []

    favorite_order = S.start_order(s, cashier, "counter")
    favorite_order.customer_id = customer.id
    S.add_item(s, favorite_order, item, 3)
    s.flush()
    S.settle(s, favorite_order, cashier, [("cash", S.bill_for(favorite_order).grand_total, "")])
    assert [favorite.id for favorite in S.customer_favorites(s, customer.id)] == [item.id]

def test_split_bill_keeps_table_occupied_until_both_invoices_settle(env):
    s, _, cashier, item = env
    hall = Hall(name="Split room"); s.add(hall); s.flush()
    table = DiningTable(hall_id=hall.id, name="B1"); s.add(table); s.flush()
    order = S.start_order(s, cashier, "dine_in", table.id)
    line = S.add_item(s, order, item, 2); s.flush()
    split = X.split_bill(s, cashier, order, {line.id: 1})
    for bill_order in (order, split):
        due = S.bill_for(bill_order).grand_total
        S.settle(s, bill_order, cashier, [("cash", due, "")])
    assert table.status == "cleaning"
