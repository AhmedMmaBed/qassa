"""Warranty claims on pieces with a serial number: opened, sent for repair, closed with a result. A replacement leaves the
stock as a loss of the shop; a refund goes through an ordinary return."""
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.audit.services.log import record as audit
from apps.core.dates import accounting_date, business_date
from apps.core.errors import ConflictError, DomainError
from apps.core.services.infra import next_number
from apps.inventory.models import Serial, WarrantyClaim, WarrantyEvent
from apps.inventory.services import purchasing

S, O = WarrantyClaim.Status, WarrantyClaim.Outcome


def open_claim(*, branch, serial: Serial, problem, user) -> WarrantyClaim:
    try:
        with transaction.atomic():
            serial = Serial.objects.select_for_update().get(id=serial.id)
            if serial.status != Serial.Status.SOLD or serial.bought_back:
                raise DomainError(code="serial_not_sold", details={"serial": serial.serial})
            year = accounting_date().year
            c = WarrantyClaim.objects.create(number=f"WR-{year}-{next_number(branch.tenant_id, f'warranty:{year}'):06d}", branch=branch, serial=serial,
                                             problem=problem.strip(), created_by=user,
                                             in_warranty=bool(serial.warranty_until and serial.warranty_until >= business_date()))
            WarrantyEvent.objects.create(claim=c, status=S.OPEN, note=problem.strip(), created_by=user)
            audit("inventory.warranty_opened", tenant_id=c.tenant_id, actor=user, obj=c, data={"number": c.number, "serial": serial.serial})
    except IntegrityError:
        raise ConflictError(code="claim_open")
    return c


def update_claim(claim, *, user, status, note="", outcome="", replacement: Serial | None = None) -> WarrantyClaim:
    with transaction.atomic():
        c = WarrantyClaim.objects.select_for_update().get(id=claim.id)
        if c.status == S.DONE:
            raise ConflictError(code="claim_closed")
        if status == S.DONE and not outcome:
            raise DomainError(code="claim_outcome_needed")
        if (outcome == O.REPLACED) != (replacement is not None) or (outcome and status != S.DONE):
            raise DomainError(code="claim_replacement_needed" if outcome == O.REPLACED else "bad_action")
        if replacement is not None:
            if Serial.objects.select_for_update().get(id=c.serial_id).status != Serial.Status.SOLD:      # returned since: its money went back
                raise DomainError(code="serial_not_sold", details={"serial": c.serial.serial})
            if replacement.product.kind != c.serial.product.kind or replacement.id == c.serial_id:
                raise DomainError(code="claim_replacement_needed")
            if replacement.product_id != c.serial.product_id and (replacement.product.actual_cost or c.serial.product.actual_cost):      # a return has to know what each cost
                raise DomainError(code="claim_replacement_same", details={"product": c.serial.product.name_ar})
            if replacement.branch_id != c.branch_id:
                raise DomainError(code="serial_not_here", details={"serial": replacement.serial})
            purchasing.adjust(branch=c.branch, warehouse=replacement.warehouse, product_id=replacement.product_id, qty_delta=-1, cause="damaged", user=user,
                              reason=f"{c.number}: warranty replacement", serials=[replacement], source=(purchasing.WARRANTY, c.id), role="WARRANTY_COSTS")
            old = c.serial       # the customer now holds the new piece; its warranty runs to the same day
            Serial.objects.filter(id=replacement.id).update(status=Serial.Status.SOLD, sold_line=old.sold_line_id, sold_on=old.sold_on, warranty_until=old.warranty_until)
            Serial.objects.filter(id=old.id).update(status=Serial.Status.OUT)
        c.status, c.outcome, c.replacement = status, outcome, replacement
        c.closed_at = timezone.now() if status == S.DONE else None
        c.save()
        WarrantyEvent.objects.create(claim=c, status=status, note=note.strip(), created_by=user)
        audit("inventory.warranty_updated", tenant_id=c.tenant_id, actor=user, obj=c, data={"number": c.number, "status": status, "outcome": outcome})
    return c
