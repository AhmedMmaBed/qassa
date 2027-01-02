"""A theme can be written by a stranger. Each case here is a way of stopping the server, reading what is not the theme's, or running a script in a
shopper's browser. The first group did stop the library when it was used with its own filters and limits (docs/ecommerce/THEME_ENGINE.md)."""
import inspect
import random
import time
from decimal import Decimal

import pytest
from markupsafe import Markup

from apps.themes.services.engine import FILTERS, TAGS, Theme, ThemeError, csp, plain


def show(source, data=None, **files):
    return Theme({"page": source, **files}).render("page", data or {})


BIG = "x" * 3000
STOPS = {
    "numbers squared again and again": "{% assign a = 9999999999 %}" + "{% assign a = a | times: a %}" * 30,
    "replace makes a text a thousand times longer, twice": f"{{% assign a = '{BIG}' %}}{{% assign b = a | replace: 'x', a | replace: 'x', a %}}",
    "append in a long chain": f"{{% assign a = '{BIG}' %}}{{% assign b = a " + "| append: a " * 200 + "%}",
    "append in a very long chain": "{{ 'a' " + "| append: 'a' " * 5000 + "}}",
    "text doubled": "{% assign a = 'xxxxxxxxxx' %}" + "{% assign a = a | append: a %}" * 40,
    "split and join in a loop": "{% assign a = '" + "x," * 900 + "' %}{% for i in (1..9000) %}{{ a | split: ',' | join: ',' | size }}{% endfor %}",
    "sort in a loop": "{% assign a = '" + "b,a," * 400 + "' | split: ',' %}{% for i in (1..9000) %}{% assign b = a | sort %}{% endfor %}",
    "lists doubled": "{% assign a = 'a,b,c' | split: ',' %}" + "{% assign a = a | concat: a %}" * 40,
    "a loop without end": "{% for i in (1..100000000) %}x{% endfor %}",
    "loops in loops": "{% for i in (1..5000) %}{% for j in (1..5000) %}x{% endfor %}{% endfor %}",
    "a deep template": "{% if true %}" * 5000 + "{% endif %}" * 5000,
    "a file that shows itself": "{% render 'page' %}",
    "a very long page": f"{{% for i in (1..9000) %}}{BIG}{{% endfor %}}",
    "division by zero": "{{ 1 | divided_by: 0 }}",
}


@pytest.mark.parametrize("name", STOPS)
def test_an_attack_on_the_server_ends_quickly_with_a_theme_error(name):
    began = time.perf_counter()
    with pytest.raises(ThemeError):
        show(STOPS[name])
    assert time.perf_counter() - began < 2


def test_a_huge_range_is_not_a_list():
    assert show("[{{ (1..1000000000) | join: 'x' }}{{ (1..1000000000) | reverse | first }}]") == "[]"


def test_the_clock_stops_what_no_other_limit_does(monkeypatch):
    monkeypatch.setitem(FILTERS, "wait", lambda v: time.sleep(5))
    began = time.perf_counter()
    with pytest.raises(ThemeError, match="too long"):
        Theme({"page": "{{ 1 | wait }}"}).render("page", {}, seconds=.2)
    assert time.perf_counter() - began < 1


def test_a_file_that_is_too_long_is_refused():
    with pytest.raises(ThemeError):
        show("x" * 100_001)


def test_a_theme_gets_plain_values_only():
    class Thing:
        secret = "s"
    for bad in (Thing(), {"a": [Thing()]}, lambda: 1, b"x", {1, 2}):
        with pytest.raises(TypeError):
            plain(bad)
    assert show("[{{ a.__class__ }}{{ a.items }}{{ self.page }}{{ b.__len__ }}]", {"a": {"x": 1}, "b": "t"}) == "[]"


def test_the_librarys_own_filters_and_tags_are_not_there():
    for name in ("safe", "strip_html", "date", "escapejs", "base64_decode", "url_decode", "script_tag", "json"):
        with pytest.raises(ThemeError):
            show(f"{{{{ 'a' | {name} }}}}")
    assert "include" not in TAGS
    with pytest.raises(ThemeError):
        show("{% include 'x' %}", x="hi")


@pytest.mark.parametrize("chain", ["", "| newline_to_br", "| escape", "| append: ''", "| split: ',' | join: ','", "| replace: 'q', 'z'", "| truncate: 500", "| slice: 0, 500",
                                   "| escape | append: ''", "| default: 1"])
@pytest.mark.parametrize("value", ["<b>bold</b><script>alert(1)</script>", Markup("<b>marked safe</b>")])
def test_what_a_shopper_or_a_shop_wrote_is_never_html(value, chain):
    out = show(f"<p>{{% capture c %}}{{{{ v {chain} }}}}{{% endcapture %}}{{{{ c }}}}</p>", {"v": value})
    assert "<b>" not in out and "<script" not in out and "bold" in out + "bold"


