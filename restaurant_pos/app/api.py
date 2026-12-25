"""Local web API for the SQL Server-backed POS billing workflow."""
import secrets
import threading
import time
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
from decimal import Decimal
from json import dumps, loads
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import aliased

from . import config, extras as X, services as S
from .billing import D, LineIn, compute_bill
from .db import SessionLocal, init_db
from .models import (
    ACTIVE_ORDER, Category, CreditNote, Customer, DayClosing, DiningTable, Hall, Invoice, Kitchen, Kot,
    MenuItem, Order, OrderCancellation, OrderDetails, OrderItem, Outlet, OutletSetting, Payment,
    Printer, Setting, User, UserAccessProfile,
)
from .printing import kot_text

TOKEN_TTL_SECONDS = 8 * 60 * 60
_tokens: dict[str, tuple[int, float]] = {}
_tokens_lock = threading.Lock()
_bearer = HTTPBearer(auto_error=False)
UI_PERMISSIONS = (
    "pos", "reports", "menu", "inventory", "customers", "staff", "settings", "kds",
    "shift", "day_close_approve",
)
ASSIGNABLE_PERMISSIONS = frozenset((*UI_PERMISSIONS, "*"))

@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


app = FastAPI(title="Restaurant POS Billing API", version="1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH"],
    allow_headers=["Authorization", "Content-Type", "X-Outlet-Id"],
)


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=50)
    password: str = Field(min_length=1, max_length=256)


class ApprovalCredentials(BaseModel):
    manager_username: str = Field(min_length=1, max_length=50)
    manager_password: str = Field(min_length=1, max_length=256)


class CancelOrderRequest(ApprovalCredentials):
    reason: str = Field(min_length=1, max_length=200)


class RefundRequest(ApprovalCredentials):
    amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    reason: str = Field(min_length=1, max_length=200)
    method: Literal["cash", "upi", "card", "bank"] = "cash"


class CustomerRequest(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    phone: str = Field(min_length=1, max_length=20)


class BillLineRequest(BaseModel):
    item_id: int = Field(gt=0)
    quantity: int = Field(ge=1, le=500)
    note: str = Field(default="", max_length=200)


class QuoteRequest(BaseModel):
    lines: list[BillLineRequest] = Field(min_length=1, max_length=100)
    order_type: Literal["dine_in", "takeaway", "delivery"] = "dine_in"


TABLE_SLOTS = ("A", "B", "C", "D", "E")


def _normalize_slots(slots: list[str] | None) -> list[str]:
    if not slots:
        return []
    wanted = {slot.strip().upper() for slot in slots if slot and slot.strip()}
    return [slot for slot in TABLE_SLOTS if slot in wanted]


def _parse_slot_text(value: str | None) -> list[str]:
    if not value:
        return []
    return _normalize_slots(value.split(","))


def _table_sort_key(name: str) -> tuple[int, int, str]:
    stripped = name.strip()
    if stripped.isdigit():
        return (0, int(stripped), stripped)
    return (1, 0, stripped.casefold())


def _read_table_slots_map(session, outlet_id: int) -> dict[str, list[str]]:
    raw = session.scalar(select(OutletSetting.value).where(
        OutletSetting.outlet_id == outlet_id, OutletSetting.key == "table_slots",
    ))
    if not raw:
        return {}
    try:
        parsed = loads(raw)
        if isinstance(parsed, dict):
            return {
                str(key): _normalize_slots(value)
                for key, value in parsed.items()
                if isinstance(value, list)
            }
    except (ValueError, TypeError):
        pass
    return {}


def _write_table_slots_map(session, outlet_id: int, slots_map: dict[str, list[str]]) -> None:
    if session.get(Outlet, outlet_id) is None:
        return
    _write_outlet_setting(session, outlet_id, "table_slots", dumps(slots_map))


def _table_label(table_name: str, slots: list[str]) -> str:
    return f"{table_name} ({','.join(slots)})" if slots else table_name


class OrderRequest(QuoteRequest):
    order_id: int | None = Field(default=None, gt=0)
    order_type: Literal["dine_in", "takeaway", "delivery"]
    table_id: int | None = Field(default=None, gt=0)
    customer_id: int | None = Field(default=None, gt=0)
    order_note: str = Field(default="", max_length=255)
    table_slots: list[Literal["A", "B", "C", "D", "E"]] = Field(default_factory=list, max_length=5)
    delivery_platform: str | None = Field(default=None, max_length=20)
    source_order_no: str = Field(default="", max_length=80)


class InvoiceRequest(OrderRequest):
    payment_method: Literal["cash", "upi", "card"]
    amount_received: Decimal = Field(gt=0, max_digits=12, decimal_places=2)


class HallRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    description: str = Field(default="", max_length=255)


class OutletRequest(BaseModel):
    name: str = Field(min_length=1, max_length=100)


class TableRequest(BaseModel):
    name: str = Field(min_length=1, max_length=30)
    capacity: int = Field(default=1, ge=1, le=100)
    slots: list[Literal["A", "B", "C", "D", "E"]] | None = Field(default=None, max_length=5)


class BulkTableRequest(BaseModel):
    from_no: int = Field(ge=1, le=9999)
    to_no: int = Field(ge=1, le=9999)
    slots: list[Literal["A", "B", "C", "D", "E"]] = Field(default_factory=list, max_length=5)


class CategoryRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    kitchen_id: int | None = Field(default=None, gt=0)
    parent_id: int | None = Field(default=None, gt=0)


class MenuItemRequest(BaseModel):
    sku: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=120)
    category_id: int = Field(gt=0)
    price: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=2)
    dine_price: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=2)
    parcel_price: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=2)
    veg: bool = True
    available: bool = True
    gst_applicable: bool = True
    gst_rate: Decimal | None = Field(default=None, ge=0, le=100, max_digits=5, decimal_places=2)
    cgst_rate: Decimal | None = Field(default=None, ge=0, le=100, max_digits=5, decimal_places=2)
    sgst_rate: Decimal | None = Field(default=None, ge=0, le=100, max_digits=5, decimal_places=2)
    container_charge: Decimal = Field(default=Decimal(0), ge=0, max_digits=12, decimal_places=2)
    service_charge: Decimal = Field(default=Decimal(0), ge=0, max_digits=12, decimal_places=2)
    tax_inclusive: bool = False
    kitchen_id: int | None = Field(default=None, gt=0)


class KitchenRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    printer_id: int | None = Field(default=None, gt=0)


class PrinterRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    address: str = Field(min_length=1, max_length=200)
    kind: Literal["windows", "network", "usb"] = "windows"
    paper_mm: Literal[58, 80] = 80
    copies: int = Field(default=1, ge=1, le=5)
    auto_print: bool = True


class SettingsRequest(BaseModel):
    restaurant_name: str = Field(min_length=1, max_length=100)
    bill_footer: str = Field(default="", max_length=255)
    tax_enabled: bool = True
    tax_label: str = Field(default="GST", min_length=1, max_length=30)
    tax_rate: Decimal | None = Field(default=None, ge=0, le=100, max_digits=5, decimal_places=2)
    global_gst_enabled: bool = False
    global_cgst_rate: Decimal = Field(default=Decimal("2.5"), ge=0, le=100, max_digits=5, decimal_places=2)
    global_sgst_rate: Decimal = Field(default=Decimal("2.5"), ge=0, le=100, max_digits=5, decimal_places=2)
    global_service_enabled: bool = False
    global_service_pct: Decimal = Field(default=Decimal("0"), ge=0, le=100, max_digits=5, decimal_places=2)
    bill_font_size: int = Field(default=12, ge=8, le=24)
    billing_printer_id: int | None = Field(default=None, gt=0)
    delivery_platforms: list[str] = Field(default_factory=lambda: ["Swiggy", "Zomato", "Other"], max_length=12)


class UserRequest(BaseModel):
    username: str = Field(min_length=1, max_length=50)
    full_name: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=8, max_length=256)
    permissions: list[str] = Field(min_length=1, max_length=11)


class UserUpdateRequest(BaseModel):
    full_name: str = Field(min_length=1, max_length=100)
    password: str | None = Field(default=None, min_length=8, max_length=256)
    active: bool
    permissions: list[str] = Field(min_length=1, max_length=11)


class DayClosePrepareRequest(BaseModel):
    business_date: date
    opening_cash: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    actual_cash: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    variance_reason: str = Field(default="", max_length=200)


class DayCloseQuickRequest(BaseModel):
    business_date: date | None = None


def _money(value: Decimal) -> str:
    return format(value, ".2f")


def _read_settings(session, outlet_id: int | None = None) -> dict:
    if outlet_id is None:
        outlet_id = session.scalar(select(Outlet.id).where(Outlet.active).order_by(Outlet.id).limit(1))
    outlet = session.get(Outlet, outlet_id) if outlet_id else None
    stored = {
        setting.key: setting.value
        for setting in session.scalars(select(OutletSetting).where(OutletSetting.outlet_id == outlet_id))
    } if outlet_id else {}
    if not outlet:
        stored = {setting.key: setting.value for setting in session.scalars(select(Setting))}
    platforms = loads(stored["delivery_platforms"]) if stored.get("delivery_platforms") else ["Swiggy", "Zomato", "Other"]
    if not isinstance(platforms, list) or not all(isinstance(item, str) for item in platforms):
        raise ValueError("The saved delivery platform list is invalid.")
    printer_value = stored.get("billing_printer_id", "")
    return {
        "restaurant_name": stored.get("restaurant_name", outlet.name if outlet else config.RESTAURANT_NAME),
        "bill_footer": stored.get("bill_footer", "Thank you! Visit again"),
        "tax_enabled": stored.get("tax_enabled", "true").lower() == "true",
        "tax_label": stored.get("tax_label", "GST"),
        "tax_rate": stored.get("tax_rate") or None,
        "_legacy_database": outlet is None,
        "global_gst_enabled": stored.get("global_gst_enabled", "true").lower() == "true",
        "global_cgst_rate": stored.get("global_cgst_rate", "2.5"),
        "global_sgst_rate": stored.get("global_sgst_rate", "2.5"),
        "global_service_enabled": stored.get("global_service_enabled", "false").lower() == "true",
        "global_service_pct": stored.get("global_service_pct", "0"),
        "bill_font_size": int(stored.get("bill_font_size", "12")),
        "billing_printer_id": int(printer_value) if printer_value else None,
        "delivery_platforms": platforms,
    }


