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
    any_of: tuple[str, ...]           # one of these permissions
    also: tuple[str, ...] = ()        # and all of these
    at_branch: bool = False           # the feature is looked up at the branch in use, not anywhere in the company


ITEMS = {i.code: i for i in (
    Item("day", "management_app", ("pos.invoices.view",)),
    Item("shifts", "management_app", ("cash.session.open", "cash.variance.approve"), ("pos.invoices.view",)),
    Item("approvals", "management_app", DECIDES),
    Item("suppliers_owed", "management_app", ("report.view.cost_profit",), ("pos.invoices.view",)),
    Item("stock_work", "pda", ("inventory.view",), at_branch=True),
    Item("stock_history", "pda", ("inventory.view",), at_branch=True),
)}
NEEDS = {"suppliers_owed": ("purchasing",)}   # features beside the item's own


@dataclass(frozen=True)
class Workspace:
    code: str
    all_of: tuple[str, ...]
    items: tuple[str, ...]


# in the order they are offered; the first is where someone starts
WORKSPACES = (
    Workspace("owner", ("org.manage", "pos.invoices.view", "report.view.cost_profit"), ("day", "approvals", "shifts", "suppliers_owed")),
    Workspace("accounting", ("accounting.view",), ("day", "approvals", "suppliers_owed")),
    Workspace("manager", (), ("day", "approvals", "shifts")),
    Workspace("inventory", ("inventory.view",), ("stock_work", "stock_history")),
)


def offered(permissions: set[str], *, company: set[str], branch: set[str]) -> list[dict]:
    """company: features usable anywhere in the company; branch: at the branch in use."""
    def may(code):
        i = ITEMS[code]
        have = branch if i.at_branch else company
        return i.feature in have and have.issuperset(NEEDS.get(code, ())) and permissions.issuperset(i.also) and not permissions.isdisjoint(i.any_of)
    out, seen = [], []
    for w in WORKSPACES:
        items = [c for c in w.items if may(c)] if permissions.issuperset(w.all_of) else []
        if not items or any(set(items) <= s for s in seen):      # nothing in it, or nothing new in it
            continue
        seen.append(set(items))
        out.append({"code": w.code, "items": items})
    return out
