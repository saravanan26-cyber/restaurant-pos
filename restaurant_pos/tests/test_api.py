from decimal import Decimal as D
from datetime import date

import pytest
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import create_engine, select
from sqlalchemy.dialects import mssql
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from starlette.requests import Request

from app import api
from app import services as S
from app.models import (
    Base, Category, CreditNote, DiningTable, Hall, Invoice, Kitchen, Kot, MenuItem, Order,
    OrderCancellation, OrderDetails, Outlet, OutletSetting, Payment, Setting, User, UserAccessProfile,
)


@pytest.fixture
def api_db(monkeypatch):
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    test_sessions = sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(api, "SessionLocal", test_sessions)
    with test_sessions.begin() as session:
        cashier = User(
            username="cashier", full_name="Test Cashier", role="cashier",
            password_hash=S.hash_password("pass"),
        )
        kitchen = Kitchen(name="Test Kitchen")
        hall = Hall(name="Test Hall")
        session.add_all([cashier, kitchen, hall])
        session.flush()
        category = Category(name_en="Meals", kitchen_id=kitchen.id)
        session.add(category)
        session.flush()
        item = MenuItem(
            sku="TEST-1", name_en="Test meal", category_id=category.id, price=D("200.00"),
            gst_rate=D("5.00"), gst_applicable=True, tax_inclusive=False, hsn_sac="9963",
        )
        table = DiningTable(hall_id=hall.id, name="A1")
        session.add_all([item, table])
    yield test_sessions, cashier.id, item.id, table.id
    engine.dispose()


def test_quote_uses_database_price_and_item_tax(api_db):
    sessions, _, item_id, _ = api_db
    payload = api.QuoteRequest(lines=[api.BillLineRequest(item_id=item_id, quantity=1)])
    with sessions() as session:
        _, _, quote = api._calculate_quote(session, payload.lines)
    assert quote == {
        "subtotal": "200.00",
        "taxable": "200.00",
        "cgst": "5.00",
        "sgst": "5.00",
        "igst": "0.00",
        "service_charge": "0.00",
        "container_charge": "0.00",
        "round_off": "0.00",
        "total": "210.00",
        "tax_label": "GST",
    }


def test_global_tax_settings_disable_or_override_item_tax(api_db):
    sessions, _, item_id, _ = api_db
    payload = api.QuoteRequest(lines=[api.BillLineRequest(item_id=item_id, quantity=1)])
    with sessions.begin() as session:
        session.add_all([
            Setting(key="tax_enabled", value="false"),
            Setting(key="tax_label", value="VAT"),
        ])
    with sessions() as session:
        _, _, disabled_quote = api._calculate_quote(session, payload.lines)
    assert disabled_quote["total"] == "200.00"
    assert disabled_quote["cgst"] == "0.00"
    assert disabled_quote["tax_label"] == "VAT"
    invoice = api.create_invoice(api.InvoiceRequest(
        order_type="takeaway", payment_method="cash", amount_received=D("200"),
        lines=[api.BillLineRequest(item_id=item_id, quantity=1)],
    ), {"id": api_db[1]})
    assert invoice["totals"]["total"] == "200.00"
    with sessions.begin() as session:
        session.get(Setting, "tax_enabled").value = "true"
        session.add(Setting(key="tax_rate", value="10"))
    with sessions() as session:
        _, _, override_quote = api._calculate_quote(session, payload.lines)
    assert override_quote["cgst"] == "10.00"
    assert override_quote["sgst"] == "10.00"
    assert override_quote["total"] == "220.00"


def test_native_order_items_use_global_tax_override(api_db):
    sessions, cashier_id, item_id, _ = api_db
    with sessions.begin() as session:
        session.add_all([
            Setting(key="tax_enabled", value="true"),
            Setting(key="tax_rate", value="7.5"),
        ])
        session.flush()
        item = session.get(MenuItem, item_id)
        order = S.start_order(session, session.get(User, cashier_id), "takeaway")
        line = S.add_item(session, order, item)
        assert line.gst_rate == D("7.5")


