import os
import sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["POS_ADMIN_PASSWORD"] = "x"
from decimal import Decimal as D
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool
import app.db as d
d.engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}); d.SessionLocal.configure(bind=d.engine)
d.init_db()
from PySide6.QtWidgets import QApplication, QMessageBox, QInputDialog
from PySide6.QtCore import Qt
from app import services as S, seed
from app.models import *
import app.main as M, app.admin as A
a = QApplication([])
QMessageBox.information = QMessageBox.warning = staticmethod(lambda *x, **k: None)
QInputDialog.getText = staticmethod(lambda *x, **k: ("less spicy", True))
with d.SessionLocal.begin() as s:
    admin = S.login(s, "admin", "x"); assert admin and not S.login(s, "admin", "bad"); seed.seed(s)
m = M.Main(admin); m.show(); assert m.tabs.count() == 2
# admin CRUD through the generated forms
t = A.CrudTab(Hall); t.fields["name"].setText("Rooftop"); assert t.save()
t = A.CrudTab(DiningTable); t.fields["name"].setText("R1"); t.fields["hall_id"].setCurrentIndex(t.fields["hall_id"].findText("3 · Rooftop")); assert t.save()
t = A.CrudTab(User); t.fields["username"].setText("cash1"); t.fields["full_name"].setText("C1"); t.fields["role"].setCurrentText("cashier"); t.fields["password_hash"].setText("pw1"); assert t.save()
with d.SessionLocal() as s: c = S.login(s, "cash1", "pw1"); assert c and c.role == "cashier"
# POS flow on a table
with d.SessionLocal.begin() as s: tid = s.query(DiningTable).first().id; oid = S.start_order(s, admin, "dine_in", tid).id
dlg = M.OrderDialog(admin, oid); dlg.search.setText("dosa"); assert dlg.menu.count() == 1
dlg.add(dlg.menu.item(0)); dlg.lines.selectRow(0); dlg.change(1); dlg.note(); dlg.send(); dlg.send()
with d.SessionLocal() as s: assert s.query(Kot).count() == 1 and s.query(PrintJob).count() == 1
dlg.change(-1)   # approved cancel (admin) -> cancel KOT on next send
dlg.send()
with d.SessionLocal() as s: assert s.query(Kot).filter_by(kind="cancel").count() == 1
dlg.hold(); 
with d.SessionLocal.begin() as s: assert S.start_order(s, admin, "dine_in", tid).id == oid   # resume same order
dlg = M.OrderDialog(admin, oid); dlg.cash.setText("50"); dlg.ref.setText("UPI123"); dlg.pay()
with d.SessionLocal() as s:
    inv = s.query(Invoice).one(); ps = {p.method: p.amount for p in s.query(Payment)}
    assert ps["cash"] == D("50") and ps["upi"] == inv.grand_total - D("50"), ps
    assert s.query(PrintJob).filter_by(kind="bill").count() == 1 and s.get(DiningTable, tid).status == "cleaning"
m.zrep()
assert m.shift_badge.text() == "Shift: CLOSED"
with d.SessionLocal.begin() as s: aggregator_id = S.start_order(s, admin, "aggregator").id
agg = M.OrderDialog(admin, aggregator_id); assert agg.channel.currentText() == "Other"
agg.pax.setValue(3); agg.order_note.setText("Call on arrival"); agg.order_note.editingFinished.emit()
with d.SessionLocal() as s:
    details = s.get(OrderDetails, aggregator_id)
    assert details.pax == 3 and details.order_note == "Call on arrival" and details.channel == "other"
agg.close()
kds = M.KitchenDisplayDialog(); assert kds.rows.columnCount() == 6; kds.close()
tools = M.TableOperationsDialog(admin); assert tools.operation.count() == 2; tools.close()
with d.SessionLocal.begin() as s:
    delayed_kot = s.query(Kot).first(); delayed_kot.created_at = datetime.now() - timedelta(minutes=20)
alerts = M.OperationsAlertsDialog()
alert_texts = [alerts.alerts.item(i).text() for i in range(alerts.alerts.count())]
assert any("KOT not started" in text for text in alert_texts)
alerts.close()
print("UI SMOKE OK")