HOSTILE = ["<script>alert(1)</script>", "<img src=x onerror=alert(1)>", "<a href='javascript:alert(1)'>x</a>", "<a href=' java\nscript:alert(1)'>x</a>",
           "<iframe src=https://evil.example></iframe>", "<meta http-equiv=refresh content='0;url=https://evil.example'>", "<base href=https://evil.example>",
           "<form action=https://evil.example><input name=card></form>", "<form action=//evil.example></form>", "<form action='/\\evil.example'></form>",
           "<button formaction=https://evil.example>x</button>", "<img src=https://evil.example/seen.gif>", "<img src=//evil.example/seen.gif>",
           "<svg onload=alert(1)><script>alert(1)</script></svg>", "<style>@import 'https://evil.example'</style>", "<link rel=stylesheet href=https://evil.example>",
           "<object data=https://evil.example></object>", "<{{ 'scr' }}ipt>alert(1)</script>", "<math><mtext><table><mglyph><style><img src=x onerror=alert(1)>",
           "<div onclick=alert(1)>x</div>", "<a href='{{ link }}'>x</a>"]


@pytest.mark.parametrize("html", HOSTILE)
def test_what_a_theme_may_not_put_in_a_page(html):
    out = show(html, {"link": "javascript:alert(1)"}).lower()
    for bad in ("<script", "onerror", "onload", "onclick", "javascript:", "evil.example", "<iframe", "<meta", "<base", "<svg", "<style", "<link", "<object", "formaction"):
        assert bad not in out, out


def test_an_honest_section_comes_out_as_written():
    out = show("""<section class="grid" style="--gap: 8px" dir="rtl"><kw-slider data-seconds="4">{% for p in products %}<a href="{{ p.url }}"><img src="{{ p.image }}" alt="{{ p.name }}"
 loading="lazy">{{ p.name }} <bdi></bdi><b>{{ p.price | money }}</b></a>{% endfor %}</kw-slider><form action="/cart/add" method="post"><input type="hidden" name="id" value="7"></form>
{% render 'foot', year: 2027 %}</section>""", {"products": [{"url": "/p/a", "image": "/m/a.webp", "name": 'قميص "كلاسيك" & <جديد>', "price": Decimal("1250.5")}]}, foot="<p>{{ year }}</p>")
    for part in ('<kw-slider data-seconds="4">', 'style="--gap: 8px"', 'dir="rtl"', "1,250.500", '<img src="/m/a.webp"', "&lt;جديد&gt;", '<form action="/cart/add" method="post">',
                 '<input type="hidden" name="id" value="7">', "<p>2027</p>"):
        assert part in out, out


@pytest.mark.parametrize("source,result", [
    ("{{ 0.1 | plus: 0.2 }}", "0.3"), ("{{ 10 | divided_by: 4 }}", "2.5"), ("{{ '3' | times: 1.255 | money }}", "3.765"), ("{{ 1.0005 | money }}", "1.001"),
    ("{{ 100 | times: 10 }}", "1000"), ("{{ 'abc' | plus: 1 }}", "1"), ("{{ rows | map: 'n' | join: '-' }}", "3-1-2"), ("{{ rows | sort: 'n' | map: 'n' | join: '-' }}", "1-2-3"),
    ("{{ rows | where: 'on' | size }}", "2"), ("{{ nothing | default: 'x' }}", "x"), ("{{ 'مرحبا بكم' | truncate: 6 }}", "مرحبا…"), ("{{ 'a b' | url_encode }}", "a%20b"),
    ("{{ rows | last | size }}", "2"), ("{{ -7 | modulo: 5 }}", "-2"), ("{{ 2.5 | round }}", "3")])
def test_filters(source, result):
    assert show(source, {"rows": [{"n": 3, "on": True}, {"n": 1, "on": False}, {"n": 2, "on": True}]}) == result


def test_random_templates_end_in_a_page_or_a_theme_error():
    """Every filter with every kind of value, in chains and loops, from a fixed seed."""
    rnd = random.Random(20261230)
    values = ["a", "n", "neg", "none", "rows", "empty", "words", "''", "'x'", "99999999999", "-1", "0", "0.0000001", "(1..50)", "a.b.c", "rows[0]", "true"]
    data = {"a": "نص " * 50, "n": Decimal("12.345"), "neg": -5, "none": None, "rows": [{"n": i, "x": [i] * 5} for i in range(30)], "empty": [], "words": "a,b," * 200}
    takes = {n: (sum(p.default is p.empty for p in ps) - 1, len(ps) - 1) for n, ps in ((n, list(inspect.signature(f).parameters.values())) for n, f in FILTERS.items())}
    pages = 0

    def step(name):
        args = ", ".join(rnd.choice(values) for _ in range(rnd.randint(*takes[name])))
        return f" | {name}" + (f": {args}" if args else "")

    def chain():
        return rnd.choice(values) + "".join(step(rnd.choice(list(FILTERS))) for _ in range(rnd.randint(1, 6)))
    for _ in range(500):
        source = (f"{{% assign v = {chain()} %}}{{% for i in (1..{rnd.choice([3, 200, 9000])}) %}}{{% assign v = v{step(rnd.choice(list(FILTERS)))} %}}{{% endfor %}}"
                  f"{{{{ v }}}}{{{{ {chain()} }}}}")
        began = time.perf_counter()
        try:
            out = show(source, data)
            pages += 1
            assert "<script" not in out
        except ThemeError:
            pass
        assert time.perf_counter() - began < 2, source
    assert pages > 150      # otherwise nothing was tried


def test_the_browsers_rules():
    rule = csp("https://shop.example")
    assert "script-src https://shop.example/_s/;" in rule and "'unsafe-inline'" not in rule.replace("style-src-attr 'unsafe-inline'", "") and "default-src 'none'" in rule
    for bad in ("https://shop.example; script-src *", "https://a b", "javascript:"):
        with pytest.raises(ValueError):
            csp(bad)