def test_admin_setup_creates_hall_table_category_and_menu_item(api_db):
    user = {"id": api_db[1], "permissions": ["settings", "menu"]}
    hall = api.create_hall(api.HallRequest(name="Patio"), user)
    table = api.create_table(hall["id"], api.TableRequest(name="P1", capacity=6), user)
    category = api.create_category(api.CategoryRequest(name="Lunch"), user)
    item = api.create_menu_item(api.MenuItemRequest(
        sku="LUNCH-1", name="Lunch bowl", category_id=category["id"], price=D("150"),
    ), user)
    setup = api.get_setup(user)
    assert table["hall"] == "Patio"
    assert setup["halls"][0]["tables"][0]["name"] == "P1"
    assert setup["menu_items"][0]["id"] == item["id"]


def test_new_outlet_copies_setup_and_keeps_menu_isolated(api_db):
    sessions, cashier_id, item_id, _ = api_db
    with sessions.begin() as session:
        session.add(Outlet(id=1, name="Main Outlet"))
        session.add_all([
            OutletSetting(outlet_id=1, key="restaurant_name", value="Main"),
            OutletSetting(outlet_id=1, key="tax_enabled", value="true"),
            OutletSetting(outlet_id=1, key="global_gst_enabled", value="true"),
            OutletSetting(outlet_id=1, key="global_cgst_rate", value="2.5"),
            OutletSetting(outlet_id=1, key="global_sgst_rate", value="2.5"),
        ])
    admin = {"id": cashier_id, "permissions": ["settings", "menu"], "outlet_id": 1}
    copied_outlet = api.create_outlet(api.OutletRequest(name="Second Outlet"), admin)
    outlet_user = {**admin, "outlet_id": copied_outlet["id"]}
    token = api._issue_token(cashier_id)
    request = Request({
        "type": "http",
        "headers": [(b"x-outlet-id", str(copied_outlet["id"]).encode())],
    })
    authenticated_user = api._current_user(
        HTTPAuthorizationCredentials(scheme="Bearer", credentials=token),
        request,
    )
    assert authenticated_user["outlet_id"] == copied_outlet["id"]
    api._revoke_token(token)

    with sessions.begin() as session:
        original_item = session.get(MenuItem, item_id)
        original_item.price = D("300.00")
        original_item.dine_price = D("300.00")
        original_item.parcel_price = D("300.00")
        copied_item = session.scalar(select(MenuItem).where(
            MenuItem.outlet_id == copied_outlet["id"],
        ))
        copied_category_id = copied_item.category_id
        copied_item_id = copied_item.id

    assert [item["id"] for item in api.get_menu(outlet_user)] == [copied_item_id]
    with sessions() as session:
        _, _, quote = api._calculate_quote(
            session, [api.BillLineRequest(item_id=copied_item_id, quantity=1)],
            "dine_in", copied_outlet["id"],
        )
    assert quote["subtotal"] == "200.00"

    duplicate = api.create_menu_item(api.MenuItemRequest(
        sku="SECOND", name="Second meal", category_id=copied_category_id,
        dine_price=D("100"), parcel_price=D("150"), cgst_rate=D("2.5"),
        sgst_rate=D("2.5"), container_charge=D("10"), service_charge=D("5"),
    ), outlet_user)
    assert duplicate["id"] != copied_item_id
    with pytest.raises(HTTPException) as duplicate_code:
        api.create_menu_item(api.MenuItemRequest(
            sku="SECOND", name="Another meal", category_id=copied_category_id,
            dine_price=D("100"), parcel_price=D("100"),
        ), outlet_user)
    assert duplicate_code.value.status_code == 409

    with sessions() as session:
        _, _, parcel_quote = api._calculate_quote(
            session, [api.BillLineRequest(item_id=duplicate["id"], quantity=1)],
            "delivery", copied_outlet["id"],
        )
    assert parcel_quote["subtotal"] == "150.00"
    assert parcel_quote["cgst"] == "3.75"
    assert parcel_quote["sgst"] == "3.75"
    assert parcel_quote["container_charge"] == "10.00"
    assert parcel_quote["service_charge"] == "5.00"

    with sessions() as session:
        with pytest.raises(HTTPException) as unavailable:
            api._calculate_quote(
                session, [api.BillLineRequest(item_id=item_id, quantity=1)],
                "dine_in", copied_outlet["id"],
            )
    assert unavailable.value.status_code == 422


