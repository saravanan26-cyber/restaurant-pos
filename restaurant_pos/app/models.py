"""Database schema (SQLAlchemy 2.x). Money = Numeric(12,2); never float."""
from datetime import date, datetime
from decimal import Decimal
from sqlalchemy import (String, Integer, Numeric, Boolean, Date, DateTime, ForeignKey,
                        Text, UniqueConstraint, create_engine)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

MONEY = Numeric(12, 2)
ROLES = ("super_admin", "restaurant_admin", "manager", "cashier", "captain", "kitchen", "auditor")
TABLE_STATUS = ("available", "occupied", "running", "bill_requested", "reserved", "cleaning")
ACTIVE_ORDER = ("open", "held", "bill_requested")


class Base(DeclarativeBase):
    pass


class Outlet(Base):
    __tablename__ = "outlets"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class OutletSetting(Base):
    __tablename__ = "outlet_settings"
    __table_args__ = (UniqueConstraint("outlet_id", "key"),)
    outlet_id: Mapped[int] = mapped_column(ForeignKey("outlets.id"), primary_key=True, default=1)
    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="")


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(50), unique=True)
    full_name: Mapped[str] = mapped_column(String(100))
    role: Mapped[str] = mapped_column(String(20))
    password_hash: Mapped[str] = mapped_column(String(255))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    access_profile: Mapped["UserAccessProfile | None"] = relationship(back_populates="user", uselist=False)


class UserAccessProfile(Base):
    __tablename__ = "user_access_profiles"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    permissions_json: Mapped[str] = mapped_column(Text, default="[]")
    user: Mapped[User] = relationship(back_populates="access_profile")