def _effective_tax_rates(item: MenuItem, settings: dict) -> tuple[Decimal, Decimal]:
    if not settings["tax_enabled"]:
        return D(0), D(0)
    if settings["_legacy_database"] and settings["tax_rate"] is not None:
        legacy_rate = D(settings["tax_rate"])
        return legacy_rate / 2, legacy_rate / 2
    if settings["global_gst_enabled"]:
        return D(settings["global_cgst_rate"]), D(settings["global_sgst_rate"])
    if not item.gst_applicable:
        return D(0), D(0)
    if item.cgst_rate or item.sgst_rate:
        return D(item.cgst_rate), D(item.sgst_rate)
    return D(item.gst_rate) / 2, D(item.gst_rate) / 2


def _calculate_quote(
    session, lines: list[BillLineRequest], order_type: str = "dine_in", outlet_id: int = 1,
):
    item_ids = {line.item_id for line in lines}
    items = {
        item.id: item
        for item in session.scalars(
            select(MenuItem).where(
                MenuItem.id.in_(item_ids), MenuItem.available, MenuItem.outlet_id == outlet_id,
            )
        )
    }
    if len(items) != len(item_ids):
        raise HTTPException(status_code=422, detail="One or more menu items are unavailable.")

    settings = _read_settings(session, outlet_id)
    is_dine_in = order_type == "dine_in"
    prices = {
        item.id: (item.dine_price or item.price) if is_dine_in else (item.parcel_price or item.price)
        for item in items.values()
    }
    bill = compute_bill([
        LineIn(
            line.quantity, prices[item.id], sum(_effective_tax_rates(item, settings)), item.tax_inclusive,
            cgst_rate=_effective_tax_rates(item, settings)[0],
            sgst_rate=_effective_tax_rates(item, settings)[1],
            container_charge=item.container_charge,
            service_charge=item.service_charge,
        )
        for line in lines
        for item in (items[line.item_id],)
    ], service_pct=D(settings["global_service_pct"]) if settings["global_service_enabled"] else D(0),
        global_service_enabled=settings["global_service_enabled"])
    subtotal = sum(
        (D(line.quantity) * prices[line.item_id] for line in lines),
        D(0),
    )
    quote = {
        "subtotal": _money(subtotal),
        "taxable": _money(bill.taxable),
        "cgst": _money(bill.cgst),
        "sgst": _money(bill.sgst),
        "igst": _money(bill.igst),
        "service_charge": _money(bill.service_charge),
        "container_charge": _money(bill.container_charge),
        "round_off": _money(bill.round_off),
        "total": _money(bill.grand_total),
        "tax_label": settings["tax_label"],
    }
    return items, bill, quote


def _selected_outlet(user: dict) -> int:
    if "outlet_id" in user and user["outlet_id"] is None:
        raise HTTPException(status_code=422, detail="Select an outlet before using this feature.")
    return int(user.get("outlet_id", 1))


def _outlets(session) -> list[dict]:
    return [
        {"id": outlet.id, "name": outlet.name}
        for outlet in session.scalars(select(Outlet).where(Outlet.active).order_by(Outlet.id))
    ]


def _user_can(user: dict, permission: str) -> bool:
    if "permissions" in user:
        permissions = user["permissions"]
        return "*" in permissions or permission in permissions
    with SessionLocal() as session:
        account = session.get(User, user["id"])
        return bool(account and S.can(account, permission))


def _require_any(user: dict, *permissions: str) -> None:
    if not any(_user_can(user, permission) for permission in permissions):
        raise HTTPException(status_code=403, detail="This account does not have access to this feature.")


def _permissions_for(account: User) -> list[str]:
    permissions = [permission for permission in UI_PERMISSIONS if S.can(account, permission)]
    if S.can(account, "*"):
        permissions.append("*")
    return permissions


def _validate_user_permissions(permissions: list[str]) -> None:
    if len(set(permissions)) != len(permissions) or any(
        permission not in ASSIGNABLE_PERMISSIONS for permission in permissions
    ):
        raise HTTPException(status_code=422, detail="Choose valid, non-duplicate access permissions.")
    if "*" in permissions and len(permissions) != 1:
        raise HTTPException(status_code=422, detail="Full access cannot be combined with individual permissions.")


def _write_setting(session, key: str, value: str) -> None:
    setting = session.get(Setting, key)
    if setting is None:
        session.add(Setting(key=key, value=value))
    else:
        setting.value = value


def _write_outlet_setting(session, outlet_id: int, key: str, value: str) -> None:
    setting = session.get(OutletSetting, (outlet_id, key))
    if setting is None:
        session.add(OutletSetting(outlet_id=outlet_id, key=key, value=value))
    else:
        setting.value = value


def _menu_values(payload: MenuItemRequest) -> dict:
    dine_price = payload.dine_price if payload.dine_price is not None else payload.price
    parcel_price = payload.parcel_price if payload.parcel_price is not None else payload.price
    if dine_price is None or parcel_price is None:
        raise HTTPException(status_code=422, detail="Enter both dine-in and parcel prices.")
    cgst_rate = payload.cgst_rate
    sgst_rate = payload.sgst_rate
    if cgst_rate is None or sgst_rate is None:
        combined_rate = payload.gst_rate if payload.gst_rate is not None else D(5)
        cgst_rate = combined_rate / 2 if cgst_rate is None else cgst_rate
        sgst_rate = combined_rate / 2 if sgst_rate is None else sgst_rate
    if cgst_rate + sgst_rate > 100:
        raise HTTPException(status_code=422, detail="Combined CGST and SGST cannot exceed 100%.")
    if not payload.name.strip() or not payload.sku.strip():
        raise HTTPException(status_code=422, detail="Item name and food code are required.")
    return {
        "dine_price": dine_price,
        "parcel_price": parcel_price,
        "cgst_rate": cgst_rate,
        "sgst_rate": sgst_rate,
        "gst_rate": cgst_rate + sgst_rate,
    }


def _save_menu_item(
    session, payload: MenuItemRequest, outlet_id: int = 1, item_id: int | None = None,
) -> MenuItem:
    menu_values = _menu_values(payload)
    values = {
        "item_id": item_id,
        "outlet_id": outlet_id,
        "sku": payload.sku.strip(),
        "name_en": payload.name.strip(),
        "name_ta": "",
        "category_id": payload.category_id,
        "kitchen_id": payload.kitchen_id,
        "price": menu_values["dine_price"],
        **menu_values,
        "gst_applicable": payload.gst_applicable,
        "tax_inclusive": payload.tax_inclusive,
        "container_charge": payload.container_charge,
        "service_charge": payload.service_charge,
        "hsn_sac": "9963",
        "veg": payload.veg,
        "available": payload.available,
        "uom": "plate",
        "image_path": "",
    }
    if session.get_bind().dialect.name == "mssql":
        saved_id = session.execute(text("""
            EXEC dbo.save_menu_item
                @item_id = :item_id, @sku = :sku, @name_en = :name_en,
                @name_ta = :name_ta, @category_id = :category_id, @kitchen_id = :kitchen_id,
                @outlet_id = :outlet_id, @price = :price, @dine_price = :dine_price,
                @parcel_price = :parcel_price, @gst_applicable = :gst_applicable,
                @gst_rate = :gst_rate, @cgst_rate = :cgst_rate, @sgst_rate = :sgst_rate,
                @tax_inclusive = :tax_inclusive, @container_charge = :container_charge,
                @service_charge = :service_charge, @hsn_sac = :hsn_sac, @veg = :veg,
                @available = :available, @uom = :uom, @image_path = :image_path
        """), values).scalar_one()
        session.expire_all()
        item = session.get(MenuItem, saved_id)
        if item is None:
            raise RuntimeError("The menu save procedure did not return a saved menu item.")
        return item

    if item_id is None:
        item = MenuItem(
            outlet_id=outlet_id, sku=values["sku"], name_en=values["name_en"],
            category_id=payload.category_id, price=values["price"],
            dine_price=values["dine_price"], parcel_price=values["parcel_price"],
            veg=payload.veg, available=payload.available, gst_applicable=payload.gst_applicable,
            gst_rate=values["gst_rate"], cgst_rate=values["cgst_rate"], sgst_rate=values["sgst_rate"],
            container_charge=payload.container_charge, service_charge=payload.service_charge,
            tax_inclusive=payload.tax_inclusive, kitchen_id=payload.kitchen_id,
        )
        session.add(item)
        session.flush()
        return item

    item = session.get(MenuItem, item_id)
    if item is None or item.outlet_id != outlet_id:
        raise HTTPException(status_code=404, detail="Menu item not found.")
    item.sku = values["sku"]
    item.name_en = values["name_en"]
    item.category_id = payload.category_id
    item.price = values["price"]
    item.dine_price = values["dine_price"]
    item.parcel_price = values["parcel_price"]
    item.veg = payload.veg
    item.available = payload.available
    item.gst_applicable = payload.gst_applicable
    item.gst_rate = values["gst_rate"]
    item.cgst_rate = values["cgst_rate"]
    item.sgst_rate = values["sgst_rate"]
    item.container_charge = payload.container_charge
    item.service_charge = payload.service_charge
    item.tax_inclusive = payload.tax_inclusive
    item.kitchen_id = payload.kitchen_id
    return item