def test_menu_update_preserves_fields_not_editable_in_web_request(api_db):
    sessions, cashier_id, item_id, _ = api_db
    with sessions.begin() as session:
        item = session.get(MenuItem, item_id)
        item.name_ta = "சோதனை உணவு"
        item.hsn_sac = "998877"
        item.uom = "box"
        item.image_path = "menu/test.png"
    payload = api.MenuItemRequest(
        sku="TEST-1", name="Updated meal", category_id=1, price=D("225"),
        gst_rate=D("5"), tax_inclusive=False, veg=True, available=True,
    )
    api.update_menu_item(item_id, payload, {"id": cashier_id, "permissions": ["menu"]})
    with sessions() as session:
        updated = session.get(MenuItem, item_id)
        assert updated.name_en == "Updated meal"
        assert updated.name_ta == "சோதனை உணவு"
        assert updated.hsn_sac == "998877"
        assert updated.uom == "box"
        assert updated.image_path == "menu/test.png"


def test_menu_and_table_boolean_filters_compile_for_sql_server():
    menu_sql = str(select(MenuItem).where(MenuItem.available).compile(dialect=mssql.dialect()))
    table_sql = str(select(DiningTable).where(DiningTable.active).compile(dialect=mssql.dialect()))
    assert "menu_items.available = 1" in menu_sql
    assert "dining_tables.active = 1" in table_sql


def test_sold_out_menu_item_cannot_be_saved_to_order(api_db):
    sessions, cashier_id, item_id, _ = api_db
    with sessions.begin() as session:
        session.get(MenuItem, item_id).available = False

    with pytest.raises(HTTPException) as unavailable:
        api.save_order(api.OrderRequest(
            order_type="takeaway",
            lines=[api.BillLineRequest(item_id=item_id, quantity=1)],
        ), {"id": cashier_id, "permissions": ["pos"], "outlet_id": 1})

    assert unavailable.value.status_code == 422
    with sessions() as session:
        assert session.scalar(select(Order.id)) is None


def test_held_order_is_persisted_without_sending_kot_and_can_resume(api_db):
    sessions, cashier_id, item_id, _ = api_db
    user = {"id": cashier_id, "permissions": ["pos"], "outlet_id": 1}
    payload = api.OrderRequest(
        order_type="takeaway",
        lines=[api.BillLineRequest(item_id=item_id, quantity=2, note="No onions")],
    )

    held = api.hold_order(payload, user)

    with sessions() as session:
        order = session.get(Order, held["id"])
        assert order.status == "held"
        assert order.items[0].qty == 2
        assert order.items[0].note == "No onions"
        assert session.scalar(select(Kot.id)) is None
    assert api.get_held_orders(user)[0]["id"] == held["id"]

    resumed = api.resume_order(held["id"], user)

    assert resumed == {"id": held["id"], "order_no": held["order_no"]}
    with sessions() as session:
        assert session.get(Order, held["id"]).status == "open"


