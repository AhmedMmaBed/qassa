"""Runs the real nginx.conf.template against the built frontend and a stand-in backend, and checks every kind of address:
public pages, live prices, 404s, the back-office, the API, and salons' own sites.

    cd frontend && npm run build && cd .. && python3 deploy/test_nginx.py     (needs an nginx binary)"""
import http.client
import http.server
import json
import pathlib
import re
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
DIST, SITE, PWA = ROOT / "frontend/dist", ROOT / "frontend/site-dist", ROOT / "deploy/pwa"
PLATFORM, SALON, SHOPS = "kuw1.com", "cut.kuw1.com", "shops.test"
EXPIRED = 2.2   # the test keeps live pieces for 1 s, and nginx counts whole seconds
NOINDEX = {"/ar/terms", "/en/terms", "/ar/trial-terms", "/en/trial-terms"}   # still under legal review
PAGES = ["/"] + ["/" + p.relative_to(SITE).with_suffix("").as_posix() for p in SITE.rglob("*.html") if p.stem not in ("index", "404")]


class Backend(http.server.BaseHTTPRequestHandler):
    down, price, seen = False, "15.000", []

    def do_GET(self):
        Backend.seen.append((self.path, dict(self.headers)))
        body, status = f"backend:{self.path}", 200
        if self.path.startswith("/api/v1/public/site/"):
            part = self.path.rsplit("/", 1)[1]
            body = {"prices": f"<p>PRICE {self.price}</p>", "plans": f"<p>PRICE {self.price}</p>", "from": f"{self.price} KWD", "trial": "30", "offers": ',"offers":[{"@type":"Offer","price":"%s"}]' % self.price,
                    "plans-text": f"- Basic: {self.price}"}.get(part, "")
            if Backend.down:
                body, status = "Traceback: secret", 500
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        if self.path.startswith("/_p/"):
            self.send_header("Cache-Control", "no-store")      # as the shops' service answers for a draft
        self.send_header("Content-Length", str(len(body.encode())))
        self.end_headers()
        self.wfile.write(body.encode())
    do_POST = do_GET

    def log_message(self, *a):
        pass


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class NginxTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = pathlib.Path(tempfile.mkdtemp())
        cls.tmp.chmod(0o755)
        cls.backend = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Backend)
        threading.Thread(target=cls.backend.serve_forever, daemon=True).start()
        cls.port = free_port()
        (cls.tmp / "cache").mkdir()
        (cls.tmp / "cache-shops").mkdir()
        (cls.tmp / "proxy.inc").write_text((ROOT / "deploy/proxy.inc").read_text().replace("backend:8000", f"127.0.0.1:{cls.backend.server_port}"))
        conf = (ROOT / "deploy/nginx.conf.template").read_text().replace("${PLATFORM_HOST}", f"{PLATFORM} www.{PLATFORM}").replace("${SHOP_DOMAIN}", SHOPS)
        for a, b in [("listen 80", f"listen 127.0.0.1:{cls.port}"), ("/etc/nginx/proxy.inc", f"{cls.tmp}/proxy.inc"), ("/var/cache/nginx/site", f"{cls.tmp}/cache"), ("/var/cache/nginx/shops", f"{cls.tmp}/cache-shops"), ("storefront:8000", f"127.0.0.1:{cls.backend.server_port}"), ("checkout:8000", f"127.0.0.1:{cls.backend.server_port}"),
                     ("/usr/share/nginx/html/admin", str(DIST)), ("/usr/share/nginx/html/site", str(SITE)), ("/usr/share/nginx/html/pwa", str(PWA)),
                     ("proxy_cache_valid 200 1m", "proxy_cache_valid 200 1s")]:
            assert a in conf, a
            conf = conf.replace(a, b)
        conf = conf.replace("/usr/share/nginx/html/blog-site", str(SITE.with_name("dist-blog")))   # once the blog is there
        (cls.tmp / "site.conf").write_text(conf)
        mime = next(p for p in ("/etc/nginx/mime.types", "/usr/local/nginx/conf/mime.types", "/opt/homebrew/etc/nginx/mime.types") if pathlib.Path(p).exists())
        (cls.tmp / "nginx.conf").write_text(
            f"worker_processes 1; pid {cls.tmp}/pid; error_log {cls.tmp}/error.log warn; daemon off; events {{}}\n"
            f"http {{ include {mime}; default_type application/octet-stream; sendfile on; access_log off; client_body_temp_path {cls.tmp}/b; proxy_temp_path {cls.tmp}/p;"
            f" fastcgi_temp_path {cls.tmp}/f; uwsgi_temp_path {cls.tmp}/u; scgi_temp_path {cls.tmp}/s; include {cls.tmp}/site.conf; }}\n")
        cls.nginx = subprocess.Popen([shutil.which("nginx") or "/usr/sbin/nginx", "-c", f"{cls.tmp}/nginx.conf", "-e", f"{cls.tmp}/error.log"])
        for _ in range(100):
            try:
                socket.create_connection(("127.0.0.1", cls.port), 0.1).close()
                return
            except OSError:
                time.sleep(0.05)
        raise RuntimeError((cls.tmp / "error.log").read_text())

    @classmethod
    def tearDownClass(cls):
        cls.nginx.terminate()
        cls.nginx.wait()
        cls.backend.shutdown()
        cls.backend.server_close()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def get(self, path, host=PLATFORM, method="GET", **headers):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.request(method, path, headers={"Host": host, **{k.replace("_", "-"): v for k, v in headers.items()}})
        r = c.getresponse()
        body = r.read().decode("utf-8", "replace")
        c.close()
        return r.status, {k.lower(): v for k, v in r.getheaders()}, body

    def assertApp(self, res):
        status, h, body = res
        self.assertEqual(status, 200)
        self.assertIn('<div id="root">', body)
        self.assertEqual((h.get("x-robots-tag"), h.get("x-qassa-shell")), ("noindex", "1"))
        self.assertEqual((h.get("x-frame-options"), h.get("x-content-type-options")), ("DENY", "nosniff"))

    # ---- public site ----
    def test_the_pixel_is_not_loaded_for_someone_signed_in(self):
        for path, status in (("/ar/pricing", 200), ("/en", 200), ("/no-such-page", 404), ("/blog", 200), ("/blog/en", 200), ("/blog/none", 404)):
            with self.subTest(path):
                code, _, out = self.get(path)
                self.assertEqual((code, out.count("fbevents.js"), out.count("facebook.com/tr?")), (status, 1, 1))
                code, _, signed_in = self.get(path, Cookie="sessionid=abc")
                self.assertEqual(code, status)
                for word in ("fbq", "facebook", "<!--#"):
                    self.assertNotIn(word, signed_in)
                self.assertIn("</html>", signed_in)
        for cookie in ("", "sessionid=abc"):
            self.assertNotIn("fbq", self.get("/login", Cookie=cookie)[2])

    def test_public_pages_are_complete_without_javascript(self):
        self.assertEqual(len(PAGES), 68)
        seen = {}
        for path in PAGES:
            with self.subTest(path):
                status, h, body = self.get(path)
                self.assertEqual(status, 200)
                self.assertNotIn("x-robots-tag", h)
                self.assertNotIn("x-qassa-shell", h)
                self.assertNotIn("<!--#", body)
                self.assertNotIn("[[live:", body)
                self.assertNotIn("an error occurred", body)
                self.assertEqual(len(re.findall(r"<h1[ >]", body)), 1)
                lang = "en" if path.startswith("/en") else "ar"
                self.assertIn(f'<html lang="{lang}"', body)
                self.assertIn(f'<link rel="canonical" href="https://kuw1.com{path}"/>', body)
                self.assertEqual('name="robots" content="noindex' in body, path in NOINDEX)
                if path in ("/", "/en", "/ar/pricing", "/en/pricing", "/barber-pos"):
                    self.assertIn("15.000", body)
                title, desc = re.search("<title>(.*?)</title>", body)[1], re.search('name="description" content="(.*?)"', body)[1]
                self.assertNotIn(title, seen)
                seen[title] = desc
                self.assertLessEqual(len(title), 65)
                self.assertTrue(70 <= len(desc) <= 175, len(desc))
                # hreflang goes both ways
                ar, en = (re.search(f'hrefLang="{x}" href="https://kuw1.com(.*?)"', body, re.I)[1] for x in ("ar", "en"))
                self.assertIn(path, (ar, en))
                self.assertIn(f'href="https://kuw1.com{path}"', self.get(en if path == ar else ar)[2])
        self.assertEqual(len(set(seen.values())), len(PAGES))

    def test_structured_data_is_valid_and_matches_the_page(self):
        import html
        for path in PAGES:
            with self.subTest(path):
                body = self.get(path)[2]
                raw = re.search(r'<script type="application/ld\+json">(.*?)</script>', body, re.S)[1]
                graph = {x["@type"]: x for x in json.loads(raw)["@graph"]}
                soon = path.endswith(("/products/stock", "/terms", "/trial-terms"))
                self.assertEqual("SoftwareApplication" in graph, not soon)   # what cannot be bought yet is not offered to search engines
                if not soon:
                    self.assertEqual(graph["SoftwareApplication"]["offers"][0]["price"], "15.000")
                self.assertNotIn("aggregateRating", raw)
                visible = html.unescape(re.sub(r"<script.*?</script>", "", body, flags=re.S))
                for q in graph.get("FAQPage", {}).get("mainEntity", []):
                    self.assertIn(f"<summary>{q['name']}</summary>", visible)
                    self.assertIn(q["acceptedAnswer"]["text"], visible)

    def test_internal_links_work(self):
        ok = set()
        for path in PAGES:
            for href in {h.split("?")[0] for h in re.findall(r'(?:href|src)="(/[^"#]*)', self.get(path)[2])} - ok:
                with self.subTest(f"{path} -> {href}"):
                    self.assertEqual(self.get(href)[0], 200)
                    ok.add(href)

    def test_prices_follow_the_platform_and_survive_an_outage(self):
        self.assertIn("PRICE 15.000", self.get("/")[2])
        try:
            Backend.price = "19.500"
            time.sleep(EXPIRED)
            self.get("/")
            self.assertIn("PRICE 19.500", self.get("/")[2])
            Backend.down = True
            time.sleep(EXPIRED)
            for _ in range(2):   # the last known price, never the error
                status, _, body = self.get("/")
                self.assertEqual(status, 200)
                self.assertIn("PRICE 19.500", body)
                self.assertNotIn("Traceback", body)
        finally:
            Backend.down, Backend.price = False, "15.000"
            time.sleep(EXPIRED)
            self.get("/")

    def test_a_long_cached_piece_arrives_whole_without_gzip(self):
        try:
            Backend.price = "9" * 9000
            time.sleep(EXPIRED)
            for _ in range(3):   # the first fills the cache, the next come from it; a broken page raises here
                body = self.get("/")[2]
            self.assertIn("PRICE " + Backend.price, body)
            self.assertIn("</html>", body)
        finally:
            Backend.price = "15.000"
            time.sleep(EXPIRED)
            self.get("/")

    def test_server_down_from_the_start_shows_the_fallback(self):
        try:
            Backend.down = True
            for f in (self.tmp / "cache").rglob("*"):
                if f.is_file():
                    f.unlink()
            _, _, body = self.get("/en/barber-pos")
            self.assertNotIn("Traceback", body)
            self.assertNotIn("Bad Gateway", body)
            self.assertIn("first 30 days", body)
        finally:
            Backend.down = False
            time.sleep(EXPIRED)

    def test_visitor_cookies_and_headers_do_not_reach_the_cached_pieces(self):
        Backend.seen.clear()
        time.sleep(EXPIRED)
        self.get("/en", Cookie="csrftoken=abc")
        calls = [h for p, h in Backend.seen if "/public/site/" in p]
        self.assertTrue(calls)
        self.assertTrue(all("Cookie" not in h for h in calls))

    def test_text_files(self):
        s, h, body = self.get("/robots.txt")
        self.assertEqual((s, h["content-type"]), (200, "text/plain"))
        self.assertIn("Sitemap: https://kuw1.com/sitemap.xml", body)
        self.assertNotIn("Disallow: /\n", body)
        s, h, index = self.get("/sitemap.xml")
        self.assertEqual((s, h["content-type"]), (200, "text/xml"))
        for m in re.findall("<loc>https://kuw1.com(.*?)</loc>", index):
            if m == "/sitemap-blog.xml":
                continue   # served by the blog, tested there
            s, _, urls = self.get(m)
            self.assertEqual(s, 200)
            locs = re.findall("<loc>https://kuw1.com(.*?)</loc>", urls)
            self.assertEqual(set(locs), {*PAGES, "/privacy", "/delete-account"} - NOINDEX)
            for u in locs:
                self.assertEqual(self.get(u)[0], 200, u)
        s, h, body = self.get("/llms.txt")
        self.assertEqual((s, h["content-type"]), (200, "text/plain"))
        self.assertIn("- Basic: 15.000", body)
        self.assertNotIn("<!--#", body)

    def test_short_addresses_go_to_the_page(self):
        for a, b in {"/ar": "/", "/pricing": "/ar/pricing", "/demo?utm_source=x": "/ar/demo?utm_source=x", "/solutions/retail": "/ar/solutions/retail", "/ar/barber-pos": "/barber-pos",
                     "/en/privacy": "/privacy", "/ar/blog": "/blog", "/en/blog": "/blog/en"}.items():
            with self.subTest(a):
                s, h, _ = self.get(a)
                self.assertEqual((s, h["location"]), (301, b))

    def test_site_files_are_kept_for_a_year(self):
        body = self.get("/")[2]
        for f in set(re.findall(r"/site/[\w.-]+", body)):
            s, h, _ = self.get(f)
            self.assertEqual((s, h["cache-control"]), (200, "public, max-age=31536000, immutable"), f)
        self.assertEqual(self.get("/site/nope.webp")[0], 404)

    def test_the_restaurant_page_leads_to_the_solutions(self):
        for lang in ("ar", "en"):
            s, h, _ = self.get(f"/{lang}/solutions/restaurants")
            self.assertEqual((s, h["location"]), (302, f"/{lang}/solutions"))

    def test_wrong_addresses_are_real_404s(self):
        for path in ["/nope", "/en/nope", "/wp-login.php", "/barber-pos.html", "/index.html", "/404.html", "/posx", "/a.png", "/ar/nope", "/solutions/nope/x", "/%D9%82%D8%B5%D8%A9"]:
            with self.subTest(path):
                status, _, body = self.get(path)
                self.assertEqual(status, 404)
                self.assertNotIn('<div id="root">', body)
        self.assertIn("الصفحة غير موجودة", self.get("/nope")[2])
        self.assertEqual(self.get("/_site/ar/prices")[::2], (204, ""))   # the pieces are not addresses of their own
        s, h, _ = self.get("/en/barber-pos/")
        self.assertEqual((s, h["location"]), (301, "/en/barber-pos"))
        self.assertNotIn("evil", self.get("/\\evil.com/")[1].get("location", ""))

    # ---- back-office and API on the platform address ----
    def test_every_app_route_opens_the_app(self):
        src = (ROOT / "frontend/src/App.tsx").read_text()
        routes = set(re.findall(r'<Route path="(/[^"]+)"', src)) | {"/login", "/signup", "/set-password", "/rate/abc", "/pay/D1-AB", "/dashboard", "/dashboard/pos", "/display"}
        self.assertGreater(len(routes), 35)
        for path in routes:
            with self.subTest(path):
                self.assertApp(self.get(path))
        self.assertApp(self.get("/set-password?uid=1&token=x"))

    def test_signed_in_home_is_the_app(self):
        self.assertApp(self.get("/", Cookie="sessionid=abc"))
        s, h, body = self.get("/", Cookie="csrftoken=abc")
        self.assertNotIn('<div id="root">', body)
        self.assertIn("Cookie", h["vary"])

    def test_api_and_admin_reach_the_backend(self):
        for path in ["/api/v1/platform/plans", "/admin/login/", "/admin/", "/static/admin/css/base.css"]:
            self.assertEqual(self.get(path)[2], f"backend:{path}")
        self.assertEqual(self.get("/api/v1/public/leads", method="POST")[2], "backend:/api/v1/public/leads")

    def test_app_files(self):
        index = (DIST / "index.html").read_text()
        for f in re.findall(r'(?:src|href)="(/_q/[^"]+)"', index) + ["/_q/apps/version.json", "/_q/fonts/alexandria-arabic.woff2", "/_q/brand/og-ar.png"]:
            self.assertEqual(self.get(f)[0], 200, f)
        s, h, _ = self.get("/_q/sw.js")
        self.assertEqual((s, h["service-worker-allowed"], h["cache-control"]), (200, "/", "no-cache"))
        self.assertEqual(self.get("/_q/assets/missing.js")[0], 404)

    def test_policy_pages(self):
        for host in (PLATFORM, SALON):
            for path, text in (("/privacy", "سياسة الخصوصية"), ("/delete-account", "حذف حسابك")):
                s, h, body = self.get(path, host)
                self.assertEqual((s, h["content-type"]), (200, "text/html"))
                self.assertIn(text, body)
                self.assertNotIn("x-qassa-shell", h)

    # ---- salons' own sites ----
    def test_salon_sites_are_unchanged(self):
        pwa = (PWA / "index.html").read_text()
        for path in ["/", "/book", "/barber-pos", "/en", "/login", "/anything/else"]:
            s, h, body = self.get(path, SALON)
            self.assertEqual((s, body), (200, pwa), path)
            self.assertNotIn("x-robots-tag", h)
        for path in ["/dashboard", "/dashboard/pos", "/dashboard/login"]:
            self.assertApp(self.get(path, SALON))
        self.assertEqual(self.get("/manifest.json", SALON)[2], "backend:/api/v1/public/manifest")
        self.assertEqual(self.get("/api/v1/public/salon", SALON)[2], "backend:/api/v1/public/salon")
        self.assertEqual(self.get("/main.dart.js", SALON)[0], 200)
        self.assertEqual(self.get("/_q/sw.js", SALON)[0], 200)

    # ---- online shops, on their own domain ----
    def test_a_shop_address_leads_to_the_shops_and_nowhere_else(self):
        for host in (f"noor.{SHOPS}", SHOPS):
            for path in ["/x1", "/dashboard", "/dashboard/pos", "/login", "/api/v1/auth/me", "/admin/", "/_q/sw.js", "/manifest.json", "/main.dart.js", "/privacy"]:
                with self.subTest(host + path):
                    s, h, body = self.get(path, host)
                    self.assertEqual((s, body), (200, f"backend:{path}"))      # answered by the shops' service, not by a file of the back-office
                    self.assertNotIn("x-qassa-shell", h)
        self.assertEqual(self.get("/x1", f"noor.{SHOPS}", method="POST")[0], 403)

    def test_shop_pages_are_kept_apart_and_cookies_dropped(self):
        noor, other = f"noor.{SHOPS}", f"other.{SHOPS}"
        Backend.seen.clear()
        for path in ("/p/7", "/p/7?utm=1", "/p/7?utm=2"):
            self.get(path, noor, Cookie="sessionid=abc")
        self.assertEqual(len(Backend.seen), 1)       # one page, whatever is added to its address
        self.assertNotIn("Cookie", Backend.seen[0][1])
        self.get("/p/7", other)
        self.get("/products?page=2", noor)
        self.get("/search?q=a", noor)
        self.get("/search?q=b", noor)
        self.assertEqual(len(Backend.seen), 5)
        self.assertEqual(Backend.seen[1][1]["Host"], other)

    def test_a_draft_is_never_kept_and_orders_nothing(self):
        noor = f"noor.{SHOPS}"
        Backend.seen.clear()
        for _ in range(3):
            self.assertEqual(self.get("/_p/0b0e/?n=1", noor)[0], 200)
        self.assertEqual(len(Backend.seen), 3)
        self.assertEqual(self.get("/_p/0b0e/cart", noor, method="POST")[0], 403)

    def test_the_cart_and_the_checkout_are_a_service_of_their_own(self):
        noor = f"noor.{SHOPS}"
        for path in ("/cart", "/en/cart", "/cart/abc.css", "/checkout", "/en/checkout", "/o/Tok_en-1", "/en/o/Tok_en-1", "/quote", "/en/quote", "/trade", "/trade/Tok_en-1", "/en/trade"):
            with self.subTest(path):
                Backend.seen.clear()
                for method in ("GET", "GET", "POST"):
                    self.assertEqual(self.get(path, noor, method=method, Cookie="cart=1-2", X_Forwarded_For="5.5.5.5")[0], 200)
                self.assertEqual(len(Backend.seen), 3)       # never kept
                self.assertEqual((Backend.seen[0][1]["Cookie"], Backend.seen[0][1]["X-Forwarded-For"]), ("cart=1-2", "5.5.5.5, 127.0.0.1"))
                self.assertEqual(self.get(path, noor, method="DELETE")[0], 403)
        for path in ("/cartoon", "/order", "/p/1", "/en/checkouts", "/compare/1-2", "/quotes", "/trader"):
            self.assertEqual(self.get(path, noor, method="POST")[0], 403, path)


if __name__ == "__main__":
    unittest.main()