def _issue_token(user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    with _tokens_lock:
        _tokens[token] = (user_id, time.monotonic() + TOKEN_TTL_SECONDS)
    return token


def _revoke_token(token: str) -> None:
    with _tokens_lock:
        _tokens.pop(token, None)


def _current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    request: Request = None,
) -> dict:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(status_code=401, detail="Please sign in.")
    with _tokens_lock:
        token_data = _tokens.get(credentials.credentials)
        if token_data and token_data[1] <= time.monotonic():
            _tokens.pop(credentials.credentials, None)
            token_data = None
    if token_data is None:
        raise HTTPException(status_code=401, detail="Session expired. Please sign in again.")
    selected_outlet = None
    if request is not None:
        raw_outlet = request.headers.get("X-Outlet-Id")
        if raw_outlet:
            try:
                selected_outlet = int(raw_outlet)
            except ValueError as error:
                raise HTTPException(status_code=422, detail="Choose a valid outlet.") from error
    with SessionLocal() as session:
        user = session.get(User, token_data[0])
        if not user or not user.active:
            _revoke_token(credentials.credentials)
            raise HTTPException(status_code=401, detail="This account is inactive.")
        outlets = _outlets(session)
        if selected_outlet is not None and not any(outlet["id"] == selected_outlet for outlet in outlets):
            raise HTTPException(status_code=404, detail="Outlet not found or inactive.")
        settings = _read_settings(session, selected_outlet)
        outlet_id = selected_outlet if outlets else 1
        return {
            "id": user.id,
            "username": user.username,
            "full_name": user.full_name,
            "restaurant_name": settings["restaurant_name"],
            "permissions": _permissions_for(user),
            "delivery_platforms": settings["delivery_platforms"],
            "outlets": outlets,
            "outlet_id": outlet_id,
            "billing_date": S.get_billing_date(session, outlet_id).isoformat(),
            "current_date": date.today().isoformat(),
        }


def _approval_user(session, credentials: ApprovalCredentials, permission: str) -> User:
    approver = S.login(
        session, credentials.manager_username.strip(), credentials.manager_password,
    )
    if approver is None or not S.can(approver, permission):
        raise HTTPException(status_code=403, detail=f"Manager approval for {permission} is required.")
    return approver


@app.post("/api/login")
def login(payload: LoginRequest):
    with SessionLocal() as session:
        user = S.login(session, payload.username, payload.password)
        if not user:
            raise HTTPException(status_code=401, detail="Invalid username or password.")
        permissions = _permissions_for(user)
        if not permissions:
            raise HTTPException(status_code=403, detail="This account has no enabled application access.")
        settings = _read_settings(session)
        outlets = _outlets(session)
        default_outlet_id = outlets[0]["id"] if outlets else None
        return {
            "token": _issue_token(user.id),
            "user": {
                "username": user.username,
                "full_name": user.full_name,
                "restaurant_name": settings["restaurant_name"],
                "permissions": permissions,
                "delivery_platforms": settings["delivery_platforms"],
                "outlets": outlets,
                "outlet_id": None,
                "billing_date": S.get_billing_date(session, default_outlet_id).isoformat(),
                "current_date": date.today().isoformat(),
            },
        }


@app.post("/api/logout")
def logout(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    _user: dict = Depends(_current_user),
):
    if credentials:
        _revoke_token(credentials.credentials)
    return {"ok": True}


@app.get("/api/me")
def get_me(user: dict = Depends(_current_user)):
    return user


@app.get("/api/menu")
def get_menu(
    user: dict = Depends(_current_user),
    order_type: Literal["dine_in", "takeaway", "delivery"] = "dine_in",
):
    _require_any(user, "pos", "menu")
    outlet_id = _selected_outlet(user)
    with SessionLocal() as session:
        sold_counts = dict(session.execute(
            select(OrderItem.item_id, func.sum(OrderItem.qty))
            .join(Order, Order.id == OrderItem.order_id)
            .where(
                Order.outlet_id == outlet_id,
                Order.status == "closed",
                Order.created_at >= datetime.now() - timedelta(days=30),
                OrderItem.qty > 0,
            )
            .group_by(OrderItem.item_id)
        ).all())
        items = session.scalars(
            select(MenuItem).where(
                MenuItem.available, MenuItem.outlet_id == outlet_id,
            ).order_by(MenuItem.name_en)
        )
        return [
            {
                "id": item.id,
                "sku": item.sku,
                "name": item.name_en,
                "category": item.category.name_en,
                "price": float(
                    (item.dine_price or item.price)
                    if order_type == "dine_in"
                    else (item.parcel_price or item.price)
                ),
                "dine_price": float(item.dine_price or item.price),
                "parcel_price": float(item.parcel_price or item.price),
                "gst_rate": float(item.gst_rate) if item.gst_applicable else 0,
                "cgst_rate": float(item.cgst_rate),
                "sgst_rate": float(item.sgst_rate),
                "tax_inclusive": item.tax_inclusive,
                "container_charge": float(item.container_charge),
                "service_charge": float(item.service_charge),
                "veg": item.veg,
                "available": item.available,
                "sold_count": int(sold_counts.get(item.id, 0)),
            }
            for item in items
        ]


@app.get("/api/customers")
def get_customers(user: dict = Depends(_current_user)):
    _require_any(user, "pos", "customers")
    with SessionLocal() as session:
        return [
            {"id": customer.id, "name": customer.name, "phone": customer.phone}
            for customer in session.scalars(select(Customer).order_by(Customer.name))
        ]


@app.post("/api/customers")
def create_customer(payload: CustomerRequest, user: dict = Depends(_current_user)):
    _require_any(user, "pos", "customers")
    name = payload.name.strip()
    phone = payload.phone.strip()
    if not name or not phone:
        raise HTTPException(status_code=422, detail="Customer name and phone are required.")
    try:
        with SessionLocal.begin() as session:
            if session.scalar(select(Customer.id).where(Customer.phone == phone)):
                raise HTTPException(status_code=409, detail="That phone number is already registered.")
            customer = Customer(name=name, phone=phone)
            session.add(customer)
            session.flush()
            return {"id": customer.id, "name": customer.name, "phone": customer.phone}
    except IntegrityError as error:
        raise HTTPException(status_code=409, detail="That phone number is already registered.") from error


def _table_occupancy_map(session, outlet_id: int) -> tuple[dict[int, list[str]], set[int]]:
    occupied, full_tables, _ = _table_active_state(session, outlet_id)
    return occupied, full_tables


def _table_active_state(
    session, outlet_id: int,
) -> tuple[dict[int, list[str]], set[int], dict[int, list[dict]]]:
    active_orders = list(session.scalars(select(Order).where(
        Order.outlet_id == outlet_id,
        Order.order_type == "dine_in",
        Order.table_id.is_not(None),
        Order.status.in_(ACTIVE_ORDER),
    ).order_by(Order.id)))
    occupied: dict[int, set[str]] = {}
    full_tables: set[int] = set()
    active_bills: dict[int, list[dict]] = {}
    for order in active_orders:
        details = session.get(OrderDetails, order.id)
        table = session.get(DiningTable, order.table_id)
        slots = _parse_slot_text(details.source_order_no if details else "")
        if slots:
            occupied.setdefault(order.table_id, set()).update(slots)
        else:
            full_tables.add(order.table_id)
        active_bills.setdefault(order.table_id, []).append({
            "order_id": order.id,
            "order_no": order.order_no,
            "slots": slots,
            "label": _table_label(table.name if table else str(order.table_id), slots),
            "item_count": sum(line.qty for line in order.items if line.qty > 0),
            "status": order.status,
        })
    return (
        {table_id: [slot for slot in TABLE_SLOTS if slot in values] for table_id, values in occupied.items()},
        full_tables,
        active_bills,
    )


@app.get("/api/tables")
def get_available_tables(user: dict = Depends(_current_user)):
    _require_any(user, "pos", "settings")
    outlet_id = _selected_outlet(user)
    with SessionLocal() as session:
        slots_map = _read_table_slots_map(session, outlet_id)
        occupied_map, full_tables = _table_occupancy_map(session, outlet_id)
        tables = sorted(
            session.scalars(
                select(DiningTable)
                .join(Hall).where(
                    DiningTable.active, Hall.outlet_id == outlet_id,
                )
            ),
            key=lambda table: (table.hall_id, _table_sort_key(table.name)),
        )
        result = []
        for table in tables:
            slots = slots_map.get(str(table.id), ["A", "B", "C", "D"])
            occupied_slots = occupied_map.get(table.id, [])
            has_full = table.id in full_tables
            has_free_slot = bool(slots) and not has_full and any(slot not in occupied_slots for slot in slots)
            if table.status == "available" or (table.status in ("running", "occupied", "bill_requested") and has_free_slot):
                result.append({
                    "id": table.id, "name": table.name, "hall": table.hall.name,
                    "capacity": table.capacity, "status": table.status,
                    "slots": slots, "occupied_slots": occupied_slots,
                    "has_full_order": has_full,
                })
        return result


@app.get("/api/tables/floor")
def get_floor_tables(user: dict = Depends(_current_user)):
    _require_any(user, "pos")
    outlet_id = _selected_outlet(user)
    with SessionLocal() as session:
        slots_map = _read_table_slots_map(session, outlet_id)
        occupied_map, full_tables, active_bills_map = _table_active_state(session, outlet_id)
        tables = sorted(
            session.scalars(
                select(DiningTable).join(Hall).where(
                    DiningTable.active, Hall.outlet_id == outlet_id,
                )
            ),
            key=lambda table: (table.hall_id, _table_sort_key(table.name)),
        )
        return [
            {
                "id": table.id, "name": table.name, "hall": table.hall.name,
                "capacity": table.capacity, "status": table.status,
                "slots": slots_map.get(str(table.id), ["A", "B", "C", "D"]),
                "occupied_slots": occupied_map.get(table.id, []),
                "has_full_order": table.id in full_tables,
                "active_bills": active_bills_map.get(table.id, []),
            }
            for table in tables
        ]


