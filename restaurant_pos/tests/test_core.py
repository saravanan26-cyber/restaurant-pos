from decimal import Decimal as D
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.models import *
from app.billing import compute_bill, LineIn
from app import services as S

def test_gst():
    b = compute_bill([LineIn(2, D("100"), D("5"), False)], round_to_rupee=False)
    assert (b.taxable, b.cgst + b.sgst, b.grand_total) == (D("200.00"), D("10.00"), D("210.00"))
    b = compute_bill([LineIn(1, D("105"), D("5"), True)], round_to_rupee=False)
    assert (b.taxable, b.cgst, b.sgst, b.grand_total) == (D("100.00"), D("2.50"), D("2.50"), D("105.00"))
    assert compute_bill([LineIn(1, D("100"), D("18"), False)], interstate=True).igst == D("18.00")

def test_flow():
    e = create_engine("sqlite://"); Base.metadata.create_all(e)
    with Session(e) as s:
        u = User(username="a", full_name="A", role="restaurant_admin", password_hash=S.hash_password("pw"))
        h = Hall(name="AC"); s.add_all([u, h]); s.flush()
        t = DiningTable(hall_id=h.id, name="T1")
        k1, k2 = Kitchen(name="K1"), Kitchen(name="Bev"); s.add_all([t, k1, k2]); s.flush()
        c1, c2 = Category(name_en="Biryani", kitchen_id=k1.id), Category(name_en="Juice", kitchen_id=k2.id)
        s.add_all([c1, c2]); s.flush()
        bir = MenuItem(sku="B1", name_en="Chicken Biryani", category_id=c1.id, price=D("200"))
        jui = MenuItem(sku="J1", name_en="Lime Juice", category_id=c2.id, price=D("50"))
        s.add_all([bir, jui]); s.flush()
        assert S.login(s, "a", "pw") and not S.login(s, "a", "bad")
        o = S.start_order(s, u, "dine_in", t.id)
        assert S.start_order(s, u, "dine_in", t.id) is o          # no duplicate table order
        S.add_item(s, o, bir, 2); S.add_item(s, o, jui, 2); s.flush()
        assert len(S.generate_kots(s, o, u)) == 2                  # split per kitchen
        S.add_item(s, o, bir, 1); s.flush()
        ks = S.generate_kots(s, o, u)
        assert len(ks) == 1 and ks[0].lines[0].qty == 1 and ks[0].kind == "additional"
        assert S.generate_kots(s, o, u) == []                      # unchanged => nothing re-sent
        b = S.bill_for(o)
        S.settle(s, o, u, [("cash", D("400"), ""), ("upi", b.grand_total - D("400"), "ref1")])
        assert o.status == "closed" and t.status == "cleaning"

def test_first_order_multi_kitchen_all_new_and_cancel_needs_reason():
    import pytest
    e = create_engine("sqlite://"); Base.metadata.create_all(e)
    with Session(e) as s:
        u = User(username="a", full_name="A", role="manager", password_hash="x"); s.add(u)
        k1, k2 = Kitchen(name="K1"), Kitchen(name="K2"); s.add_all([k1, k2]); s.flush()
        c1, c2 = Category(name_en="A", kitchen_id=k1.id), Category(name_en="B", kitchen_id=k2.id); s.add_all([c1, c2]); s.flush()
        i1 = MenuItem(sku="1", name_en="x", category_id=c1.id, price=D("10")); i2 = MenuItem(sku="2", name_en="y", category_id=c2.id, price=D("10"))
        s.add_all([i1, i2]); s.flush()
        o = S.start_order(s, u, "counter"); oi = S.add_item(s, o, i1, 2); S.add_item(s, o, i2, 1); s.flush()
        assert {k.kind for k in S.generate_kots(s, o, u)} == {"new"}
        with pytest.raises(ValueError): S.cancel_item(s, u, u, oi, 1, " ")
        S.cancel_item(s, u, u, oi, 1, "wrong item"); k = S.generate_kots(s, o, u)
        assert k[0].kind == "cancel"

def test_ready_alert_feedback_trend():
    import pytest
    e = create_engine("sqlite://"); Base.metadata.create_all(e)
    with Session(e) as s:
        u = User(username="m", full_name="M", role="manager", password_hash="x"); h = Hall(name="H"); s.add_all([u, h]); s.flush()
        t = DiningTable(hall_id=h.id, name="1"); s.add(t); s.flush()
        o = S.start_order(s, u, "dine_in", t.id); k = Kot(order_id=o.id, created_by=u.id); s.add(k); s.flush()
        S.advance_kot(s, k); S.advance_kot(s, k)
        assert k.status == "ready" and s.query(StaffCall).filter_by(kind="order_ready").count() == 1
        S.assign_kot(s, u, k, u); assert k.assigned_to == u.id
        with pytest.raises(ValueError): S.add_feedback(s, o.id, 9)
        S.add_feedback(s, o.id, 5, "great")
        assert S.sales_trend(s) == {}
