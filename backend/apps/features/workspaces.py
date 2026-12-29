"""Workspaces of the KUW1 management app: who is offered which group of screens. One list, worked out from what the person may do
and what the company can use; the name of a role decides nothing. This only arranges the app: every endpoint checks again.

A screen that is not built is not listed. An app shows the items it knows and ignores the rest, so a new item here never breaks an
older app, and switching a feature off (Feature.is_active, the plan, the company) takes its item away without an update."""
from dataclasses import dataclass

DECIDES = ("inventory.order.approve", "inventory.transfer.approve", "inventory.count.approve", "cash.variance.approve")


@dataclass(frozen=True)
class Item:
    code: str
    feature: str                      # must be usable
    any_of: tuple[str, ...]           # one of these permissions; empty: none is needed
    also: tuple[str, ...] = ()        # and all of these
    at_branch: bool = False           # the feature is looked up at the branch in use, not anywhere in the company
    linked: bool = False              # only for someone whose login belongs to a staff member


ITEMS = {i.code: i for i in (
    Item("day", "management_app", ("pos.invoices.view",)),
    Item("shifts", "management_app", ("cash.session.open", "cash.variance.approve"), ("pos.invoices.view",)),
    Item("approvals", "management_app", DECIDES),
    Item("insights", "management_app", ("pos.invoices.view", "inventory.view", "cash.variance.approve", "report.view.cost_profit", "inventory.order", "inventory.order.approve")),
    Item("reports", "management_app", ("pos.invoices.view",)),
    Item("invoices", "management_app", ("pos.invoices.view",)),
    Item("appointments", "management_app", ("booking.view",)),
    Item("customers", "management_app", ("customers.view",)),
    Item("team", "management_app", ("staff.view", "commission.view.all")),
    Item("ratings", "management_app", ("customers.view",)),
    Item("my_work", "management_app", (), linked=True),
    Item("suppliers_owed", "management_app", ("report.view.cost_profit",), ("pos.invoices.view",)),
    Item("treasury", "management_app", ("cash.variance.approve", "accounting.view", "accounting.journal.post")),
    Item("expenses", "management_app", ("accounting.view",)),
    Item("buying", "management_app", ("inventory.order", "inventory.order.approve", "report.view.cost_profit")),
    Item("settlements", "management_app", ("accounting.view",)),
    Item("statements", "management_app", ("accounting.view",)),
    Item("stock_work", "pda", ("inventory.view",), at_branch=True),
    Item("stock_history", "pda", ("inventory.view",), at_branch=True),
)}
NEEDS = {"insights": ("insights",), "suppliers_owed": ("purchasing",), "buying": ("purchase_orders",)}         # features beside the item's own, anywhere in the company
NEEDS_HERE = {"appointments": ("appointments",)}    # and at the branch in use


@dataclass(frozen=True)
class Workspace:
    code: str
    all_of: tuple[str, ...]
    items: tuple[str, ...]
    any_of: tuple[str, ...] = ()


# in the order they are offered; the first is where someone starts
WORKSPACES = (
    Workspace("owner", ("org.manage", "pos.invoices.view", "report.view.cost_profit"), ("day", "approvals", "insights", "reports", "invoices", "appointments", "customers", "team", "shifts", "ratings", "treasury", "expenses", "suppliers_owed", "buying", "settlements", "statements")),
    Workspace("accounting", ("accounting.view",), ("day", "approvals", "expenses", "treasury", "statements", "settlements", "suppliers_owed", "buying", "reports", "insights", "invoices", "customers", "team")),
    Workspace("manager", (), ("day", "approvals", "appointments", "customers", "invoices", "shifts", "insights", "team", "reports", "ratings", "treasury", "buying"), DECIDES),
    Workspace("reception", (), ("appointments", "customers", "invoices", "shifts", "day")),
    Workspace("inventory", ("inventory.view",), ("stock_work", "stock_history", "insights")),
    Workspace("employee", (), ("my_work",)),
)


def offered(permissions: set[str], *, company: set[str], branch: set[str], linked: bool = False) -> list[dict]:
    """company: features usable anywhere in the company; branch: at the branch in use; linked: the login belongs to a staff member."""
    def may(code):
        i = ITEMS[code]
        have = branch if i.at_branch else company
        return (i.feature in have and have.issuperset(NEEDS.get(code, ())) and branch.issuperset(NEEDS_HERE.get(code, ())) and (linked or not i.linked)
                and permissions.issuperset(i.also) and (not i.any_of or not permissions.isdisjoint(i.any_of)))
    out, seen = [], []
    for w in WORKSPACES:
        mine = permissions.issuperset(w.all_of) and (not w.any_of or not permissions.isdisjoint(w.any_of))
        items = [c for c in w.items if may(c)] if mine else []
        if not items or any(set(items) <= s for s in seen):      # nothing in it, or nothing new in it
            continue
        seen.append(set(items))
        out.append({"code": w.code, "items": items})
    return out