@app.patch("/api/tables/{table_id}/available")
def mark_table_available(table_id: int, user: dict = Depends(_current_user)):
    _require_any(user, "pos")
    outlet_id = _selected_outlet(user)
    with SessionLocal.begin() as session:
        table = session.get(DiningTable, table_id)
        if table is None or not table.active:
            raise HTTPException(status_code=404, detail="Table not found.")
        if table.hall.outlet_id != outlet_id:
            raise HTTPException(status_code=404, detail="Table not found in the selected outlet.")
        if table.status != "cleaning":
            raise HTTPException(status_code=409, detail="Only a table marked for cleaning can be made available.")
        table.status = "available"
        return {"id": table.id, "status": table.status}


@app.post("/api/billing/quote")
def quote_bill(payload: QuoteRequest, user: dict = Depends(_current_user)):
    _require_any(user, "pos")
    outlet_id = _selected_outlet(user)
    with SessionLocal() as session:
        _, _, quote = _calculate_quote(session, payload.lines, payload.order_type, outlet_id)
        return quote


def _prepare_order(
    session, payload: OrderRequest, user: dict, items: dict[int, MenuItem], *, send_kots: bool = True,
):
    outlet_id = _selected_outlet(user)
    S.ensure_business_day_open(session, outlet_id=outlet_id)
    settings = _read_settings(session, outlet_id)
    if payload.order_type == "delivery":
        if not payload.delivery_platform:
            raise HTTPException(status_code=422, detail="Choose a delivery platform.")
        platform = next(
            (name for name in settings["delivery_platforms"]
             if name.casefold() == payload.delivery_platform.strip().casefold()),
            None,
        )
        if platform is None:
            raise HTTPException(status_code=422, detail="Choose a configured delivery platform.")
    elif payload.delivery_platform is not None:
        raise HTTPException(status_code=422, detail="A delivery platform can only be used for delivery orders.")
    else:
        platform = "direct"

    if payload.order_type == "dine_in" and payload.table_id is None:
        raise HTTPException(status_code=422, detail="Select a table for dine-in.")
    if payload.order_type != "dine_in" and payload.table_id is not None:
        raise HTTPException(status_code=422, detail="A table can only be used for dine-in.")
    selected_slots = _normalize_slots(payload.table_slots) if payload.order_type == "dine_in" else []
    if payload.order_type != "dine_in" and payload.table_slots:
        raise HTTPException(status_code=422, detail="Table slots can only be used for dine-in orders.")
    keys = [(line.item_id, line.note) for line in payload.lines]
    if len(set(keys)) != len(keys):
        raise HTTPException(status_code=422, detail="Each item and kitchen note must appear only once.")

    order = session.get(Order, payload.order_id) if payload.order_id else None
    table = session.get(DiningTable, payload.table_id) if payload.table_id else None
    if payload.table_id and (not table or not table.active):
        raise HTTPException(status_code=409, detail="That table is unavailable.")
    if table and table.hall.outlet_id != outlet_id:
        raise HTTPException(status_code=409, detail="That table belongs to a different outlet.")
    customer = session.get(Customer, payload.customer_id) if payload.customer_id else None
    if payload.customer_id and customer is None:
        raise HTTPException(status_code=404, detail="Customer not found.")
    if order:
        if order.status not in ACTIVE_ORDER:
            raise HTTPException(status_code=409, detail="That order is already closed.")
        if order.outlet_id != outlet_id:
            raise HTTPException(status_code=404, detail="Order not found in the selected outlet.")
        if order.cashier_id != user["id"] and not _user_can(user, "staff"):
            raise HTTPException(status_code=403, detail="You can only update orders created by your account.")
        if order.order_type != payload.order_type or order.table_id != payload.table_id:
            raise HTTPException(status_code=409, detail="Order type and table cannot be changed after starting the order.")
    else:
        if payload.order_id:
            raise HTTPException(status_code=404, detail="Order not found.")
        if table:
            occupied_map, full_tables = _table_occupancy_map(session, outlet_id)
            if table.status == "cleaning":
                raise HTTPException(status_code=409, detail="Mark that table available before starting an order.")
            if selected_slots:
                if table.id in full_tables:
                    raise HTTPException(status_code=409, detail="That table already has an active full-table order.")
                overlap = set(selected_slots).intersection(occupied_map.get(table.id, []))
                if overlap:
                    raise HTTPException(
                        status_code=409,
                        detail=f"Slot {', '.join(sorted(overlap))} is already in service on table {table.name}.",
                    )
            elif table.status != "available" or table.id in full_tables or occupied_map.get(table.id):
                raise HTTPException(status_code=409, detail="That table is no longer available.")
        cashier = session.get(User, user["id"])
        order = S.start_order(
            session, cashier, payload.order_type, table.id if table else None,
            outlet_id, allow_shared=bool(selected_slots),
        )
        session.add(OrderDetails(order_id=order.id))
        if payload.order_type == "dine_in":
            table = order.table
    order.customer_id = payload.customer_id

    details = session.get(OrderDetails, order.id)
    if details is None:
        details = OrderDetails(order_id=order.id)
        session.add(details)
    details.channel = platform
    details.order_note = payload.order_note.strip()
    if payload.order_type == "dine_in":
        details.source_order_no = ",".join(selected_slots) if selected_slots else details.source_order_no
    else:
        details.source_order_no = payload.source_order_no.strip()

    current = {(line.item_id, line.note): line for line in order.items}
    for request_line in payload.lines:
        item = items[request_line.item_id]
        cgst_rate, sgst_rate = _effective_tax_rates(item, settings)
        rate = cgst_rate + sgst_rate
        price = (item.dine_price or item.price) if payload.order_type == "dine_in" else (item.parcel_price or item.price)
        line = current.pop((item.id, request_line.note), None)
        if line is None:
            line = OrderItem(
                order=order,
                item=item,
                qty=request_line.quantity,
                unit_price=price,
                gst_rate=rate,
                cgst_rate=cgst_rate,
                sgst_rate=sgst_rate,
                container_charge=item.container_charge,
                service_charge=item.service_charge,
                tax_inclusive=item.tax_inclusive,
                note=request_line.note,
                kot_sent_qty=0,
            )
            session.add(line)
        else:
            line.qty = request_line.quantity
            line.unit_price = price
            line.gst_rate = rate
            line.cgst_rate = cgst_rate
            line.sgst_rate = sgst_rate
            line.container_charge = item.container_charge
            line.service_charge = item.service_charge
    for removed_line in current.values():
        removed_line.qty = 0

    generated = S.generate_kots(session, order, session.get(User, user["id"])) if send_kots else []
    for kot in generated:
        kitchen = session.get(Kitchen, kot.kitchen_id) if kot.kitchen_id else None
        printer = session.get(Printer, kitchen.printer_id) if kitchen and kitchen.printer_id else None
        if printer and printer.auto_print:
            width = 32 if printer.paper_mm == 58 else 48
            S.queue_print(session, "kot", kot.id, printer.id, kot_text(kot, order, width))
    return order, table, generated


@app.get("/api/orders/held")
def get_held_orders(user: dict = Depends(_current_user)):
    _require_any(user, "pos")
    outlet_id = _selected_outlet(user)
    with SessionLocal() as session:
        query = select(Order).where(
            Order.outlet_id == outlet_id,
            Order.status == "held",
        )
        if not _user_can(user, "staff"):
            query = query.where(Order.cashier_id == user["id"])
        return [
            {
                "id": order.id,
                "order_no": order.order_no,
                "order_type": order.order_type,
                "created_at": order.created_at.isoformat(),
                "item_count": sum(line.qty for line in order.items if line.qty > 0),
            }
            for order in session.scalars(query.order_by(Order.created_at.desc()))
        ]


@app.post("/api/orders/hold")
def hold_order(payload: OrderRequest, user: dict = Depends(_current_user)):
    _require_any(user, "pos")
    try:
        with SessionLocal.begin() as session:
            items, _, _ = _calculate_quote(
                session, payload.lines, payload.order_type, _selected_outlet(user),
            )
            order, _, _ = _prepare_order(session, payload, user, items, send_kots=False)
            order.status = "held"
            return {"id": order.id, "order_no": order.order_no}
    except (ValueError, PermissionError) as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@app.post("/api/orders/{order_id}/resume")
def resume_order(order_id: int, user: dict = Depends(_current_user)):
    _require_any(user, "pos")
    outlet_id = _selected_outlet(user)
    with SessionLocal.begin() as session:
        order = session.get(Order, order_id)
        if order is None or order.outlet_id != outlet_id:
            raise HTTPException(status_code=404, detail="Held order not found.")
        if order.status != "held":
            raise HTTPException(status_code=409, detail="That order is not on hold.")
        if order.cashier_id != user["id"] and not _user_can(user, "staff"):
            raise HTTPException(status_code=403, detail="You can only resume orders created by your account.")
        order.status = "open"
        return {"id": order.id, "order_no": order.order_no}


