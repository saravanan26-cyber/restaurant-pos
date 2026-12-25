"""GST billing engine. Decimal only; configurable inclusive/exclusive, CGST+SGST or IGST."""
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP

D = Decimal
CENT = D("0.01")


def r2(x: Decimal) -> Decimal:
    return x.quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass
class LineIn:
    qty: int
    unit_price: Decimal
    gst_rate: Decimal
    inclusive: bool
    cgst_rate: Decimal | None = None
    sgst_rate: Decimal | None = None
    container_charge: Decimal = D(0)
    service_charge: Decimal = D(0)


@dataclass
class LineOut:
    taxable: Decimal
    tax: Decimal
    total: Decimal
    cgst: Decimal = D(0)
    sgst: Decimal = D(0)


@dataclass
class Bill:
    lines: list
    taxable: Decimal
    cgst: Decimal
    sgst: Decimal
    igst: Decimal
    discount: Decimal
    service_charge: Decimal
    round_off: Decimal
    grand_total: Decimal
    container_charge: Decimal = D(0)


def compute_bill(lines, discount=D(0), service_pct=D(0), interstate=False,
                 round_to_rupee=True, global_service_enabled=False) -> Bill:
    gross = [D(l.qty) * D(l.unit_price) for l in lines]
    total_gross = sum(gross, D(0))
    discount = min(D(discount), total_gross)
    # spread discount proportionally; last line absorbs rounding remainder
    shares, used = [], D(0)
    for i, g in enumerate(gross):
        s = (discount - used) if i == len(gross) - 1 else r2(discount * g / total_gross)
        shares.append(s); used += s
    outs, taxable_sum, tax_sum, cgst_sum, sgst_sum = [], D(0), D(0), D(0), D(0)
    for l, g, sh in zip(lines, gross, shares):
        net = g - sh
        rate = D(l.cgst_rate) + D(l.sgst_rate) if l.cgst_rate is not None and l.sgst_rate is not None else D(l.gst_rate)
        if l.inclusive:                       # extract tax from the inclusive amount
            taxable = r2(net * 100 / (100 + rate)); tax = net - taxable
        else:
            taxable = r2(net); tax = r2(taxable * rate / 100)
        if l.cgst_rate is not None and l.sgst_rate is not None:
            line_cgst = r2(tax * D(l.cgst_rate) / rate) if rate else D(0)
            line_sgst = tax - line_cgst
        else:
            line_cgst = r2(tax / 2)
            line_sgst = tax - line_cgst
        outs.append(LineOut(taxable, tax, taxable + tax, line_cgst, line_sgst))
        taxable_sum += taxable; tax_sum += tax
        cgst_sum += line_cgst; sgst_sum += line_sgst
    item_service = sum((D(line.qty) * D(line.service_charge) for line in lines), D(0))
    container_charge = sum((D(line.qty) * D(line.container_charge) for line in lines), D(0))
    service = (
        r2(taxable_sum * D(service_pct) / 100)
        if global_service_enabled or D(service_pct) != 0
        else r2(item_service)
    )
    cgst = sgst = igst = D(0)
    if interstate:
        igst = tax_sum
    else:
        cgst = cgst_sum; sgst = sgst_sum
    pre = taxable_sum + tax_sum + service + container_charge
    grand = pre.quantize(D(1), rounding=ROUND_HALF_UP) if round_to_rupee else pre
    return Bill(outs, taxable_sum, cgst, sgst, igst, discount, service, grand - pre, grand, container_charge)