def test_partial_refund_keeps_invoice_and_records_approval_and_method(api_db):
    sessions, cashier_id, item_id, _ = api_db
    with sessions.begin() as session:
        manager = User(
            username="manager", full_name="Manager", role="manager",
            password_hash=S.hash_password("manager-password"),
        )
        session.add(manager)
    invoice = api.create_invoice(api.InvoiceRequest(
        order_type="takeaway", payment_method="cash", amount_received=D("210.00"),
        lines=[api.BillLineRequest(item_id=item_id, quantity=1)],
    ), {"id": cashier_id, "permissions": ["pos"], "outlet_id": 1})

    refund = api.create_refund(invoice["id"], api.RefundRequest(
        amount=D("200.00"), method="upi", reason="Customer returned one item",
        manager_username="manager", manager_password="manager-password",
    ), {"id": cashier_id, "permissions": ["pos"], "outlet_id": 1})

    with sessions() as session:
        original = session.get(Invoice, invoice["id"])
        note = session.scalar(select(CreditNote))
        assert original.grand_total == D("210.00")
        assert note.invoice_id == original.id
        assert note.amount == D("200.00")
        assert note.method == "upi"
        assert note.approved_by != cashier_id
        report = api.X.day_end_summary(session, date.today(), 1)
        assert report["refunds"] == D("200.00")
        assert report["refunds_by_method"] == {"upi": D("200.00")}
    assert refund["invoice_no"] == invoice["invoice_no"]
    assert api.get_recent_invoices({"permissions": ["reports"], "outlet_id": 1})[0]["status"] == "Partially refunded"


def test_unpaid_bill_cancellation_requires_manager_and_is_reported(api_db):
    sessions, cashier_id, item_id, table_id = api_db
    with sessions.begin() as session:
        session.add(User(
            username="manager", full_name="Manager", role="manager",
            password_hash=S.hash_password("manager-password"),
        ))
    user = {"id": cashier_id, "permissions": ["pos"], "outlet_id": 1}
    order = api.save_order(api.OrderRequest(
        order_type="dine_in", table_id=table_id,
        lines=[api.BillLineRequest(item_id=item_id, quantity=1)],
    ), user)
    request = api.CancelOrderRequest(
        reason="Customer changed their mind",
        manager_username="manager", manager_password="wrong-password",
    )
    with pytest.raises(HTTPException) as approval_error:
        api.cancel_order(order["id"], request, user)
    assert approval_error.value.status_code == 403

    request.manager_password = "manager-password"
    result = api.cancel_order(order["id"], request, user)

    with sessions() as session:
        cancelled = session.get(Order, order["id"])
        record = session.get(OrderCancellation, order["id"])
        assert cancelled.status == "cancelled"
        assert session.get(DiningTable, table_id).status == "available"
        assert session.scalar(select(Invoice.id)) is None
        assert record.reason == request.reason
        assert record.cancelled_by == cashier_id
    assert result["status"] == "cancelled"
    history = api.get_cancellations({"permissions": ["reports"], "outlet_id": 1})
    assert history[0]["order_no"] == order["order_no"]
    report = api.get_cancellation_report(date.today(), {"permissions": ["reports"], "outlet_id": 1})
    assert report["cashiers"][0]["cancellations"] == 1


def test_cash_invoice_persists_and_returns_change(api_db):
    sessions, cashier_id, item_id, table_id = api_db
    payload = api.InvoiceRequest(
        order_type="dine_in",
        table_id=table_id,
        payment_method="cash",
        amount_received=D("250.00"),
        lines=[api.BillLineRequest(item_id=item_id, quantity=1, note="No onions")],
    )
    result = api.create_invoice(payload, {"id": cashier_id})
    with sessions() as session:
        invoice = session.scalar(select(Invoice))
        order = session.scalar(select(Order))
        payment = session.scalar(select(Payment))
        assert invoice.invoice_no == result["invoice_no"]
        assert order.status == "closed"
        assert payment.amount == D("210.00")
        assert session.get(DiningTable, table_id).status == "cleaning"
    assert result["totals"]["total"] == "210.00"
    assert result["change"] == "40.00"
    assert result["items"][0]["note"] == "No onions"
    assert api.mark_table_available(table_id, {"id": cashier_id}) == {"id": table_id, "status": "available"}


def test_failed_non_cash_payment_rolls_back_order(api_db):
    sessions, cashier_id, item_id, table_id = api_db
    payload = api.InvoiceRequest(
        order_type="dine_in",
        table_id=table_id,
        payment_method="upi",
        amount_received=D("250.00"),
        lines=[api.BillLineRequest(item_id=item_id, quantity=1)],
    )
    with pytest.raises(HTTPException) as error:
        api.create_invoice(payload, {"id": cashier_id})
    assert "only cash can give change" in error.value.detail
    with sessions() as session:
        assert session.scalar(select(Invoice)) is None
        assert session.scalar(select(Order)) is None