@app.get("/api/orders/{order_id}")
def get_order_detail(order_id: int, user: dict = Depends(_current_user)):
    _require_any(user, "pos", "reports")
    outlet_id = _selected_outlet(user)
    with SessionLocal() as session:
        order = session.get(Order, order_id)
        if order is None or order.outlet_id != outlet_id:
            raise HTTPException(status_code=404, detail="Order not found in the selected outlet.")
        details = session.get(OrderDetails, order.id)
        slots = _parse_slot_text(details.source_order_no if details else "") if order.order_type == "dine_in" else []
        table = session.get(DiningTable, order.table_id) if order.table_id else None
        customer = session.get(Customer, order.customer_id) if order.customer_id else None
        return {
            "id": order.id,
            "order_no": order.order_no,
            "order_type": order.order_type,
            "status": order.status,
            "table_id": order.table_id,
            "table_name": table.name if table else None,
            "table_label": _table_label(table.name, slots) if table else None,
            "table_slots": slots,
            "delivery_platform": details.channel if order.order_type == "delivery" and details else None,
            "source_order_no": details.source_order_no if order.order_type == "delivery" and details else "",
            "customer_id": order.customer_id,
            "customer_name": customer.name if customer else None,
            "order_note": details.order_note if details else "",
            "items": [
                {
                    "item_id": line.item_id,
                    "name": line.item.name_en,
                    "category": line.item.category.name_en,
                    "price": float(line.unit_price),
                    "veg": line.item.veg,
                    "available": line.item.available,
                    "quantity": line.qty,
                    "note": line.note,
                }
                for line in order.items
                if line.qty > 0
            ],
        }


@app.post("/api/orders")
def save_order(payload: OrderRequest, user: dict = Depends(_current_user)):
    _require_any(user, "pos")
    try:
        with SessionLocal.begin() as session:
            items, _, _ = _calculate_quote(
                session, payload.lines, payload.order_type, _selected_outlet(user),
            )
            order, table, kots = _prepare_order(session, payload, user, items)
            details = session.get(OrderDetails, order.id)
            customer = session.get(Customer, order.customer_id) if order.customer_id else None
            slots = _parse_slot_text(details.source_order_no if details else "") if order.order_type == "dine_in" else []
            return {
                "id": order.id,
                "order_no": order.order_no,
                "table": _table_label(table.name, slots) if table else None,
                "table_slots": slots,
                "kots": [kot.kot_no for kot in kots],
            }
    except (ValueError, PermissionError) as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@app.post("/api/orders/{order_id}/cancel")
def cancel_order(
    order_id: int, payload: CancelOrderRequest, user: dict = Depends(_current_user),
):
    _require_any(user, "pos")
    outlet_id = _selected_outlet(user)
    reason = payload.reason.strip()
    if not reason:
        raise HTTPException(status_code=422, detail="A cancellation reason is required.")
    with SessionLocal.begin() as session:
        order = session.get(Order, order_id)
        if order is None or order.outlet_id != outlet_id:
            raise HTTPException(status_code=404, detail="Order not found in the selected outlet.")
        if order.status not in ACTIVE_ORDER:
            raise HTTPException(status_code=409, detail="Only an unpaid active bill can be cancelled.")
        if order.cashier_id != user["id"] and not _user_can(user, "staff"):
            raise HTTPException(status_code=403, detail="You can only cancel orders created by your account.")
        approver = _approval_user(session, payload, "cancel")
        order.status = "cancelled"
        session.add(OrderCancellation(
            order_id=order.id,
            cancelled_by=user["id"],
            approved_by=approver.id,
            reason=reason,
        ))
        S.audit(session, session.get(User, user["id"]), "cancel_bill",
                f"{order.order_no}: {reason}", approver)
        if order.table_id is not None:
            another_active_order = session.scalar(select(Order.id).where(
                Order.table_id == order.table_id,
                Order.id != order.id,
                Order.status.in_(ACTIVE_ORDER),
            ).limit(1))
            if another_active_order is None:
                order.table.status = "available"
        return {
            "id": order.id,
            "order_no": order.order_no,
            "status": order.status,
            "approved_by": approver.full_name,
        }


@app.get("/api/cancellations")
def get_cancellations(user: dict = Depends(_current_user)):
    _require_any(user, "reports")
    outlet_id = _selected_outlet(user)
    cashier = aliased(User)
    approver = aliased(User)
    with SessionLocal() as session:
        rows = session.execute(
            select(OrderCancellation, Order, cashier, approver)
            .join(Order, Order.id == OrderCancellation.order_id)
            .join(cashier, cashier.id == OrderCancellation.cancelled_by)
            .join(approver, approver.id == OrderCancellation.approved_by)
            .where(Order.outlet_id == outlet_id)
            .order_by(OrderCancellation.at.desc())
            .limit(500)
        ).all()
        return [
            {
                "order_no": order.order_no,
                "cashier": cashier.full_name,
                "approved_by": approver.full_name,
                "reason": cancellation.reason,
                "at": cancellation.at.isoformat(),
            }
            for cancellation, order, cashier, approver in rows
        ]


@app.get("/api/reports/cancellations")
def get_cancellation_report(
    business_date: date | None = None, user: dict = Depends(_current_user),
):
    _require_any(user, "reports")
    outlet_id = _selected_outlet(user)
    with SessionLocal() as session:
        day = business_date or S.get_billing_date(session, outlet_id)
        start = datetime.combine(day, datetime.min.time())
        end = datetime.combine(day, datetime.max.time())
        rows = session.execute(
            select(User.full_name, func.count(OrderCancellation.order_id))
            .join(OrderCancellation, OrderCancellation.cancelled_by == User.id)
            .join(Order, Order.id == OrderCancellation.order_id)
            .where(
                Order.outlet_id == outlet_id,
                OrderCancellation.at.between(start, end),
            )
            .group_by(User.id, User.full_name)
            .order_by(User.full_name)
        ).all()
        return {
            "date": day.isoformat(),
            "cashiers": [{"cashier": name, "cancellations": count} for name, count in rows],
            "total": sum(count for _, count in rows),
        }


@app.post("/api/invoices")
def create_invoice(payload: InvoiceRequest, user: dict = Depends(_current_user)):
    _require_any(user, "pos")
    try:
        with SessionLocal.begin() as session:
            outlet_id = _selected_outlet(user)
            items, _, quote = _calculate_quote(session, payload.lines, payload.order_type, outlet_id)
            cashier = session.get(User, user["id"])
            order, table, _ = _prepare_order(session, payload, user, items)
            amount_received = D(payload.amount_received)
            payments = [(payload.payment_method, amount_received, "")]
            settings = _read_settings(session, outlet_id)
            invoice = S.settle(
                session, order, cashier, payments,
                service_pct=D(settings["global_service_pct"]) if settings["global_service_enabled"] else D(0),
                global_service_enabled=settings["global_service_enabled"],
            )
            change = max(D(0), amount_received - invoice.grand_total)
            details = session.get(OrderDetails, order.id)
            slots = _parse_slot_text(details.source_order_no if details else "") if order.order_type == "dine_in" else []

            return {
                "id": invoice.id,
                "invoice_no": invoice.invoice_no,
                "order_no": order.order_no,
                "order_id": order.id,
                "order_type": order.order_type,
                "table": _table_label(table.name, slots) if table else None,
                "payment_method": payload.payment_method,
                "amount_received": _money(amount_received),
                "change": _money(change),
                "created_at": invoice.created_at.isoformat(),
                "items": [
                    {
                        "name": line.item.name_en,
                        "quantity": line.qty,
                        "unit_price": _money(line.unit_price),
                        "note": line.note,
                    }
                    for line in order.items if line.qty > 0
                ],
                "totals": quote,
                "receipt": {
                    "restaurant_name": settings["restaurant_name"],
                    "footer": settings["bill_footer"],
                    "font_size": settings["bill_font_size"],
                },
            }
    except (ValueError, PermissionError) as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@app.get("/api/invoices/recent")
def get_recent_invoices(user: dict = Depends(_current_user)):
    _require_any(user, "pos", "reports")
    outlet_id = _selected_outlet(user)
    with SessionLocal() as session:
        rows = session.execute(
            select(Invoice, Order)
            .join(Order, Invoice.order_id == Order.id)
            .where(Order.outlet_id == outlet_id)
            .order_by(Invoice.created_at.desc())
            .limit(100)
        )
        invoices = []
        for invoice, order in rows:
            payment = session.scalar(
                select(Payment.method).where(Payment.invoice_id == invoice.id).limit(1)
            )
            refunded = session.scalar(
                select(func.coalesce(func.sum(CreditNote.amount), 0))
                .where(CreditNote.invoice_id == invoice.id)
            )
            table = session.get(DiningTable, order.table_id) if order.table_id else None
            details = session.get(OrderDetails, order.id)
            slots = _parse_slot_text(details.source_order_no if details else "") if order.order_type == "dine_in" else []
            order_type = (
                f"Delivery · {details.channel}" if order.order_type == "delivery" and details
                else f"Dine in · {_table_label(table.name, slots)}" if table
                else order.order_type.replace("_", " ").title()
            )
            invoices.append({
                "id": invoice.invoice_no,
                "invoice_id": invoice.id,
                "customer": customer.name if customer else "Walk-in guest",
                "type": order_type,
                "method": (payment or "").upper(),
                "amount": float(invoice.grand_total),
                "refunded": float(refunded),
                "refundable_amount": float(invoice.grand_total - refunded),
                "status": (
                    "Refunded" if refunded >= invoice.grand_total
                    else "Partially refunded" if refunded > 0 else "Paid"
                ),
                "time": invoice.created_at.strftime("%I:%M %p"),
                "date": invoice.created_at.strftime("%Y-%m-%d"),
            })
        return invoices


