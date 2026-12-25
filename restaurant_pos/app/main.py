import sys
from datetime import datetime, timedelta
from decimal import Decimal as D
from PySide6.QtWidgets import *
from PySide6.QtCore import Qt, QTimer
from sqlalchemy import select
from . import services as S, extras as X, config
from .db import SessionLocal, init_db
from .models import *
from .printing import kot_text, bill_text, run_queue, WindowsPrinter

COLORS = {"available": "#2e9e5b", "occupied": "#d9534f", "running": "#e8a33d",
          "bill_requested": "#7a5cc8", "reserved": "#3a7bd5", "cleaning": "#888888"}

def approve(parent, user, perm):
    """Return a user allowed to do `perm`: self if permitted, else ask for a manager login."""
    if S.can(user, perm): return user
    u, ok = QInputDialog.getText(parent, "Approval needed", "Manager username:")
    if not ok: return None
    p, ok = QInputDialog.getText(parent, "Approval needed", "Password:", QLineEdit.Password)
    a = None
    if ok:
        with SessionLocal() as s: a = S.login(s, u, p)
    if not a or not S.can(a, perm): QMessageBox.warning(parent, "Approval", "Not approved"); return None
    return a

class Login(QDialog):
    def __init__(self):
        super().__init__(); self.setWindowTitle(config.RESTAURANT_NAME + " – Login"); self.user = None
        f = QFormLayout(self); self.u, self.p = QLineEdit(), QLineEdit(); self.p.setEchoMode(QLineEdit.Password)
        b = QPushButton("Login"); b.setDefault(True); b.clicked.connect(self.go)
        f.addRow("Username", self.u); f.addRow("Password", self.p); f.addRow(b)
    def go(self):
        with SessionLocal() as s: self.user = S.login(s, self.u.text().strip(), self.p.text())
        if self.user: self.accept()
        else: QMessageBox.warning(self, "Login", "Invalid username or password")

