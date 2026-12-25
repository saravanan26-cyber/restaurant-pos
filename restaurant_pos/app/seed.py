from decimal import Decimal as D
from sqlalchemy import select
from .db import SessionLocal, init_db
from .models import *

def seed(s):
    if s.scalar(select(Hall).limit(1)): return
    for name, n in (("AC Hall", 6), ("Non-AC Hall", 4)):
        h = Hall(name=name); s.add(h); s.flush()
        s.add_all(DiningTable(hall_id=h.id, name=f"T{i}") for i in range(1, n + 1))
    main, bev = Kitchen(name="Main Kitchen"), Kitchen(name="Beverage Counter"); s.add_all([main, bev]); s.flush()
    cats = {n: Category(name_en=n, name_ta=t, kitchen_id=k.id) for n, t, k in
            (("Biryani", "பிரியாணி", main), ("South Indian", "தென்னிந்திய", main), ("Beverages", "பானங்கள்", bev))}
    s.add_all(cats.values()); s.flush()
    for sku, en, ta, c, p, veg in (("B1", "Chicken Biryani", "சிக்கன் பிரியாணி", "Biryani", 220, False),
            ("S1", "Masala Dosa", "மசாலா தோசை", "South Indian", 80, True), ("S2", "Idli (2)", "இட்லி", "South Indian", 40, True),
            ("D1", "Tea", "தேநீர்", "Beverages", 15, True), ("D2", "Fresh Lime Juice", "எலுமிச்சை சாறு", "Beverages", 40, True)):
        s.add(MenuItem(sku=sku, name_en=en, name_ta=ta, category_id=cats[c].id, price=D(p), veg=veg, gst_rate=D(5)))

if __name__ == "__main__":
    init_db()
    with SessionLocal.begin() as s: seed(s)
    print("Sample halls, tables, kitchens and menu added")