def test_web_kot_updates_only_unsent_quantity_and_saves_platform(api_db):
    sessions, cashier_id, item_id, _ = api_db
    user = {"id": cashier_id}
    first = api.OrderRequest(
        order_type="delivery",
        delivery_platform="Swiggy",
        source_order_no="SW-42",
        lines=[api.BillLineRequest(item_id=item_id, quantity=1)],
    )
    saved = api.save_order(first, user)
    assert saved["kots"]
    updated = api.OrderRequest(
        order_id=saved["id"],
        order_type="delivery",
        delivery_platform="swiggy",
        source_order_no="SW-42",
        lines=[api.BillLineRequest(item_id=item_id, quantity=2)],
    )
    updated_result = api.save_order(updated, user)
    assert updated_result["kots"]
    with sessions() as session:
        tickets = list(session.scalars(select(Kot).order_by(Kot.id)))
        details = session.get(OrderDetails, saved["id"])
        assert [ticket.kind for ticket in tickets] == ["new", "additional"]
        assert details.channel == "Swiggy"
        assert details.source_order_no == "SW-42"
    kitchen_user = {"id": cashier_id, "permissions": ["kds"]}
    listed = api.get_kots(kitchen_user)
    assert [ticket["status"] for ticket in listed] == ["pending", "pending"]
    advanced = api.advance_kot(listed[0]["id"], kitchen_user)
    assert advanced["status"] == "preparing"
    invoice = api.create_invoice(api.InvoiceRequest(
        order_id=saved["id"], order_type="delivery", delivery_platform="Swiggy",
        source_order_no="SW-42", payment_method="cash", amount_received=D("420"),
        lines=[api.BillLineRequest(item_id=item_id, quantity=2)],
    ), user)
    assert invoice["order_id"] == saved["id"]
    with sessions() as session:
        assert session.scalar(select(Order.id)) == saved["id"]
        assert len(list(session.scalars(select(Kot)))) == 2


def test_custom_report_permission_blocks_pos_but_allows_reports(api_db):
    sessions, cashier_id, item_id, _ = api_db
    with pytest.raises(HTTPException) as billing_only_settings:
        api.get_setup({"id": cashier_id, "permissions": ["pos"]})
    assert billing_only_settings.value.status_code == 403
    with sessions.begin() as session:
        session.add(UserAccessProfile(user_id=cashier_id, permissions_json='["reports"]'))
    with sessions() as session:
        detached_account = S.login(session, "cashier", "pass")
    assert detached_account is not None and S.can(detached_account, "reports")
    login = api.login(api.LoginRequest(username="cashier", password="pass"))
    user = api._current_user(HTTPAuthorizationCredentials(
        scheme="Bearer", credentials=login["token"],
    ))
    assert user["permissions"] == ["reports"]
    with pytest.raises(HTTPException) as error:
        api.get_menu(user)
    assert error.value.status_code == 403
    assert api.get_recent_invoices(user) == []