class OrderDialog(QDialog):
    def __init__(self, user, order_id):
        super().__init__(); self.user, self.oid, self.row_ids = user, order_id, []; self.resize(1000, 580)
        self.search = QLineEdit(); self.search.setPlaceholderText("Search menu / தேடு"); self.menu = QListWidget()
        self.lines = QTableWidget(0, 4); self.lines.setHorizontalHeaderLabels(["Item", "Qty", "Note", "Total"])
        self.lines.setSelectionBehavior(QAbstractItemView.SelectRows); self.lines.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.disc = QDoubleSpinBox(); self.disc.setRange(0, 100); self.disc.setSuffix(" %")
        self.cash = QLineEdit(); self.other = QComboBox(); self.other.addItems(["upi", "card", "bank"]); self.ref = QLineEdit()
        self.total = QLabel(); self.total.setStyleSheet("font-size:20px;font-weight:bold")
        with SessionLocal.begin() as s:
            order = s.get(Order, order_id)
            self.order_type = order.order_type
            details = s.get(OrderDetails, order_id)
            if details is None:
                details = OrderDetails(order_id=order_id, channel="other" if self.order_type == "aggregator" else "direct")
                s.add(details)
                s.flush()
            self.details_values = (order.customer_id, details.pax, details.channel,
                                   details.source_order_no, details.captain, details.order_note)
            self.customers = [(c.id, f"{c.name} · {c.phone}") for c in s.scalars(select(Customer).order_by(Customer.name))]
            self.items = [(i.id, f"{i.name_en} / {i.name_ta}  ₹{i.price}") for i in
                          s.scalars(select(MenuItem).where(MenuItem.available))]
        L = QHBoxLayout(self); left = QVBoxLayout(); left.addWidget(self.search); left.addWidget(self.menu); L.addLayout(left, 2)
        R = QVBoxLayout(); L.addLayout(R, 3)
        details_form = QFormLayout()
        customer_row = QHBoxLayout(); self.customer = QComboBox(); self.customer.addItem("Walk-in", None)
        for cid, label in self.customers: self.customer.addItem(label, cid)
        self.customer.setCurrentIndex(max(0, self.customer.findData(self.details_values[0])))
        add_customer = QPushButton("Add guest"); add_customer.clicked.connect(self.add_customer)
        customer_row.addWidget(self.customer, 1); customer_row.addWidget(add_customer)
        details_form.addRow("Customer", customer_row)
        self.pax = QSpinBox(); self.pax.setRange(1, 50); self.pax.setValue(self.details_values[1])
        details_form.addRow("Guests", self.pax)
        self.channel = QComboBox(); self.channel.addItems(["Swiggy", "Zomato", "Other"])
        if self.order_type == "aggregator":
            channel_index = max(0, self.channel.findText(self.details_values[2].title()))
            self.channel.setCurrentIndex(channel_index)
            details_form.addRow("Aggregator", self.channel)
            self.source_order_no = QLineEdit(self.details_values[3]); self.source_order_no.setPlaceholderText("Platform order ID")
            details_form.addRow("Platform order ID", self.source_order_no)
        else:
            self.source_order_no = QLineEdit(self.details_values[3])
        self.captain = QLineEdit(self.details_values[4]); self.captain.setPlaceholderText("Waiter / captain")
        self.order_note = QLineEdit(self.details_values[5]); self.order_note.setPlaceholderText("Kitchen or service note")
        details_form.addRow("Captain", self.captain); details_form.addRow("Order note", self.order_note)
        self.favorites = QComboBox(); self.favorites.setPlaceholderText("Select a returning guest")
        self.favorite_add = QPushButton("Add favorite"); self.favorite_add.clicked.connect(self.add_favorite)
        favorite_row = QHBoxLayout(); favorite_row.addWidget(self.favorites, 1); favorite_row.addWidget(self.favorite_add)
        details_form.addRow("Guest favorites", favorite_row)
        R.addLayout(details_form); R.addWidget(self.lines)
        def row(*btns):
            h = QHBoxLayout()
            for t, f in btns: b = QPushButton(t); b.clicked.connect(f); h.addWidget(b)
            R.addLayout(h)
        row(("+", lambda: self.change(1)), ("−", lambda: self.change(-1)), ("Note", self.note))
        f = QFormLayout(); f.addRow("Discount", self.disc); f.addRow("Cash received", self.cash)
        f.addRow("Balance by", self.other); f.addRow("Reference", self.ref); R.addLayout(f); R.addWidget(self.total)
        row(("Send KOT", self.send), ("Split bill", self.split_bill), ("Bill requested", self.bill_req),
            ("Hold", self.hold), ("Pay", self.pay))
        self.customer.currentIndexChanged.connect(self.customer_changed)
        self.pax.valueChanged.connect(self.save_details)
        self.channel.currentIndexChanged.connect(self.save_details)
        self.source_order_no.editingFinished.connect(self.save_details)
        self.captain.editingFinished.connect(self.save_details)
        self.order_note.editingFinished.connect(self.save_details)
        self.search.textChanged.connect(self.filter); self.menu.itemDoubleClicked.connect(self.add)
        self.disc.valueChanged.connect(lambda _: self.refresh()); self.filter(); self.refresh()
        self.reload_favorites()
    def filter(self):
        q = self.search.text().lower(); self.menu.clear()
        for iid, text in self.items:
            if q in text.lower(): it = QListWidgetItem(text); it.setData(Qt.UserRole, iid); self.menu.addItem(it)
    def sel(self):
        r = self.lines.currentRow(); return self.row_ids[r] if 0 <= r < len(self.row_ids) else None
    def add(self, it):
        with SessionLocal.begin() as s: S.add_item(s, s.get(Order, self.oid), s.get(MenuItem, it.data(Qt.UserRole)))
        self.refresh()
    def save_details(self, *_):
        with SessionLocal.begin() as s:
            order = s.get(Order, self.oid); details = s.get(OrderDetails, self.oid)
            order.customer_id = self.customer.currentData()
            details.pax = self.pax.value()
            details.channel = self.channel.currentText().lower() if self.order_type == "aggregator" else "direct"
            details.source_order_no = self.source_order_no.text().strip()
            details.captain = self.captain.text().strip()
            details.order_note = self.order_note.text().strip()
    def customer_changed(self, *_):
        self.save_details()
        self.reload_favorites()
    def add_customer(self):
        name, ok = QInputDialog.getText(self, "New guest", "Customer name:")
        if not ok or not name.strip(): return
        phone, ok = QInputDialog.getText(self, "New guest", "Mobile number:")
        if not ok or not phone.strip(): return
        try:
            with SessionLocal.begin() as s:
                customer = s.scalar(select(Customer).where(Customer.phone == phone.strip()))
                if customer is None:
                    customer = Customer(name=name.strip(), phone=phone.strip())
                    s.add(customer); s.flush()
                customer_id, label = customer.id, f"{customer.name} · {customer.phone}"
            index = self.customer.findData(customer_id)
            if index < 0: self.customer.addItem(label, customer_id); index = self.customer.count() - 1
            self.customer.setCurrentIndex(index)
        except Exception as e: QMessageBox.warning(self, "Guest", str(e))
    def reload_favorites(self):
        self.favorites.clear()
        customer_id = self.customer.currentData()
        if customer_id is None:
            self.favorites.addItem("Select a returning guest")
            self.favorite_add.setEnabled(False)
            return
        with SessionLocal() as s:
            favorites = S.customer_favorites(s, customer_id)
            for item in favorites: self.favorites.addItem(f"{item.name_en} · ₹{item.price}", item.id)
        if not favorites: self.favorites.addItem("No previous orders")
        self.favorite_add.setEnabled(bool(favorites))
    def add_favorite(self):
        item_id = self.favorites.currentData()
        if item_id is None: return
        with SessionLocal.begin() as s: S.add_item(s, s.get(Order, self.oid), s.get(MenuItem, item_id))
        self.refresh()
    def split_bill(self):
        item_id = self.sel()
        if item_id is None: return
        with SessionLocal() as s:
            item = s.get(OrderItem, item_id); qty = item.qty
            live_count = sum(1 for line in s.get(Order, self.oid).items if line.qty > 0)
        max_qty = qty - 1 if live_count == 1 else qty
        if max_qty < 1:
            QMessageBox.information(self, "Split bill", "Add another item before splitting this bill.")
            return
        move_qty, ok = QInputDialog.getInt(self, "Split bill", "Quantity to move to a new bill:",
                                           1, 1, max_qty)
        if not ok: return
        with SessionLocal.begin() as s:
            order = s.get(Order, self.oid)
            new_order = X.split_bill(s, s.get(User, self.user.id), order, {item_id: move_qty})
            new_id = new_order.id
        self.refresh()
        OrderDialog(self.user, new_id).exec()
    def change(self, d):
        i = self.sel()
        if i is None: return
        with SessionLocal.begin() as s:
            oi = s.get(OrderItem, i)
            if d > 0: oi.qty += 1
            elif oi.qty > oi.kot_sent_qty: oi.qty -= 1            # not yet in kitchen: free to remove
            else:                                                  # already sent: needs approval + reason
                a = approve(self, self.user, "cancel")
                reason, ok = QInputDialog.getText(self, "Cancel item", "Reason:")
                if not a or not ok or not reason.strip(): return
                try: S.cancel_item(s, s.get(User, self.user.id), s.get(User, a.id), oi, 1, reason)
                except Exception as e: QMessageBox.warning(self, "Cancel", str(e)); return
        self.refresh()
    def note(self):
        i = self.sel()
        if i is None: return
        t, ok = QInputDialog.getText(self, "Item note", "Cooking instruction:")
        if ok:
            with SessionLocal.begin() as s: s.get(OrderItem, i).note = t
            self.refresh()
    def send(self):
        with SessionLocal.begin() as s:
            o = s.get(Order, self.oid); u = s.get(User, self.user.id)
            for k in S.generate_kots(s, o, u):   # stored first; the print queue sends them later
                kit = s.get(Kitchen, k.kitchen_id) if k.kitchen_id else None
                printer = s.get(Printer, kit.printer_id) if kit and kit.printer_id else None
                if printer and printer.auto_print:
                    width = 32 if printer.paper_mm == 58 else 48
                    S.queue_print(s, "kot", k.id, printer.id, kot_text(k, o, width))
            if o.table and o.table.status == "available": o.table.status = "running"
        self.refresh()
    def bill_req(self):
        with SessionLocal.begin() as s:
            o = s.get(Order, self.oid); o.status = "bill_requested"
            if o.table: o.table.status = "bill_requested"
        self.accept()
    def hold(self):
        with SessionLocal.begin() as s: s.get(Order, self.oid).status = "held"
        self.accept()
    def pay(self):
        pct = D(str(self.disc.value())); a = None
        if pct > 0:
            a = approve(self, self.user, "discount")
            if not a: return
        try:
            self.send()                                   # never lose un-sent items
            with SessionLocal.begin() as s:
                o = s.get(Order, self.oid); disc = S.pct_discount(o, pct); b = S.bill_for(o, disc)
                cash = D(self.cash.text() or "0"); due = b.grand_total
                pays = [("cash", cash, "")] if cash > 0 else []
                if cash < due: pays.append((self.other.currentText(), due - cash, self.ref.text()))
                inv = S.settle(s, o, s.get(User, self.user.id), pays, discount=disc, approver=s.get(User, a.id) if a else None)
                pr = s.get(Setting, "billing_printer_id")
                printer_id = int(pr.value) if pr and pr.value else None
                printer = s.get(Printer, printer_id) if printer_id else None
                restaurant = s.get(Setting, "restaurant_name")
                footer = s.get(Setting, "bill_footer")
                tax_label = s.get(Setting, "tax_label")
                name = restaurant.value if restaurant and restaurant.value else config.RESTAURANT_NAME
                footer_text = footer.value if footer else "Thank you! Visit again"
                tax_label_text = tax_label.value if tax_label and tax_label.value else "GST"
                width = 32 if not printer or printer.paper_mm == 58 else 48
                S.queue_print(
                    s, "bill", inv.id, printer_id,
                    bill_text(inv, o, b, name, width, footer_text, tax_label_text),
                )
                change = max(D(0), cash - due)
            QMessageBox.information(self, "Paid", f"Invoice {inv.invoice_no}\nChange: ₹{change}"); self.accept()
        except Exception as e: QMessageBox.warning(self, "Payment", str(e))
    def refresh(self):
        with SessionLocal() as s:
            o = s.get(Order, self.oid); live = [i for i in o.items if i.qty > 0]
            self.lines.setRowCount(len(live)); self.row_ids = [i.id for i in live]
            for r, oi in enumerate(live):
                for c, v in enumerate((oi.item.name_en, str(oi.qty), oi.note, str(oi.qty * oi.unit_price))):
                    self.lines.setItem(r, c, QTableWidgetItem(v))
            if live: self.total.setText(f"Total: ₹{S.bill_for(o, S.pct_discount(o, D(str(self.disc.value())))).grand_total}")
            else: self.total.setText("Total: ₹0")