class Hall(Base):
    __tablename__ = "halls"
    __table_args__ = (UniqueConstraint("outlet_id", "name"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    outlet_id: Mapped[int] = mapped_column(ForeignKey("outlets.id"), default=1)
    name: Mapped[str] = mapped_column(String(80))
    description: Mapped[str] = mapped_column(String(255), default="")
    service_charge_pct: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=0)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    tables: Mapped[list["DiningTable"]] = relationship(back_populates="hall")


class DiningTable(Base):
    __tablename__ = "dining_tables"
    __table_args__ = (UniqueConstraint("hall_id", "name"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    hall_id: Mapped[int] = mapped_column(ForeignKey("halls.id"))
    name: Mapped[str] = mapped_column(String(30))
    capacity: Mapped[int] = mapped_column(Integer, default=4)
    status: Mapped[str] = mapped_column(String(20), default="available")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    hall: Mapped[Hall] = relationship(back_populates="tables")


class Kitchen(Base):
    __tablename__ = "kitchens"
    __table_args__ = (UniqueConstraint("outlet_id", "name"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    outlet_id: Mapped[int] = mapped_column(ForeignKey("outlets.id"), default=1)
    name: Mapped[str] = mapped_column(String(80))
    printer_id: Mapped[int | None] = mapped_column(ForeignKey("printers.id"))


class Printer(Base):
    __tablename__ = "printers"
    id: Mapped[int] = mapped_column(primary_key=True)
    outlet_id: Mapped[int] = mapped_column(ForeignKey("outlets.id"), default=1)
    name: Mapped[str] = mapped_column(String(80))
    kind: Mapped[str] = mapped_column(String(20), default="windows")  # windows|network|usb
    address: Mapped[str] = mapped_column(String(200), default="")
    paper_mm: Mapped[int] = mapped_column(Integer, default=80)
    copies: Mapped[int] = mapped_column(Integer, default=1)
    auto_print: Mapped[bool] = mapped_column(Boolean, default=True)


class Category(Base):
    __tablename__ = "categories"
    id: Mapped[int] = mapped_column(primary_key=True)
    outlet_id: Mapped[int] = mapped_column(ForeignKey("outlets.id"), default=1)
    name_en: Mapped[str] = mapped_column(String(80))
    name_ta: Mapped[str] = mapped_column(String(120), default="")
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("categories.id"))
    kitchen_id: Mapped[int | None] = mapped_column(ForeignKey("kitchens.id"))


class MenuItem(Base):
    __tablename__ = "menu_items"
    __table_args__ = (UniqueConstraint("outlet_id", "sku"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    outlet_id: Mapped[int] = mapped_column(ForeignKey("outlets.id"), default=1)
    sku: Mapped[str] = mapped_column(String(40))
    name_en: Mapped[str] = mapped_column(String(120))
    name_ta: Mapped[str] = mapped_column(String(160), default="")
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id"))
    kitchen_id: Mapped[int | None] = mapped_column(ForeignKey("kitchens.id"))  # overrides category
    price: Mapped[Decimal] = mapped_column(MONEY)
    dine_price: Mapped[Decimal] = mapped_column(MONEY, default=0)
    parcel_price: Mapped[Decimal] = mapped_column(MONEY, default=0)
    gst_applicable: Mapped[bool] = mapped_column(Boolean, default=True)
    gst_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=5)
    cgst_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=0)
    sgst_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=0)
    container_charge: Mapped[Decimal] = mapped_column(MONEY, default=0)
    service_charge: Mapped[Decimal] = mapped_column(MONEY, default=0)
    tax_inclusive: Mapped[bool] = mapped_column(Boolean, default=False)
    hsn_sac: Mapped[str] = mapped_column(String(10), default="9963")
    veg: Mapped[bool] = mapped_column(Boolean, default=True)
    available: Mapped[bool] = mapped_column(Boolean, default=True)
    uom: Mapped[str] = mapped_column(String(10), default="plate")
    image_path: Mapped[str] = mapped_column(String(255), default="")
    category: Mapped[Category] = relationship()
    kitchen: Mapped["Kitchen | None"] = relationship()


class Variant(Base):  # Small / Medium / Large / Half / Full
    __tablename__ = "variants"
    id: Mapped[int] = mapped_column(primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("menu_items.id"))
    name: Mapped[str] = mapped_column(String(40))
    price: Mapped[Decimal] = mapped_column(MONEY)


class Customer(Base):
    __tablename__ = "customers"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    phone: Mapped[str] = mapped_column(String(20), unique=True)
    email: Mapped[str] = mapped_column(String(120), default="")
    address: Mapped[str] = mapped_column(String(255), default="")
    gstin: Mapped[str] = mapped_column(String(15), default="")


class Order(Base):
    __tablename__ = "orders"
    id: Mapped[int] = mapped_column(primary_key=True)
    outlet_id: Mapped[int] = mapped_column(ForeignKey("outlets.id"), default=1)
    order_no: Mapped[str] = mapped_column(String(30), unique=True, default="")
    order_type: Mapped[str] = mapped_column(String(15))  # dine_in|counter|takeaway|parcel
    table_id: Mapped[int | None] = mapped_column(ForeignKey("dining_tables.id"))
    customer_id: Mapped[int | None] = mapped_column(ForeignKey("customers.id"))
    cashier_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    status: Mapped[str] = mapped_column(String(20), default="open")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    items: Mapped[list["OrderItem"]] = relationship(back_populates="order")
    table: Mapped["DiningTable | None"] = relationship()


class OrderDetails(Base):
    __tablename__ = "order_details"
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), primary_key=True)
    channel: Mapped[str] = mapped_column(String(20), default="direct")  # direct|swiggy|zomato|other
    source_order_no: Mapped[str] = mapped_column(String(80), default="")
    pax: Mapped[int] = mapped_column(Integer, default=1)
    captain: Mapped[str] = mapped_column(String(80), default="")
    order_note: Mapped[str] = mapped_column(String(255), default="")


class OrderItem(Base):
    __tablename__ = "order_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"))
    item_id: Mapped[int] = mapped_column(ForeignKey("menu_items.id"))
    qty: Mapped[int] = mapped_column(Integer)
    unit_price: Mapped[Decimal] = mapped_column(MONEY)   # snapshot at order time
    gst_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    tax_inclusive: Mapped[bool] = mapped_column(Boolean)
    cgst_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=0)
    sgst_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=0)
    container_charge: Mapped[Decimal] = mapped_column(MONEY, default=0)
    service_charge: Mapped[Decimal] = mapped_column(MONEY, default=0)
    note: Mapped[str] = mapped_column(String(200), default="")
    kot_sent_qty: Mapped[int] = mapped_column(Integer, default=0)
    order: Mapped[Order] = relationship(back_populates="items")
    item: Mapped[MenuItem] = relationship()