@app.post("/api/invoices/{invoice_id}/refunds")
def create_refund(
    invoice_id: int, payload: RefundRequest, user: dict = Depends(_current_user),
):
    _require_any(user, "pos", "reports")
    outlet_id = _selected_outlet(user)
    reason = payload.reason.strip()
    if not reason:
        raise HTTPException(status_code=422, detail="A refund reason is required.")
    try:
        with SessionLocal.begin() as session:
            invoice = session.get(Invoice, invoice_id)
            order = session.get(Order, invoice.order_id) if invoice else None
            if invoice is None or order is None or order.outlet_id != outlet_id:
                raise HTTPException(status_code=404, detail="Invoice not found in the selected outlet.")
            approver = _approval_user(session, payload, "refund")
            cashier = session.get(User, user["id"])
            note = X.refund(
                session, cashier, approver, invoice, payload.amount, reason, payload.method,
            )
            return {
                "id": note.id,
                "note_no": note.note_no,
                "invoice_id": invoice.id,
                "invoice_no": invoice.invoice_no,
                "amount": _money(note.amount),
                "method": note.method,
                "reason": note.reason,
                "created_by": cashier.full_name,
                "approved_by": approver.full_name,
                "at": note.at.isoformat(),
            }
    except PermissionError as error:
        raise HTTPException(status_code=403, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@app.get("/api/refunds")
def get_refunds(user: dict = Depends(_current_user)):
    _require_any(user, "reports")
    outlet_id = _selected_outlet(user)
    cashier = aliased(User)
    approver = aliased(User)
    with SessionLocal() as session:
        rows = session.execute(
            select(CreditNote, Invoice, Order, cashier, approver)
            .join(Invoice, Invoice.id == CreditNote.invoice_id)
            .join(Order, Order.id == Invoice.order_id)
            .join(cashier, cashier.id == CreditNote.created_by)
            .join(approver, approver.id == CreditNote.approved_by)
            .where(Order.outlet_id == outlet_id)
            .order_by(CreditNote.at.desc())
            .limit(500)
        ).all()
        return [
            {
                "note_no": note.note_no,
                "invoice_id": invoice.id,
                "invoice_no": invoice.invoice_no,
                "amount": _money(note.amount),
                "method": note.method,
                "reason": note.reason,
                "cashier": cashier.full_name,
                "approved_by": approver.full_name,
                "at": note.at.isoformat(),
            }
            for note, invoice, order, cashier, approver in rows
        ]


def _day_end_response(session, business_date: date, outlet_id: int) -> dict:
    closing = session.scalar(select(DayClosing).where(
        DayClosing.business_date == business_date, DayClosing.outlet_id == outlet_id,
    ))
    if closing and closing.status == "closed":
        report = loads(closing.report_json)
    else:
        report = X.day_end_summary(session, business_date, outlet_id)
        if closing:
            report.update({
                "opening_cash": closing.opening_cash,
                "actual_cash": closing.actual_cash,
                "expected_cash": closing.expected_cash,
                "variance": closing.variance,
                "variance_reason": closing.variance_reason,
            })
    return {
        "billing_date": S.get_billing_date(session, outlet_id).isoformat(),
        "current_date": date.today().isoformat(),
        "report": loads(dumps(report, default=str)),
        "closing": None if closing is None else {
            "id": closing.id,
            "status": closing.status,
            "prepared_by": closing.prepared_by,
            "approved_by": closing.approved_by,
            "opening_cash": _money(closing.opening_cash),
            "actual_cash": _money(closing.actual_cash),
            "expected_cash": _money(closing.expected_cash),
            "variance": _money(closing.variance),
            "variance_reason": closing.variance_reason,
            "created_at": closing.created_at.isoformat(),
            "closed_at": closing.closed_at.isoformat() if closing.closed_at else None,
        },
    }


@app.get("/api/day-end")
def get_day_end(business_date: date | None = None, user: dict = Depends(_current_user)):
    _require_any(user, "reports", "shift", "day_close_approve")
    outlet_id = _selected_outlet(user)
    with SessionLocal() as session:
        active_billing = S.get_billing_date(session, outlet_id)
        day = business_date or active_billing
        if day > max(date.today(), active_billing):
            raise HTTPException(status_code=422, detail="A future business date cannot be reviewed.")
        return _day_end_response(session, day, outlet_id)


@app.post("/api/day-end/prepare")
def prepare_day_end(payload: DayClosePrepareRequest, user: dict = Depends(_current_user)):
    _require_any(user, "shift")
    outlet_id = _selected_outlet(user)
    try:
        with SessionLocal.begin() as session:
            active_billing = S.get_billing_date(session, outlet_id)
            if payload.business_date > max(date.today(), active_billing):
                raise HTTPException(status_code=422, detail="A future business date cannot be closed.")
            cashier = session.get(User, user["id"])
            X.prepare_day_close(
                session, cashier, payload.business_date, payload.opening_cash,
                payload.actual_cash, payload.variance_reason, outlet_id,
            )
            return _day_end_response(session, payload.business_date, outlet_id)
    except (ValueError, PermissionError) as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except IntegrityError as error:
        raise HTTPException(status_code=409, detail="Day close has already been started for this date.") from error


@app.post("/api/day-end/close")
def close_day_end(payload: DayCloseQuickRequest | None = None, user: dict = Depends(_current_user)):
    _require_any(user, "shift", "day_close_approve")
    outlet_id = _selected_outlet(user)
    try:
        with SessionLocal.begin() as session:
            active_billing = S.get_billing_date(session, outlet_id)
            day = payload.business_date if payload and payload.business_date else active_billing
            if day > max(date.today(), active_billing):
                raise HTTPException(status_code=422, detail="A future business date cannot be closed.")
            account = session.get(User, user["id"])
            X.quick_day_close(session, account, day, outlet_id)
            if day >= active_billing:
                S.set_billing_date(session, outlet_id, day + timedelta(days=1))
            return _day_end_response(session, day, outlet_id)
    except (ValueError, PermissionError) as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except IntegrityError as error:
        raise HTTPException(status_code=409, detail="Day close has already been started for this date.") from error


@app.post("/api/day-end/{business_date}/approve")
def approve_day_end(business_date: date, user: dict = Depends(_current_user)):
    _require_any(user, "day_close_approve")
    outlet_id = _selected_outlet(user)
    try:
        with SessionLocal.begin() as session:
            manager = session.get(User, user["id"])
            X.approve_day_close(session, manager, business_date, outlet_id)
            active_billing = S.get_billing_date(session, outlet_id)
            if business_date >= active_billing:
                S.set_billing_date(session, outlet_id, business_date + timedelta(days=1))
            return _day_end_response(session, business_date, outlet_id)
    except (ValueError, PermissionError) as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@app.get("/api/kots")
def get_kots(user: dict = Depends(_current_user)):
    _require_any(user, "kds")
    outlet_id = _selected_outlet(user)
    with SessionLocal() as session:
        tickets = session.scalars(
            select(Kot).join(Order, Order.id == Kot.order_id).where(
                Kot.status != "served", Order.outlet_id == outlet_id,
            ).order_by(Kot.created_at, Kot.id)
        )
        result = []
        for ticket in tickets:
            order = session.get(Order, ticket.order_id)
            table = session.get(DiningTable, order.table_id) if order and order.table_id else None
            details = session.get(OrderDetails, order.id) if order else None
            slots = _parse_slot_text(details.source_order_no if details else "") if order and order.order_type == "dine_in" else []
            result.append({
                "id": ticket.id,
                "kot_no": ticket.kot_no,
                "order_no": order.order_no,
                "order_type": order.order_type,
                "table": f"{table.hall.name} · {_table_label(table.name, slots)}" if table else order.order_type.title(),
                "status": ticket.status,
                "kind": ticket.kind,
                "created_at": ticket.created_at.isoformat(),
                "items": [{"name": line.name, "quantity": line.qty, "note": line.note} for line in ticket.lines],
            })
        return result


@app.patch("/api/kots/{kot_id}")
def advance_kot(kot_id: int, user: dict = Depends(_current_user)):
    _require_any(user, "kds")
    outlet_id = _selected_outlet(user)
    with SessionLocal.begin() as session:
        ticket = session.get(Kot, kot_id)
        if ticket is None or session.get(Order, ticket.order_id).outlet_id != outlet_id:
            raise HTTPException(status_code=404, detail="Kitchen ticket not found.")
        S.advance_kot(session, ticket)
        return {"id": ticket.id, "status": ticket.status}


@app.get("/api/admin/setup")
def get_setup(user: dict = Depends(_current_user)):
    _require_any(user, "menu", "settings", "staff")
    outlet_id = _selected_outlet(user)
    with SessionLocal() as session:
        settings = _read_settings(session, outlet_id)
        slots_map = _read_table_slots_map(session, outlet_id)
        return {
            "settings": settings,
            "outlet_id": outlet_id,
            "outlets": _outlets(session),
            "halls": [{
                "id": hall.id, "name": hall.name, "description": hall.description,
                "tables": [{
                    "id": table.id, "name": table.name, "capacity": table.capacity,
                    "status": table.status, "active": table.active,
                    "slots": slots_map.get(str(table.id), ["A", "B", "C", "D"]),
                } for table in sorted(hall.tables, key=lambda row: _table_sort_key(row.name))],
            } for hall in session.scalars(
                select(Hall).where(Hall.outlet_id == outlet_id).order_by(Hall.name)
            )],
            "categories": [{
                "id": category.id, "name": category.name_en, "kitchen_id": category.kitchen_id,
                "parent_id": category.parent_id,
            } for category in session.scalars(
                select(Category).where(Category.outlet_id == outlet_id).order_by(Category.name_en)
            )],
            "menu_items": [{
                "id": item.id, "sku": item.sku, "name": item.name_en,
                "category_id": item.category_id, "category": item.category.name_en,
                "price": str(item.price), "veg": item.veg, "available": item.available,
                "gst_applicable": item.gst_applicable, "gst_rate": str(item.gst_rate),
                "dine_price": str(item.dine_price), "parcel_price": str(item.parcel_price),
                "cgst_rate": str(item.cgst_rate), "sgst_rate": str(item.sgst_rate),
                "container_charge": str(item.container_charge), "service_charge": str(item.service_charge),
                "tax_inclusive": item.tax_inclusive, "kitchen_id": item.kitchen_id,
            } for item in session.scalars(
                select(MenuItem).where(MenuItem.outlet_id == outlet_id).order_by(MenuItem.name_en)
            )],
            "kitchens": [{
                "id": kitchen.id, "name": kitchen.name, "printer_id": kitchen.printer_id,
            } for kitchen in session.scalars(
                select(Kitchen).where(Kitchen.outlet_id == outlet_id).order_by(Kitchen.name)
            )],
            "printers": [{
                "id": printer.id, "name": printer.name, "address": printer.address,
                "kind": printer.kind, "paper_mm": printer.paper_mm, "copies": printer.copies,
                "auto_print": printer.auto_print,
            } for printer in session.scalars(
                select(Printer).where(Printer.outlet_id == outlet_id).order_by(Printer.name)
            )],
            "users": [{
                "id": account.id, "username": account.username, "full_name": account.full_name,
                "role": account.role, "active": account.active,
                "permissions": _permissions_for(account),
            } for account in session.scalars(select(User).order_by(User.username))] if _user_can(user, "staff") else [],
        }


@app.post("/api/admin/halls")
def create_hall(payload: HallRequest, user: dict = Depends(_current_user)):
    _require_any(user, "settings")
    outlet_id = _selected_outlet(user)
    try:
        with SessionLocal.begin() as session:
            if session.scalar(select(Hall.id).where(
                Hall.name == payload.name.strip(), Hall.outlet_id == outlet_id,
            )):
                raise HTTPException(status_code=409, detail="A hall with that name already exists.")
            hall = Hall(
                outlet_id=outlet_id, name=payload.name.strip(), description=payload.description.strip(),
            )
            session.add(hall)
            session.flush()
            return {"id": hall.id, "name": hall.name}
    except IntegrityError as error:
        raise HTTPException(status_code=409, detail="A hall with that name already exists.") from error


@app.post("/api/admin/halls/{hall_id}/tables")
def create_table(hall_id: int, payload: TableRequest, user: dict = Depends(_current_user)):
    _require_any(user, "settings")
    outlet_id = _selected_outlet(user)
    try:
        with SessionLocal.begin() as session:
            hall = session.get(Hall, hall_id)
            if hall is None or hall.outlet_id != outlet_id:
                raise HTTPException(status_code=404, detail="Hall not found.")
            normalized_slots = _normalize_slots(payload.slots) if payload.slots is not None else None
            capacity = max(1, len(normalized_slots)) if normalized_slots is not None else payload.capacity
            table = DiningTable(hall_id=hall.id, name=payload.name.strip(), capacity=capacity)
            session.add(table)
            session.flush()
            if normalized_slots is not None:
                slots_map = _read_table_slots_map(session, outlet_id)
                slots_map[str(table.id)] = normalized_slots
                _write_table_slots_map(session, outlet_id, slots_map)
            return {
                "id": table.id, "name": table.name, "hall": hall.name,
                "slots": normalized_slots if normalized_slots is not None else ["A", "B", "C", "D"],
            }
    except IntegrityError as error:
        raise HTTPException(status_code=409, detail="That table name already exists in this hall.") from error


@app.post("/api/admin/halls/{hall_id}/tables/bulk")
def create_tables_bulk(hall_id: int, payload: BulkTableRequest, user: dict = Depends(_current_user)):
    _require_any(user, "settings")
    outlet_id = _selected_outlet(user)
    if payload.from_no > payload.to_no:
        raise HTTPException(
            status_code=422,
            detail="Descending table order is not allowed. 'From' must be less than or equal to 'To'.",
        )
    if payload.to_no - payload.from_no + 1 > 200:
        raise HTTPException(status_code=422, detail="Create at most 200 tables at a time.")
    normalized_slots = _normalize_slots(payload.slots)
    capacity = max(1, len(normalized_slots))
    with SessionLocal.begin() as session:
        hall = session.get(Hall, hall_id)
        if hall is None or hall.outlet_id != outlet_id:
            raise HTTPException(status_code=404, detail="Hall not found.")
        existing_names = {
            table.name.strip()
            for table in session.scalars(select(DiningTable).where(DiningTable.hall_id == hall.id))
        }
        slots_map = _read_table_slots_map(session, outlet_id)
        created = []
        skipped = []
        for number in range(payload.from_no, payload.to_no + 1):
            name = str(number)
            if name in existing_names:
                skipped.append(name)
                continue
            table = DiningTable(hall_id=hall.id, name=name, capacity=capacity, status="available", active=True)
            session.add(table)
            session.flush()
            slots_map[str(table.id)] = normalized_slots
            existing_names.add(name)
            created.append({"id": table.id, "name": table.name, "hall": hall.name, "slots": normalized_slots})
        if created:
            _write_table_slots_map(session, outlet_id, slots_map)
        return {"created": created, "skipped": skipped, "slots": normalized_slots}


@app.post("/api/admin/categories")
def create_category(payload: CategoryRequest, user: dict = Depends(_current_user)):
    _require_any(user, "menu")
    outlet_id = _selected_outlet(user)
    with SessionLocal.begin() as session:
        kitchen = session.get(Kitchen, payload.kitchen_id) if payload.kitchen_id else None
        if payload.kitchen_id and (not kitchen or kitchen.outlet_id != outlet_id):
            raise HTTPException(status_code=404, detail="Kitchen not found.")
        parent = session.get(Category, payload.parent_id) if payload.parent_id else None
        if payload.parent_id and (not parent or parent.outlet_id != outlet_id or parent.parent_id is not None):
            raise HTTPException(status_code=404, detail="Main category not found in this outlet.")
        category = Category(
            outlet_id=outlet_id, name_en=payload.name.strip(),
            kitchen_id=payload.kitchen_id, parent_id=payload.parent_id,
        )
        session.add(category)
        session.flush()
        return {"id": category.id, "name": category.name_en}


@app.post("/api/admin/menu-items")
def create_menu_item(payload: MenuItemRequest, user: dict = Depends(_current_user)):
    _require_any(user, "menu")
    outlet_id = _selected_outlet(user)
    try:
        with SessionLocal.begin() as session:
            if session.scalar(select(MenuItem.id).where(
                MenuItem.sku == payload.sku.strip(), MenuItem.outlet_id == outlet_id,
            )):
                raise HTTPException(status_code=409, detail="That SKU is already in use.")
            category = session.get(Category, payload.category_id)
            if not category or category.outlet_id != outlet_id:
                raise HTTPException(status_code=404, detail="Category not found.")
            kitchen = session.get(Kitchen, payload.kitchen_id) if payload.kitchen_id else None
            if payload.kitchen_id and (not kitchen or kitchen.outlet_id != outlet_id):
                raise HTTPException(status_code=404, detail="Kitchen not found.")
            item = _save_menu_item(session, payload, outlet_id)
            return {"id": item.id, "name": item.name_en}
    except IntegrityError as error:
        raise HTTPException(status_code=409, detail="That SKU is already in use.") from error


@app.put("/api/admin/menu-items/{item_id}")
def update_menu_item(item_id: int, payload: MenuItemRequest, user: dict = Depends(_current_user)):
    _require_any(user, "menu")
    outlet_id = _selected_outlet(user)
    with SessionLocal.begin() as session:
        item = session.get(MenuItem, item_id)
        if item is None or item.outlet_id != outlet_id:
            raise HTTPException(status_code=404, detail="Menu item not found.")
        if session.scalar(select(MenuItem.id).where(
            MenuItem.sku == payload.sku.strip(), MenuItem.outlet_id == outlet_id,
            MenuItem.id != item_id,
        )):
            raise HTTPException(status_code=409, detail="That SKU is already in use.")
        category = session.get(Category, payload.category_id)
        if not category or category.outlet_id != outlet_id:
            raise HTTPException(status_code=404, detail="Category not found.")
        kitchen = session.get(Kitchen, payload.kitchen_id) if payload.kitchen_id else None
        if payload.kitchen_id and (not kitchen or kitchen.outlet_id != outlet_id):
            raise HTTPException(status_code=404, detail="Kitchen not found.")
        item = _save_menu_item(session, payload, outlet_id, item_id)
        return {"id": item.id, "name": item.name_en}


@app.post("/api/admin/printers")
def create_printer(payload: PrinterRequest, user: dict = Depends(_current_user)):
    _require_any(user, "settings")
    outlet_id = _selected_outlet(user)
    with SessionLocal.begin() as session:
        printer = Printer(
            outlet_id=outlet_id, name=payload.name.strip(), address=payload.address.strip(), kind=payload.kind,
            paper_mm=payload.paper_mm, copies=payload.copies, auto_print=payload.auto_print,
        )
        session.add(printer)
        session.flush()
        return {"id": printer.id, "name": printer.name}


@app.post("/api/admin/kitchens")
def create_kitchen(payload: KitchenRequest, user: dict = Depends(_current_user)):
    _require_any(user, "settings")
    outlet_id = _selected_outlet(user)
    with SessionLocal.begin() as session:
        printer = session.get(Printer, payload.printer_id) if payload.printer_id else None
        if payload.printer_id and (not printer or printer.outlet_id != outlet_id):
            raise HTTPException(status_code=404, detail="Printer not found.")
        if session.scalar(select(Kitchen.id).where(
            Kitchen.name == payload.name.strip(), Kitchen.outlet_id == outlet_id,
        )):
            raise HTTPException(status_code=409, detail="A kitchen with that name already exists.")
        kitchen = Kitchen(outlet_id=outlet_id, name=payload.name.strip(), printer_id=payload.printer_id)
        session.add(kitchen)
        session.flush()
        return {"id": kitchen.id, "name": kitchen.name}


@app.put("/api/admin/kitchens/{kitchen_id}")
def update_kitchen(kitchen_id: int, payload: KitchenRequest, user: dict = Depends(_current_user)):
    _require_any(user, "settings")
    outlet_id = _selected_outlet(user)
    with SessionLocal.begin() as session:
        kitchen = session.get(Kitchen, kitchen_id)
        if kitchen is None or kitchen.outlet_id != outlet_id:
            raise HTTPException(status_code=404, detail="Kitchen station not found.")
        printer = session.get(Printer, payload.printer_id) if payload.printer_id else None
        if payload.printer_id and (not printer or printer.outlet_id != outlet_id):
            raise HTTPException(status_code=404, detail="Printer not found.")
        duplicate = session.scalar(select(Kitchen.id).where(
            Kitchen.name == payload.name.strip(), Kitchen.outlet_id == outlet_id,
            Kitchen.id != kitchen_id,
        ))
        if duplicate:
            raise HTTPException(status_code=409, detail="A kitchen with that name already exists.")
        kitchen.name = payload.name.strip()
        kitchen.printer_id = payload.printer_id
        return {"id": kitchen.id, "name": kitchen.name}


@app.post("/api/admin/outlets")
def create_outlet(payload: OutletRequest, user: dict = Depends(_current_user)):
    _require_any(user, "settings")
    source_id = _selected_outlet(user)
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="Outlet name is required.")
    with SessionLocal.begin() as session:
        if session.scalar(select(Outlet.id).where(Outlet.name == name)):
            raise HTTPException(status_code=409, detail="An outlet with that name already exists.")
        source = session.get(Outlet, source_id)
        if source is None or not source.active:
            raise HTTPException(status_code=404, detail="Source outlet not found.")
        outlet = Outlet(name=name, active=True)
        session.add(outlet)
        session.flush()

        source_settings = list(session.scalars(
            select(OutletSetting).where(OutletSetting.outlet_id == source_id)
        ))
        printer_ids = {}
        for printer in session.scalars(select(Printer).where(Printer.outlet_id == source_id)).all():
            copy = Printer(
                outlet_id=outlet.id, name=printer.name, address=printer.address, kind=printer.kind,
                paper_mm=printer.paper_mm, copies=printer.copies, auto_print=printer.auto_print,
            )
            session.add(copy)
            session.flush()
            printer_ids[printer.id] = copy.id
        for setting in source_settings:
            if setting.key in ("billing_date", "table_slots"):
                continue
            value = setting.value
            if setting.key == "billing_printer_id" and value:
                try:
                    source_printer_id = int(value)
                except ValueError as error:
                    raise ValueError("The source outlet has an invalid billing printer setting.") from error
                if source_printer_id not in printer_ids:
                    raise ValueError("The source outlet billing printer is not configured in that outlet.")
                value = str(printer_ids[source_printer_id])
            session.add(OutletSetting(outlet_id=outlet.id, key=setting.key, value=value))

        kitchen_ids = {}
        for kitchen in session.scalars(select(Kitchen).where(Kitchen.outlet_id == source_id)).all():
            copy = Kitchen(
                outlet_id=outlet.id, name=kitchen.name,
                printer_id=printer_ids.get(kitchen.printer_id),
            )
            session.add(copy)
            session.flush()
            kitchen_ids[kitchen.id] = copy.id

        categories = list(session.scalars(select(Category).where(Category.outlet_id == source_id)))
        category_ids = {}
        for category in categories:
            if category.parent_id is None:
                copy = Category(
                    outlet_id=outlet.id, name_en=category.name_en, name_ta=category.name_ta,
                    kitchen_id=kitchen_ids.get(category.kitchen_id),
                )
                session.add(copy)
                session.flush()
                category_ids[category.id] = copy.id
        for category in categories:
            if category.parent_id is not None:
                parent_id = category_ids.get(category.parent_id)
                if parent_id is None:
                    raise ValueError(f"Category {category.id} has an invalid parent.")
                copy = Category(
                    outlet_id=outlet.id, name_en=category.name_en, name_ta=category.name_ta,
                    parent_id=parent_id, kitchen_id=kitchen_ids.get(category.kitchen_id),
                )
                session.add(copy)
                session.flush()
                category_ids[category.id] = copy.id

        source_slots_map = _read_table_slots_map(session, source_id)
        copied_slots_map: dict[str, list[str]] = {}
        for hall in session.scalars(select(Hall).where(Hall.outlet_id == source_id)).all():
            copy_hall = Hall(
                outlet_id=outlet.id, name=hall.name, description=hall.description,
                service_charge_pct=hall.service_charge_pct, active=hall.active,
            )
            session.add(copy_hall)
            session.flush()
            for table in hall.tables:
                copy_table = DiningTable(
                    hall_id=copy_hall.id, name=table.name, capacity=table.capacity,
                    status="available", active=table.active,
                )
                session.add(copy_table)
                session.flush()
                if str(table.id) in source_slots_map:
                    copied_slots_map[str(copy_table.id)] = source_slots_map[str(table.id)]
        if copied_slots_map:
            _write_table_slots_map(session, outlet.id, copied_slots_map)

        for item in session.scalars(select(MenuItem).where(MenuItem.outlet_id == source_id)).all():
            session.add(MenuItem(
                outlet_id=outlet.id, sku=item.sku, name_en=item.name_en, name_ta=item.name_ta,
                category_id=category_ids[item.category_id], kitchen_id=kitchen_ids.get(item.kitchen_id),
                price=item.price, dine_price=item.dine_price, parcel_price=item.parcel_price,
                gst_applicable=item.gst_applicable, gst_rate=item.gst_rate,
                cgst_rate=item.cgst_rate, sgst_rate=item.sgst_rate,
                container_charge=item.container_charge, service_charge=item.service_charge,
                tax_inclusive=item.tax_inclusive, hsn_sac=item.hsn_sac, veg=item.veg,
                available=item.available, uom=item.uom, image_path=item.image_path,
            ))
        return {"id": outlet.id, "name": outlet.name}


