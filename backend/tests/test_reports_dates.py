"""The reports screen can ask for any past dates: only those days are counted, and bad dates are refused."""
from datetime import timedelta

import pytest

from apps.core.dates import business_date
from tests.conftest import client_for
from tests.test_phase3_operations import open_drawer, salon  # noqa: F401
from tests.test_reports_settings import sell

pytestmark = pytest.mark.django_db


def test_sales_of_chosen_dates_only(salon):  # noqa: F811
    s = salon
    open_drawer(s)
    sell(s, "a", [s["cut"].id])
    c, today = client_for(s["manager"], s["t"]), business_date()

    def ask(f, t):
        return c.get(f"/api/v1/reports/sales?from={f}&to={t}&branch_id={s['b']['HAW'].id}")

    yesterday = today - timedelta(days=1)
    assert ask(today, today).json()["stats"]["invoices"] == 1
    past = ask(yesterday - timedelta(days=30), yesterday).json()
    assert past["stats"]["invoices"] == 0 and past["stats"]["sales"] == "0.000" and len(past["days"]) == 31
    year = ask(today - timedelta(days=366), today)                     # the longest period the screen offers
    assert year.status_code == 200 and len(year.json()["days"]) == 367 and year.json()["stats"]["invoices"] == 1
    assert ask(today - timedelta(days=367), today).status_code == 422
    assert ask(today, yesterday).status_code == 422
    assert ask("2026-13-01", today).status_code == 422