class KitchenDisplayDialog(QDialog):
    def __init__(self):
        super().__init__(); self.setWindowTitle("Kitchen display"); self.resize(1050, 620)
        layout = QVBoxLayout(self); top = QHBoxLayout()
        top.addWidget(QLabel("Production unit"))
        self.kitchen = QComboBox(); self.kitchen.addItem("All kitchens", None); top.addWidget(self.kitchen)
        refresh = QPushButton("Refresh"); refresh.clicked.connect(self.reload); top.addWidget(refresh); top.addStretch()
        layout.addLayout(top)
        self.rows = QTableWidget(0, 6); self.rows.setHorizontalHeaderLabels(
            ["KOT", "Order", "Kitchen", "Status", "Items / instructions", "Next step"])
        self.rows.horizontalHeader().setSectionResizeMode(4, QHeaderView.Stretch)
        self.rows.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.rows.setSelectionBehavior(QAbstractItemView.SelectRows); layout.addWidget(self.rows)
        self.kitchen.currentIndexChanged.connect(self.reload)
        self.timer = QTimer(self); self.timer.timeout.connect(self.reload); self.timer.start(5000)
        self.reload()
    def reload(self, *_):
        selected = self.kitchen.currentData()
        with SessionLocal() as s:
            kitchens = list(s.scalars(select(Kitchen).order_by(Kitchen.name)))
            if self.kitchen.count() == 1:
                self.kitchen.blockSignals(True)
                for kitchen in kitchens: self.kitchen.addItem(kitchen.name, kitchen.id)
                self.kitchen.blockSignals(False)
            stmt = select(Kot).where(Kot.status != "served").order_by(Kot.created_at)
            if selected is not None: stmt = stmt.where(Kot.kitchen_id == selected)
            tickets = list(s.scalars(stmt))
            data = []
            for kot in tickets:
                order = s.get(Order, kot.order_id)
                kitchen = s.get(Kitchen, kot.kitchen_id) if kot.kitchen_id else None
                items = " · ".join(f"{line.qty}× {line.name}" + (f" ({line.note})" if line.note else "")
                                   for line in kot.lines)
                data.append((kot.id, kot.kot_no, order.order_no, kitchen.name if kitchen else "Unassigned",
                             kot.status, f"{kot.kind}: {items}"))
            self.rows.setRowCount(len(data))
            for row, (kot_id, kot_no, order_no, kitchen_name, status, item_text) in enumerate(data):
                for column, value in enumerate((kot_no, order_no, kitchen_name, status, item_text)):
                    self.rows.setItem(row, column, QTableWidgetItem(value))
                label = {"pending": "Start", "preparing": "Mark ready", "ready": "Mark served"}.get(status, "Next")
                button = QPushButton(label); button.clicked.connect(lambda _, kid=kot_id: self.advance(kid))
                self.rows.setCellWidget(row, 5, button)
    def advance(self, kot_id):
        with SessionLocal.begin() as s:
            kot = s.get(Kot, kot_id)
            if kot and kot.status != "served": S.advance_kot(s, kot)
        self.reload()

