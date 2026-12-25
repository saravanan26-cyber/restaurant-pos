"""Generic admin CRUD: one tab per table, form generated from the model columns."""
from decimal import Decimal
from PySide6.QtWidgets import *
from PySide6.QtCore import Qt
from sqlalchemy import inspect, Integer, Boolean, select
from sqlalchemy.exc import IntegrityError
from . import models as M, services as S
from .db import SessionLocal

TABS = [("Halls", M.Hall), ("Tables", M.DiningTable), ("Kitchens", M.Kitchen), ("Printers", M.Printer),
        ("Categories", M.Category), ("Menu items", M.MenuItem), ("Variants", M.Variant), ("Users", M.User),
        ("Customers", M.Customer), ("Ingredients", M.Ingredient), ("Recipes", M.RecipeLine),
        ("Suppliers", M.Supplier), ("Settings", M.Setting)]

def label(o):
    pk = inspect(o).mapper.primary_key[0].key
    for a in ("name", "name_en", "username", "key"):
        if hasattr(o, a): return f"{getattr(o, pk)} · {getattr(o, a)}"
    return str(getattr(o, pk))

class CrudTab(QWidget):
    def __init__(self, model):
        super().__init__(); self.model = model; self.cur = None; self.fields = {}
        self.cols = [c for c in inspect(model).columns if not (c.primary_key and isinstance(c.type, Integer))]
        lay = QHBoxLayout(self); self.list = QListWidget(); lay.addWidget(self.list, 1)
        form = QFormLayout(); box = QWidget(); box.setLayout(form); lay.addWidget(box, 2)
        for c in self.cols:
            self.fields[c.name] = w = self._widget(c)
            form.addRow("password" if c.name == "password_hash" else c.name, w)
        row = QHBoxLayout()
        for txt, fn in (("New", self.new), ("Save", self.save), ("Delete", self.delete)):
            b = QPushButton(txt); b.clicked.connect(fn); row.addWidget(b)
        form.addRow(row); self.list.currentRowChanged.connect(self.pick); self.reload()

    def _widget(self, c):
        if c.foreign_keys: return QComboBox()
        if c.name == "role": w = QComboBox(); w.addItems(M.ROLES); return w
        if isinstance(c.type, Boolean):
            w = QCheckBox(); w.setChecked(bool(c.default.arg) if c.default is not None and c.default.is_scalar else False); return w
        if isinstance(c.type, Integer):
            w = QSpinBox(); w.setRange(0, 10**9); return w
        w = QLineEdit()
        if c.name == "password_hash": w.setEchoMode(QLineEdit.Password)
        elif c.default is not None and c.default.is_scalar: w.setText(str(c.default.arg))
        return w

    def reload(self):
        with SessionLocal() as s:
            self.rows = list(s.scalars(select(self.model)))
            self.list.blockSignals(True); self.list.clear()
            for o in self.rows: self.list.addItem(label(o))
            self.list.blockSignals(False)
            for c in self.cols:
                if c.foreign_keys:
                    tgt = next(m for _, m in TABS if m.__table__.name == next(iter(c.foreign_keys)).column.table.name)
                    w = self.fields[c.name]; w.clear()
                    if c.nullable: w.addItem("—", None)
                    for o in s.scalars(select(tgt)): w.addItem(label(o), getattr(o, inspect(tgt).primary_key[0].key))

    def new(self): self.cur = None; self.list.clearSelection()

    def pick(self, i):
        if i < 0: return
        self.cur = self.rows[i]
        for c in self.cols:
            w, v = self.fields[c.name], getattr(self.cur, c.name)
            if c.name == "password_hash": w.clear()
            elif isinstance(w, QComboBox): w.setCurrentIndex(max(0, w.findData(v) if c.foreign_keys else w.findText(v)))
            elif isinstance(w, QCheckBox): w.setChecked(bool(v))
            elif isinstance(w, QSpinBox): w.setValue(int(v or 0))
            else: w.setText("" if v is None else str(v))

    def values(self):
        out = {}
        for c in self.cols:
            w = self.fields[c.name]
            if c.name == "password_hash":
                if w.text(): out[c.name] = S.hash_password(w.text())
                elif self.cur is None: raise ValueError("Password required")
            elif c.foreign_keys: out[c.name] = w.currentData()
            elif isinstance(w, QComboBox): out[c.name] = w.currentText()
            elif isinstance(w, QCheckBox): out[c.name] = w.isChecked()
            elif isinstance(w, QSpinBox): out[c.name] = w.value()
            else:
                t = w.text().strip(); py = c.type.python_type
                out[c.name] = (None if not t and c.nullable else (Decimal(t or "0") if py is Decimal else t))
        return out

    def save(self):
        try:
            v = self.values()
            with SessionLocal.begin() as s:
                if self.cur is None: s.add(self.model(**v))
                else:
                    pk = inspect(self.model).primary_key[0].key
                    o = s.get(self.model, getattr(self.cur, pk))
                    for k, x in v.items(): setattr(o, k, x)
            self.cur = None; self.reload()
            if "password_hash" in self.fields: self.fields["password_hash"].clear()
            return True
        except Exception as e:
            QMessageBox.warning(self, "Save failed", str(e)); return False

    def delete(self):
        if not self.cur: return
        try:
            with SessionLocal.begin() as s:
                s.delete(s.get(self.model, getattr(self.cur, inspect(self.model).primary_key[0].key)))
            self.cur = None; self.reload()
        except IntegrityError:
            QMessageBox.warning(self, "In use", "This record is used elsewhere. Untick 'active/available' instead.")

class AdminDialog(QDialog):
    def __init__(self):
        super().__init__(); self.setWindowTitle("Admin"); self.resize(900, 520)
        self.tabs = QTabWidget(); QVBoxLayout(self).addWidget(self.tabs)
        for name, m in TABS: self.tabs.addTab(CrudTab(m), name)
        self.tabs.currentChanged.connect(lambda i: self.tabs.widget(i).reload())
