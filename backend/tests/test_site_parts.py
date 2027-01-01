"""Live pieces of the public site: they follow the platform console, and nothing typed there can break the page."""
import json

from rest_framework.test import APIClient

from apps.platform.models import Plan, PlatformSettings
from apps.platform.services import shop_plans
from tests.conftest import ensure_catalogue

URL = "/api/v1/public/site"


def get(path):
    r = APIClient().get(f"{URL}/{path}")
    assert r.status_code == 200
    return r.content.decode()


def _plans():
    Plan.objects.all().delete()
    Plan.objects.create(code="basic", name_ar="أساسي", name_en="Basic", monthly_price="15.000", max_branches=1, max_staff=3, sort=1,
                        features_ar=["كاشير"], features_en=["POS"])
    return Plan.objects.create(code="chains", name_ar="سلاسل", name_en="Chains", monthly_price="1069.500", max_branches=99, max_staff=99, sort=2, highlight=True,
                               features_ar=["كل مميزات الأساسي", "لوحة موحدة"], features_en=["Everything in Basic", "One dashboard"])


def test_prices_follow_the_plans(db):
    chains = _plans()
    ar, en = get("ar/prices"), get("en/prices")
    assert "15.000 د.ك" in ar and "1,069.500 د.ك" in ar and "1 فرع · 3 مستخدم" in ar and "فروع بلا حدود" in ar
    assert "15.000 KWD" in en and 'data-plan="basic"' in en and "Unlimited users" in en
    assert "<table>" not in get("en/plans") and 'data-plan="basic"' in get("en/plans")   # the cards alone, for the home page
    table = en[en.index("<table>"):]
    assert "Everything in Basic" not in table           # says what is inherited; not a feature row
    assert table.count("✓") == 3 and table.count("—") == 1   # POS in both, One dashboard only in Chains
    assert get("ar/from") == "15.000 د.ك" and get("en/from") == "15.000 KWD"
    assert get("en/plan-options") == '<option value="basic">Basic</option><option value="chains">Chains</option>'
    assert "- Basic: 15.000 KWD / month (1 branch · 3 users): POS" in get("en/plans-text")
    offers = json.loads("{" + get("en/offers").lstrip(",") + "}")["offers"]
    assert offers[0]["url"] == "https://kuw1.com/en/pricing"
    assert [(o["name"], o["price"], o["priceCurrency"]) for o in offers] == [("Basic", "15.000", "KWD"), ("Chains", "1069.500", "KWD")]
    Plan.objects.filter(code="basic").update(monthly_price="17.250")
    assert get("en/from") == "17.250 KWD"
    Plan.objects.filter(id=chains.id).update(is_active=False)
    assert "Chains" not in get("en/prices")


def test_shop_plans_are_shown_beside_the_salons_own(db):
    ensure_catalogue()
    _plans()
    alone = get("en/prices")
    assert shop_plans.add(show=False) == ["shop-basic", "shop-pro", "shop-chains"]
    assert get("en/prices") == alone and "For salons" not in alone         # hidden plans change nothing
    Plan.objects.update(is_active=True)
    en = get("en/prices")
    shops, salons = en[en.index("For shops"):en.index("For salons")], en[en.index("For salons"):]
    assert all(x in shops for x in ("Shop Basic", "29.000 KWD", "1 branch · 3 users · 1 till<", "3 branches · 10 users · 9 tills", "10 branches · Unlimited users · Unlimited tills"))
    assert "Shop" not in salons and "One dashboard" in salons and "One dashboard" not in shops and "till" not in salons
    assert "Everything in Shop Basic" not in shops[shops.index("<table>"):]
    assert "or 290.000 KWD for a full year, the price of 10 months" in shops and "full year" not in salons
    assert "أو 150.000 د.ك للسنة كاملة، بسعر 10 أشهر" in get("ar/plans") and "150.000 KWD for a full year" in get("en/plans-text")
    Plan.objects.filter(code="shop-pro").update(yearly_months=0)
    assert "290.000" not in get("en/prices")                              # a year is not sold: not shown
    assert 'value="shop-pro"' in get("ar/plan-options") and len(json.loads("{" + get("en/offers").lstrip(",") + "}")["offers"]) == 5


def test_no_plans_gives_empty_pieces(db):
    Plan.objects.update(is_active=False)
    for part in ("plans", "prices", "from", "offers", "plan-options", "plans-text"):
        assert get(f"ar/{part}") == ""


def test_settings_pieces_and_escaping(db):
    _plans()
    assert get("ar/headline") == ""                     # empty: the page keeps its own headline
    c = PlatformSettings.get()
    c.headline_ar, c.trial_days, c.sales_whatsapp, c.support_email = "<script>x</script>", 14, "+965 5555 1234", "help@qassa.test"
    c.save()
    Plan.objects.filter(code="basic").update(name_en="</script><b>")
    assert get("ar/headline") == "&lt;script&gt;x&lt;/script&gt;" and get("en/trial") == "14"
    assert "https://wa.me/96555551234?text=" in get("ar/contact") and "KUW1" in get("ar/contact") and "help@qassa.test" in get("en/contact-line")
    assert "<b>" not in get("en/prices") and "<" not in get("en/offers")
    assert json.loads("{" + get("en/offers").lstrip(",") + "}")["offers"][0]["name"] == "</script><b>"


def test_unknown_piece_or_language_is_404(db):
    for path in ("ar/nope", "fr/prices"):
        assert APIClient().get(f"{URL}/{path}").status_code == 404


def test_the_sign_up_button_shows_only_while_it_is_open(db):
    assert get("ar/signup") == get("en/signup") == ""
    PlatformSettings.get()
    PlatformSettings.objects.update(signup_open=True)
    assert 'href="/signup?lang=ar"' in get("ar/signup") and "Start your trial now" in get("en/signup")