def test_day_end_api_reconciles_then_manager_approves_and_locks(api_db):
    sessions, cashier_id, item_id, _ = api_db
    cashier = {"id": cashier_id, "permissions": ["pos", "shift"]}
    invoice = api.create_invoice(api.InvoiceRequest(
        order_type="takeaway", payment_method="cash", amount_received=D("210.00"),
        lines=[api.BillLineRequest(item_id=item_id, quantity=1)],
    ), cashier)
    day = date.today()
    prepared = api.prepare_day_end(api.DayClosePrepareRequest(
        business_date=day, opening_cash=D("100"), actual_cash=D("310"),
    ), cashier)
    assert prepared["closing"]["status"] == "draft"
    assert prepared["report"]["grand_total"] == "210.00"
    assert prepared["report"]["expected_cash"] == "310.00"

    with pytest.raises(HTTPException) as locked:
        api.create_invoice(api.InvoiceRequest(
            order_type="takeaway", payment_method="cash", amount_received=D("210"),
            lines=[api.BillLineRequest(item_id=item_id, quantity=1)],
        ), cashier)
    assert locked.value.status_code == 422

    with sessions.begin() as session:
        manager = User(
            username="manager", full_name="Manager", role="manager", password_hash="x",
        )
        session.add(manager)
        session.flush()
        manager_id = manager.id
    closed = api.approve_day_end(day, {"id": manager_id, "permissions": ["day_close_approve"]})
    assert closed["closing"]["status"] == "closed"
    assert closed["closing"]["approved_by"] == manager_id
    report = api.get_day_end(day, {"id": cashier_id, "permissions": ["reports"]})
    assert report["report"]["net_sales"] == "210.00"
    assert report["report"]["date"] == day.isoformat()


def test_login_protects_menu_and_tables(api_db):
    _, _, item_id, table_id = api_db
    with pytest.raises(HTTPException) as error:
        api._current_user(None)
    assert error.value.status_code == 401
    login = api.login(api.LoginRequest(username="cashier", password="pass"))
    user = api._current_user(HTTPAuthorizationCredentials(
        scheme="Bearer", credentials=login["token"],
    ))
    assert api.get_menu(user)[0]["id"] == item_id
    assert api.get_available_tables(user)[0]["id"] == table_id


def test_quick_day_end_closes_and_advances_billing_date(api_db):
    from datetime import timedelta

    sessions, cashier_id, item_id, _ = api_db
    with sessions.begin() as session:
        session.add(Outlet(id=1, name="Main Outlet"))
    today = date.today()
    tomorrow = today + timedelta(days=1)
    user = {"id": cashier_id, "permissions": ["pos", "shift", "reports"], "outlet_id": 1}

    api.create_invoice(api.InvoiceRequest(
        order_type="takeaway", payment_method="cash", amount_received=D("210.00"),
        lines=[api.BillLineRequest(item_id=item_id, quantity=1)],
    ), user)
    closed = api.close_day_end(api.DayCloseQuickRequest(business_date=today), user)
    assert closed["closing"]["status"] == "closed"
    assert closed["billing_date"] == tomorrow.isoformat()
    assert closed["current_date"] == today.isoformat()
    assert closed["report"]["net_sales"] == "210.00"

    next_inv = api.create_invoice(api.InvoiceRequest(
        order_type="takeaway", payment_method="cash", amount_received=D("210.00"),
        lines=[api.BillLineRequest(item_id=item_id, quantity=1)],
    ), user)
    assert next_inv["created_at"].startswith(tomorrow.isoformat())
    recent = api.get_recent_invoices(user)
    assert {row["date"] for row in recent} == {today.isoformat(), tomorrow.isoformat()}
    day_end_tomorrow = api.get_day_end(None, user)
    assert day_end_tomorrow["billing_date"] == tomorrow.isoformat()
    assert day_end_tomorrow["report"]["net_sales"] == "210.00"


def test_bulk_table_creation_range_and_descending_validation(api_db):
    sessions, cashier_id, _, _ = api_db
    with sessions.begin() as session:
        session.add(Outlet(id=1, name="Main Outlet"))
    admin = {"id": cashier_id, "permissions": ["settings", "pos"], "outlet_id": 1}
    hall = api.create_hall(api.HallRequest(name="Main Hall"), admin)

    with pytest.raises(HTTPException) as descending:
        api.create_tables_bulk(
            hall["id"],
            api.BulkTableRequest(from_no=10, to_no=1, slots=["A", "B"]),
            admin,
        )
    assert descending.value.status_code == 422

    first = api.create_tables_bulk(
        hall["id"],
        api.BulkTableRequest(from_no=1, to_no=6, slots=["A", "B", "C", "D"]),
        admin,
    )
    assert [row["name"] for row in first["created"]] == ["1", "2", "3", "4", "5", "6"]
    assert first["slots"] == ["A", "B", "C", "D"]

    second = api.create_tables_bulk(
        hall["id"],
        api.BulkTableRequest(from_no=9, to_no=10, slots=["A", "B", "C", "D", "E"]),
        admin,
    )
    assert [row["name"] for row in second["created"]] == ["9", "10"]

    setup = api.get_setup(admin)
    created_hall = next(h for h in setup["halls"] if h["id"] == hall["id"])
    assert [t["name"] for t in created_hall["tables"]] == ["1", "2", "3", "4", "5", "6", "9", "10"]
    assert created_hall["tables"][-1]["slots"] == ["A", "B", "C", "D", "E"]