@app.put("/api/admin/settings")
def update_settings(payload: SettingsRequest, user: dict = Depends(_current_user)):
    _require_any(user, "settings")
    outlet_id = _selected_outlet(user)
    platforms = [platform.strip() for platform in payload.delivery_platforms if platform.strip()]
    if len(platforms) != len(payload.delivery_platforms) or len({name.casefold() for name in platforms}) != len(platforms):
        raise HTTPException(status_code=422, detail="Delivery platform names must be non-empty and unique.")
    if any(len(platform) > 20 for platform in platforms):
        raise HTTPException(status_code=422, detail="Delivery platform names must be 20 characters or fewer.")
    if payload.global_cgst_rate + payload.global_sgst_rate > 100:
        raise HTTPException(status_code=422, detail="Combined CGST and SGST cannot exceed 100%.")
    if not payload.restaurant_name.strip():
        raise HTTPException(status_code=422, detail="Restaurant name is required.")
    with SessionLocal.begin() as session:
        printer = session.get(Printer, payload.billing_printer_id) if payload.billing_printer_id else None
        if payload.billing_printer_id and (not printer or printer.outlet_id != outlet_id):
            raise HTTPException(status_code=404, detail="Billing printer not found.")
        values = {
            "restaurant_name": payload.restaurant_name.strip(),
            "bill_footer": payload.bill_footer,
            "tax_enabled": str(payload.tax_enabled).lower(),
            "tax_label": payload.tax_label.strip(),
            "tax_rate": "" if payload.tax_rate is None else str(payload.tax_rate),
            "global_gst_enabled": str(payload.global_gst_enabled).lower(),
            "global_cgst_rate": str(payload.global_cgst_rate),
            "global_sgst_rate": str(payload.global_sgst_rate),
            "global_service_enabled": str(payload.global_service_enabled).lower(),
            "global_service_pct": str(payload.global_service_pct),
            "bill_font_size": str(payload.bill_font_size),
            "billing_printer_id": "" if payload.billing_printer_id is None else str(payload.billing_printer_id),
            "delivery_platforms": dumps(platforms),
        }
        for key, value in values.items():
            _write_outlet_setting(session, outlet_id, key, value)
        saved = _read_settings(session, outlet_id)
        saved.pop("_legacy_database", None)
        return saved