class Kot(Base):
    __tablename__ = "kots"
    id: Mapped[int] = mapped_column(primary_key=True)
    kot_no: Mapped[str] = mapped_column(String(30), unique=True, default="")
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"))
    kitchen_id: Mapped[int | None] = mapped_column(ForeignKey("kitchens.id"))
    kind: Mapped[str] = mapped_column(String(10), default="new")  # new|additional|cancel
    status: Mapped[str] = mapped_column(String(12), default="pending")  # pending|preparing|ready|served
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    assigned_to: Mapped[int | None] = mapped_column(ForeignKey("users.id"))  # chef assignment
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    lines: Mapped[list["KotLine"]] = relationship()


class KotLine(Base):
    __tablename__ = "kot_lines"
    id: Mapped[int] = mapped_column(primary_key=True)
    kot_id: Mapped[int] = mapped_column(ForeignKey("kots.id"))
    name: Mapped[str] = mapped_column(String(160))
    qty: Mapped[int] = mapped_column(Integer)
    note: Mapped[str] = mapped_column(String(200), default="")


class Invoice(Base):
    __tablename__ = "invoices"
    id: Mapped[int] = mapped_column(primary_key=True)
    invoice_no: Mapped[str] = mapped_column(String(30), unique=True, default="")
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), unique=True)
    taxable: Mapped[Decimal] = mapped_column(MONEY)
    cgst: Mapped[Decimal] = mapped_column(MONEY)
    sgst: Mapped[Decimal] = mapped_column(MONEY)
    igst: Mapped[Decimal] = mapped_column(MONEY)
    discount: Mapped[Decimal] = mapped_column(MONEY)
    service_charge: Mapped[Decimal] = mapped_column(MONEY)
    container_charge: Mapped[Decimal] = mapped_column(MONEY, default=0)
    round_off: Mapped[Decimal] = mapped_column(MONEY)
    grand_total: Mapped[Decimal] = mapped_column(MONEY)
    tip: Mapped[Decimal] = mapped_column(MONEY, default=0)
    delivery_charge: Mapped[Decimal] = mapped_column(MONEY, default=0)
    customer_gstin: Mapped[str] = mapped_column(String(15), default="")
    discount_approved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class Payment(Base):
    __tablename__ = "payments"
    id: Mapped[int] = mapped_column(primary_key=True)
    invoice_id: Mapped[int] = mapped_column(ForeignKey("invoices.id"))
    method: Mapped[str] = mapped_column(String(15))  # cash|upi|card|bank
    amount: Mapped[Decimal] = mapped_column(MONEY)
    reference: Mapped[str] = mapped_column(String(80), default="")  # never card numbers
    received_by: Mapped[int] = mapped_column(ForeignKey("users.id"))


class PrintJob(Base):
    __tablename__ = "print_jobs"
    id: Mapped[int] = mapped_column(primary_key=True)
    job_key: Mapped[str] = mapped_column(String(60), unique=True)  # prevents re-print after restart
    printer_id: Mapped[int | None] = mapped_column(ForeignKey("printers.id"))
    kind: Mapped[str] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(10), default="queued")  # queued|printed|failed
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    payload: Mapped[str] = mapped_column(Text, default="")


class Ingredient(Base):
    __tablename__ = "ingredients"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    unit: Mapped[str] = mapped_column(String(10), default="g")
    stock: Mapped[Decimal] = mapped_column(Numeric(14, 3), default=0)
    low_stock_at: Mapped[Decimal] = mapped_column(Numeric(14, 3), default=0)


class RecipeLine(Base):
    __tablename__ = "recipe_lines"
    id: Mapped[int] = mapped_column(primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("menu_items.id"))
    ingredient_id: Mapped[int] = mapped_column(ForeignKey("ingredients.id"))
    qty: Mapped[Decimal] = mapped_column(Numeric(14, 3))