def test_solo_bill_allows_parallel_non_overlapping_slots_on_same_table(api_db):
    sessions, cashier_id, item_id, table_id = api_db
    with sessions.begin() as session:
        session.add(Outlet(id=1, name="Main Outlet"))
        api._write_table_slots_map(session, 1, {str(table_id): ["A", "B", "C", "D"]})
    user = {"id": cashier_id, "permissions": ["pos"], "outlet_id": 1}

    order_ab = api.save_order(api.OrderRequest(
        order_type="dine_in",
        table_id=table_id,
        table_slots=["A", "B"],
        lines=[api.BillLineRequest(item_id=item_id, quantity=1)],
    ), user)
    assert order_ab["table"] == "A1 (A,B)"

    with pytest.raises(HTTPException) as overlap:
        api.save_order(api.OrderRequest(
            order_type="dine_in",
            table_id=table_id,
            table_slots=["B", "C"],
            lines=[api.BillLineRequest(item_id=item_id, quantity=1)],
        ), user)
    assert overlap.value.status_code == 409

    order_cd = api.save_order(api.OrderRequest(
        order_type="dine_in",
        table_id=table_id,
        table_slots=["C", "D"],
        lines=[api.BillLineRequest(item_id=item_id, quantity=1)],
    ), user)
    assert order_cd["table"] == "A1 (C,D)"
    assert order_cd["id"] != order_ab["id"]

    floor = api.get_floor_tables(user)
    table_row = next(row for row in floor if row["id"] == table_id)
    assert table_row["occupied_slots"] == ["A", "B", "C", "D"]
    assert len(table_row["active_bills"]) == 2
    assert {b["label"] for b in table_row["active_bills"]} == {"A1 (A,B)", "A1 (C,D)"}

    reloaded_ab = api.get_order_detail(order_ab["id"], user)
    assert reloaded_ab["table_label"] == "A1 (A,B)"
    assert reloaded_ab["table_slots"] == ["A", "B"]
    assert len(reloaded_ab["items"]) == 1
    assert reloaded_ab["items"][0]["item_id"] == item_id
    assert reloaded_ab["items"][0]["quantity"] == 1

    inv_ab = api.create_invoice(api.InvoiceRequest(
        order_id=order_ab["id"],
        order_type="dine_in",
        table_id=table_id,
        table_slots=["A", "B"],
        payment_method="cash",
        amount_received=D("210.00"),
        lines=[api.BillLineRequest(item_id=item_id, quantity=1)],
    ), user)
    assert inv_ab["table"] == "A1 (A,B)"
    floor_mid = next(row for row in api.get_floor_tables(user) if row["id"] == table_id)
    assert floor_mid["status"] == "running"
    assert floor_mid["occupied_slots"] == ["C", "D"]

    api.create_invoice(api.InvoiceRequest(
        order_id=order_cd["id"],
        order_type="dine_in",
        table_id=table_id,
        table_slots=["C", "D"],
        payment_method="cash",
        amount_received=D("210.00"),
        lines=[api.BillLineRequest(item_id=item_id, quantity=1)],
    ), user)
    floor_done = next(row for row in api.get_floor_tables(user) if row["id"] == table_id)
    assert floor_done["status"] == "cleaning"
    assert floor_done["occupied_slots"] == []