class OperationsAlertsDialog(QDialog):
    def __init__(self):
        super().__init__(); self.setWindowTitle("Operational alerts"); self.resize(620, 420)
        layout = QVBoxLayout(self); self.summary = QLabel(); layout.addWidget(self.summary)
        self.alerts = QListWidget(); layout.addWidget(self.alerts)
        close = QPushButton("Close"); close.clicked.connect(self.accept); layout.addWidget(close)
        self.reload()
    def reload(self):
        cutoff = datetime.now() - timedelta(minutes=15)
        now = datetime.now()
        messages = []
        with SessionLocal() as s:
            orders = list(s.scalars(select(Order).where(Order.status.in_(ACTIVE_ORDER))))
            for order in orders:
                if order.status == "bill_requested":
                    messages.append(f"Bill requested · {order.order_no} · {order.table.name if order.table else order.order_type}")
                if order.table and now - order.created_at > timedelta(minutes=60):
                    messages.append(f"Long table occupancy · {order.table.name} · {order.order_no}")
            tickets = s.scalars(select(Kot).where(Kot.status.in_(("pending", "preparing"))))
            for ticket in tickets:
                if ticket.created_at < cutoff:
                    stage = "KOT not started" if ticket.status == "pending" else "Kitchen ticket delayed"
                    messages.append(f"{stage} · {ticket.kot_no}")
            messages.extend(f"Low stock · {item.name} · {item.stock} {item.unit}" for item in X.low_stock(s))
            calls = s.scalars(select(StaffCall).where(StaffCall.resolved.is_(False)))
            for call in calls:
                table = s.get(DiningTable, call.table_id) if call.table_id else None
                messages.append(f"Unresolved staff call · {call.kind}" + (f" · {table.name}" if table else ""))
        self.alerts.clear()
        self.summary.setText(f"{len(messages)} active operational alert(s)")
        if not messages: messages = ["All clear — no operational issues need attention."]
        for message in messages: self.alerts.addItem(QListWidgetItem("⚠  " + message))