class StockMovement(Base):
    __tablename__ = "stock_movements"
    # unique key => a sale can never deduct the same ingredient twice
    __table_args__ = (UniqueConstraint("order_id", "ingredient_id", "reason"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    ingredient_id: Mapped[int] = mapped_column(ForeignKey("ingredients.id"))
    order_id: Mapped[int | None] = mapped_column(ForeignKey("orders.id"))
    reason: Mapped[str] = mapped_column(String(20))  # sale|purchase|wastage|adjust
    qty: Mapped[Decimal] = mapped_column(Numeric(14, 3))


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(60))  # cancel_item, discount, reprint_kot...
    detail: Mapped[str] = mapped_column(String(255), default="")
    approved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class Supplier(Base):
    __tablename__ = "suppliers"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    phone: Mapped[str] = mapped_column(String(20), default="")


class PurchaseOrder(Base):
    __tablename__ = "purchase_orders"
    id: Mapped[int] = mapped_column(primary_key=True)
    supplier_id: Mapped[int] = mapped_column(ForeignKey("suppliers.id"))
    ingredient_id: Mapped[int] = mapped_column(ForeignKey("ingredients.id"))
    qty: Mapped[Decimal] = mapped_column(Numeric(14, 3))
    unit_cost: Mapped[Decimal] = mapped_column(MONEY)
    status: Mapped[str] = mapped_column(String(10), default="ordered")  # ordered|received


class CreditNote(Base):  # refunds are credit notes, never edits to the original invoice
    __tablename__ = "credit_notes"
    id: Mapped[int] = mapped_column(primary_key=True)
    note_no: Mapped[str] = mapped_column(String(30), unique=True, default="")
    invoice_id: Mapped[int] = mapped_column(ForeignKey("invoices.id"))
    amount: Mapped[Decimal] = mapped_column(MONEY)
    method: Mapped[str] = mapped_column(String(15), default="cash")
    reason: Mapped[str] = mapped_column(String(200))
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    approved_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class OrderCancellation(Base):
    __tablename__ = "order_cancellations"
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), primary_key=True)
    cancelled_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    approved_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    reason: Mapped[str] = mapped_column(String(200))
    at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class Shift(Base):
    __tablename__ = "shifts"
    id: Mapped[int] = mapped_column(primary_key=True)
    outlet_id: Mapped[int] = mapped_column(ForeignKey("outlets.id"), default=1)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    opened_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime)
    opening_cash: Mapped[Decimal] = mapped_column(MONEY, default=0)
    counted_cash: Mapped[Decimal | None] = mapped_column(MONEY)
    expected_cash: Mapped[Decimal | None] = mapped_column(MONEY)


class DayClosing(Base):
    __tablename__ = "day_closings"
    __table_args__ = (UniqueConstraint("outlet_id", "business_date"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    outlet_id: Mapped[int] = mapped_column(ForeignKey("outlets.id"), default=1)
    business_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(12), default="draft")  # draft|closed
    prepared_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    approved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    opening_cash: Mapped[Decimal] = mapped_column(MONEY, default=0)
    actual_cash: Mapped[Decimal] = mapped_column(MONEY, default=0)
    expected_cash: Mapped[Decimal] = mapped_column(MONEY, default=0)
    variance: Mapped[Decimal] = mapped_column(MONEY, default=0)
    variance_reason: Mapped[str] = mapped_column(String(200), default="")
    report_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime)


class Feedback(Base):
    __tablename__ = "feedback"
    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int | None] = mapped_column(ForeignKey("orders.id"))
    rating: Mapped[int] = mapped_column(Integer)  # 1-5
    comment: Mapped[str] = mapped_column(String(500), default="")
    at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class StaffCall(Base):  # customer/waiter help request or "order ready" alert for hall staff
    __tablename__ = "staff_calls"
    id: Mapped[int] = mapped_column(primary_key=True)
    table_id: Mapped[int | None] = mapped_column(ForeignKey("dining_tables.id"))
    kind: Mapped[str] = mapped_column(String(15))  # help|order_ready|bill
    resolved: Mapped[bool] = mapped_column(Boolean, default=False)
    at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class Setting(Base):  # GSTIN, state, bill template JSON, language, service charge, etc.
    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="")


def make_engine(
    url=(
        "mssql+pyodbc://@localhost/restaurant_pos"
        "?trusted_connection=yes"
        "&driver=ODBC+Driver+18+for+SQL+Server"
        "&TrustServerCertificate=yes"
    )
):
    return create_engine(url, pool_pre_ping=True)