@app.post("/api/admin/users")
def create_user(payload: UserRequest, user: dict = Depends(_current_user)):
    _require_any(user, "staff")
    _validate_user_permissions(payload.permissions)
    with SessionLocal.begin() as session:
        if session.scalar(select(User.id).where(User.username == payload.username.strip())):
            raise HTTPException(status_code=409, detail="That username is already in use.")
        role = (
            "restaurant_admin" if "*" in payload.permissions
            else "auditor" if payload.permissions == ["reports"]
            else "kitchen" if payload.permissions == ["kds"]
            else "cashier"
        )
        account = User(
            username=payload.username.strip(), full_name=payload.full_name.strip(),
            role=role, password_hash=S.hash_password(payload.password), active=True,
        )
        session.add(account)
        session.flush()
        session.add(UserAccessProfile(user_id=account.id, permissions_json=dumps(payload.permissions)))
        return {"id": account.id, "username": account.username}


@app.put("/api/admin/users/{user_id}")
def update_user(user_id: int, payload: UserUpdateRequest, user: dict = Depends(_current_user)):
    _require_any(user, "staff")
    _validate_user_permissions(payload.permissions)
    if user_id == user["id"] and not payload.active:
        raise HTTPException(status_code=422, detail="You cannot deactivate your own account.")
    with SessionLocal.begin() as session:
        account = session.get(User, user_id)
        if account is None:
            raise HTTPException(status_code=404, detail="User not found.")
        account.full_name = payload.full_name.strip()
        account.active = payload.active
        if payload.password:
            account.password_hash = S.hash_password(payload.password)
        profile = session.get(UserAccessProfile, user_id)
        if profile is None:
            profile = UserAccessProfile(user_id=user_id)
            session.add(profile)
        profile.permissions_json = dumps(payload.permissions)
        return {"id": account.id, "username": account.username}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.api:app", host="127.0.0.1", port=8000)