class TableOperationsDialog(QDialog):
    def __init__(self, user):
        super().__init__(); self.user = user; self.setWindowTitle("Table operations"); self.resize(480, 240)
        form = QFormLayout(self); self.operation = QComboBox()
        self.operation.addItems(["Transfer order to available table", "Merge table orders"])
        self.source = QComboBox(); self.destination = QComboBox()
        form.addRow("Operation", self.operation); form.addRow("Source order", self.source)
        form.addRow("Destination", self.destination)
        buttons = QHBoxLayout(); run = QPushButton("Apply"); close = QPushButton("Cancel")
        buttons.addStretch(); buttons.addWidget(close); buttons.addWidget(run); form.addRow(buttons)
        self.operation.currentIndexChanged.connect(self.reload_sources)
        self.source.currentIndexChanged.connect(self.reload_destinations)
        run.clicked.connect(self.apply); close.clicked.connect(self.reject)
        self.reload_sources()
    def reload_sources(self, *_):
        with SessionLocal() as s:
            orders = list(s.scalars(select(Order).where(
                Order.status.in_(ACTIVE_ORDER), Order.table_id.is_not(None)
            ).order_by(Order.id)))
            self.source_orders = [(o.id, o.table_id, f"{o.table.name} · {o.order_no}") for o in orders]
        self.source.clear()
        for order_id, _, label in self.source_orders: self.source.addItem(label, order_id)
        self.reload_destinations()
    def reload_destinations(self, *_):
        self.destination.clear()
        source_id = self.source.currentData()
        if source_id is None: return
        with SessionLocal() as s:
            source = s.get(Order, source_id)
            if self.operation.currentIndex() == 0:
                tables = s.scalars(select(DiningTable).where(
                    DiningTable.active, DiningTable.status == "available",
                    DiningTable.id != source.table_id
                ).order_by(DiningTable.name))
                for table in tables: self.destination.addItem(f"Table {table.name}", table.id)
            else:
                orders = s.scalars(select(Order).where(
                    Order.status.in_(ACTIVE_ORDER), Order.table_id.is_not(None), Order.id != source_id
                ).order_by(Order.id))
                for order in orders: self.destination.addItem(f"{order.table.name} · {order.order_no}", order.id)
    def apply(self):
        source_id, destination_id = self.source.currentData(), self.destination.currentData()
        if source_id is None or destination_id is None:
            QMessageBox.information(self, "Table operations", "Choose an active source and destination.")
            return
        try:
            with SessionLocal.begin() as s:
                source = s.get(Order, source_id)
                if self.operation.currentIndex() == 0:
                    X.transfer_table_order(s, s.get(User, self.user.id), source, s.get(DiningTable, destination_id))
                else:
                    X.merge_table_orders(s, s.get(User, self.user.id), source, s.get(Order, destination_id))
            self.accept()
        except Exception as e: QMessageBox.warning(self, "Table operation failed", str(e))

