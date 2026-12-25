"""PrinterService interface; Windows spooler implementation (RAW text) + discovery."""
import sys
from abc import ABC, abstractmethod

class PrinterService(ABC):
    @abstractmethod
    def discover(self) -> list[str]: ...
    @abstractmethod
    def print_text(self, printer: str, text: str) -> None: ...

class WindowsPrinter(PrinterService):
    def discover(self):
        if sys.platform != "win32": return []
        import win32print
        return [p[2] for p in win32print.EnumPrinters(2 | 4)]
    def print_text(self, printer, text):
        import win32print
        h = win32print.OpenPrinter(printer)
        try:
            win32print.StartDocPrinter(h, 1, ("POS", None, "RAW"))
            win32print.StartPagePrinter(h)
            win32print.WritePrinter(h, text.encode("cp1252", "replace") + b"\n\n\n\x1d\x56\x00")
            win32print.EndPagePrinter(h); win32print.EndDocPrinter(h)
        finally: win32print.ClosePrinter(h)

def kot_text(k, order, width=32) -> str:
    where = f"{order.table.hall.name} / {order.table.name}" if order.table else order.order_type.upper()
    out = [f"KOT {k.kot_no} ({k.kind})", f"Order {order.order_no}", where, f"{k.created_at:%d-%m-%Y %H:%M}", "-" * width]
    for l in k.lines: out.append(f"{l.qty} x {l.name}" + (f"\n   * {l.note}" if l.note else ""))
    return "\n".join(out)

def run_queue(s, svc: PrinterService):
    """Print queued/failed jobs; mark printed so a restart never re-prints."""
    from .models import PrintJob, Printer
    for j in s.query(PrintJob).filter(PrintJob.status != "printed", PrintJob.attempts < 5):
        j.attempts += 1
        try:
            pr = s.get(Printer, j.printer_id) if j.printer_id else None
            if not pr: raise RuntimeError("No printer assigned")
            for _ in range(pr.copies):
                svc.print_text(pr.address or pr.name, j.payload)
            j.status = "printed"
        except Exception: j.status = "failed"

def bill_text(inv, order, bill, name, width=32, footer="Thank you! Visit again", tax_label="GST") -> str:
    where = f"{order.table.hall.name} / {order.table.name}" if order.table else order.order_type.upper()
    L = [name.center(width), f"{inv.invoice_no}  {inv.created_at:%d-%m-%y %H:%M}", where, "-" * width]
    for oi in (i for i in order.items if i.qty > 0):
        L.append(f"{oi.item.name_en[:17]:<17}{oi.qty:>3}{oi.qty * oi.unit_price:>12}")
    L.append("-" * width)
    for k, v in (("Taxable", inv.taxable), (f"{tax_label} CGST", inv.cgst),
                 (f"{tax_label} SGST", inv.sgst), (f"{tax_label} IGST", inv.igst),
                 ("Service", inv.service_charge), ("Discount", inv.discount), ("Round off", inv.round_off)):
        if v: L.append(f"{k:<20}{v:>12}")
    L.append(f"{'TOTAL':<20}{inv.grand_total:>12}")
    if footer: L.append(footer)
    return "\n".join(L)