class Main(QMainWindow):
    def __init__(self, user):
        super().__init__(); self.user = user; self.setWindowTitle(f"{config.RESTAURANT_NAME} – {user.full_name} ({user.role})")
        self.tabs = QTabWidget(); self.setCentralWidget(self.tabs); self.resize(1000, 650); self.load()
        tb = self.addToolBar("main"); tb.addAction("Refresh", self.load)
        for label, typ in (("Counter Sale", "counter"), ("Takeaway", "takeaway"), ("Parcel", "parcel"),
                           ("Aggregator", "aggregator")):
            tb.addAction(label, lambda t=typ: self.open_order(t, None))
        tb.addAction("Held", self.held); tb.addAction("Open Shift", self.shift_open); tb.addAction("Close Shift", self.shift_close)
        tb.addAction("Table tools", self.table_tools)
        tb.addAction("Alerts", self.operations_alerts)
        if S.can(user, "kds"): tb.addAction("Kitchen Display", self.kitchen_display)
        if S.can(user, "reports"): tb.addAction("Z-Report", self.zrep)
        if S.can(user, "*"): tb.addAction("Admin", lambda: (AdminDialog().exec(), self.load()))
        self.shift_badge = QLabel(); tb.addWidget(self.shift_badge); self.update_shift_badge()
        if sys.platform == "win32":
            self.timer = QTimer(self); self.timer.timeout.connect(self.print_tick); self.timer.start(5000)
    def print_tick(self):
        with SessionLocal.begin() as s: run_queue(s, WindowsPrinter())
    def load(self):
        self.tabs.clear()
        with SessionLocal() as s:
            for h in s.scalars(select(Hall).where(Hall.active)):
                w = QWidget(); g = QGridLayout(w)
                for n, t in enumerate(s.scalars(select(DiningTable).where(DiningTable.hall_id == h.id, DiningTable.active))):
                    b = QPushButton(f"{t.name}\n{t.status}"); b.setMinimumSize(110, 80)
                    b.setStyleSheet(f"background:{COLORS[t.status]};color:white;font-weight:bold")
                    b.clicked.connect(lambda _=0, tid=t.id: self.open_order("dine_in", tid)); g.addWidget(b, n // 6, n % 6)
                self.tabs.addTab(w, h.name)
    def held(self):
        with SessionLocal() as s: rows = [(o.id, o.order_no) for o in s.scalars(select(Order).where(Order.status == "held"))]
        if not rows: return QMessageBox.information(self, "Held", "No held orders")
        name, ok = QInputDialog.getItem(self, "Held orders", "Resume:", [r[1] for r in rows], 0, False)
        if ok:
            oid = next(i for i, n in rows if n == name)
            with SessionLocal.begin() as s: s.get(Order, oid).status = "open"
            OrderDialog(self.user, oid).exec(); self.load()
    def shift_open(self):
        c, ok = QInputDialog.getText(self, "Open shift", "Opening cash:", text="0")
        if ok:
            try:
                with SessionLocal.begin() as s: X.open_shift(s, s.get(User, self.user.id), D(c))
                self.update_shift_badge(); return True
            except Exception as e: QMessageBox.warning(self, "Shift", str(e))
        return False
    def shift_close(self):
        c, ok = QInputDialog.getText(self, "Close shift", "Counted cash in drawer:")
        if ok:
            try:
                with SessionLocal.begin() as s: exp, diff = X.close_shift(s, s.get(User, self.user.id), D(c))
                QMessageBox.information(self, "Shift closed", f"Expected ₹{exp}\nDifference ₹{diff}")
                self.update_shift_badge()
            except Exception as e: QMessageBox.warning(self, "Shift", str(e))
    def update_shift_badge(self):
        with SessionLocal() as s:
            opened = s.scalar(select(Shift.id).where(Shift.user_id == self.user.id, Shift.closed_at.is_(None)))
        self.shift_badge.setText("Shift: OPEN" if opened else "Shift: CLOSED")
        self.shift_badge.setStyleSheet("color:#16834f;font-weight:bold" if opened else "color:#a45a22;font-weight:bold")
    def table_tools(self):
        if TableOperationsDialog(self.user).exec() == QDialog.Accepted: self.load()
    def kitchen_display(self):
        KitchenDisplayDialog().exec()
    def operations_alerts(self):
        OperationsAlertsDialog().exec()
    def zrep(self):
        from datetime import date
        with SessionLocal() as s: txt = X.z_text(X.z_report(s, date.today()))
        QMessageBox.information(self, "Z-Report", txt)
    def open_order(self, typ, table_id):
        with SessionLocal() as s:
            opened = s.scalar(select(Shift.id).where(Shift.user_id == self.user.id, Shift.closed_at.is_(None)))
        if not opened:
            answer = QMessageBox.question(self, "Shift required",
                "Open a cashier shift before starting an order?",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes)
            if answer != QMessageBox.Yes or not self.shift_open(): return
        with SessionLocal.begin() as s: oid = S.start_order(s, s.get(User, self.user.id), typ, table_id).id
        OrderDialog(self.user, oid).exec(); self.load()

from .admin import AdminDialog

def run():
    init_db(); app = QApplication(sys.argv); dlg = Login()
    if dlg.exec() == QDialog.Accepted:
        w = Main(dlg.user); w.show(); sys.exit(app.exec())

if __name__ == "__main__": run()
