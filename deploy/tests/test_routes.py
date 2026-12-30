"""Route checks against a running web container (see run_routes.sh). Usage: test_routes.py <address> <port>"""
import http.client
import re
import sys
import time

ADDR, PORT = sys.argv[1], int(sys.argv[2])
PLATFORM, SALON = "platform.test", "my-salon.test"
failed = 0


def get(host, path):
    c = http.client.HTTPConnection(ADDR, PORT, timeout=5)
    c.request("GET", path, headers={"Host": host, "X-Forwarded-Proto": "https"})
    r = c.getresponse()
    return r.status, r.read().decode("utf-8", "replace"), {k.lower(): v for k, v in r.getheaders()}


def check(name, ok, got=""):
    global failed
    failed += not ok
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else f"  → {got}"))


for _ in range(40):
    try:
        if get(PLATFORM, "/api/up")[0] == 200:
            break
    except OSError:
        pass
    time.sleep(0.5)

is_blog = lambda b: "/blog/assets/blog." in b           # noqa: E731
is_react = lambda b: '<div id="root">' in b             # noqa: E731
is_flutter = lambda b: "flutter" in b.lower()           # noqa: E731

# --- blog on the platform address: full text in the HTML, one address per page, real 404s
for path, text in [("/blog", "مدونة KUW1"), ("/blog/en", "KUW1 blog"), ("/blog/sample-article", "رتّب بياناتك أولًا"),
                   ("/blog/en/sample-article", "Tidy your data first"), ("/blog/category/operations", "التشغيل اليومي")]:
    s, b, h = get(PLATFORM, path)
    check(f"{path} is a blog page", s == 200 and is_blog(b) and text in b and h["content-type"].startswith("text/html"), (s, b[:80]))
for path in ["/blog/no-such-article", "/blog/en/no-such-article", "/blog/category/nope", "/blog/x/y/z", "/blog/404.html", "/blog/images/none.png", "/blog/assets/none.js"]:
    s, b, _ = get(PLATFORM, path)
    check(f"{path} is a real 404", s == 404 and not is_react(b), (s, b[:80]))
check("the 404 page is the blog's own", is_blog(get(PLATFORM, "/blog/no-such-article")[1]))
for path, to in [("/blog/", "/blog"), ("/blog/en/", "/blog/en"), ("/blog/sample-article/", "/blog/sample-article"), ("/blog/sample-article/index.html", "/blog/sample-article"), ("/blog/index.html", "/blog")]:
    s, _, h = get(PLATFORM, path)
    check(f"{path} redirects to {to}", s == 301 and h.get("location") == to, (s, h.get("location")))
page = get(PLATFORM, "/blog/sample-article")[1]
for url in sorted(set(re.findall(r'(?:src|href)="(/(?:blog|_q)/[^"#?]+)"', page))):
    s, b, _ = get(PLATFORM, url)
    check(f"linked from the article: {url}", s == 200 and not is_react(b), s)
for path, kind in [("/blog/rss.xml", "<rss"), ("/blog/en/rss.xml", "<rss"), ("/sitemap-blog.xml", "<urlset")]:
    s, b, h = get(PLATFORM, path)
    check(f"{path} is XML", s == 200 and kind in b and "xml" in h["content-type"], (s, h["content-type"]))

# --- everything else on the platform address (all of it: deploy/test_nginx.py)
s, b, _ = get(PLATFORM, "/")
check("/ is the public site", s == 200 and not is_react(b) and 'action="/api/v1/public/leads"' in b, (s, b[:80]))
s, b, _ = get(PLATFORM, "/blogger")
check("/blogger is a real 404", s == 404 and not is_react(b), s)
for path in ["/login", "/platform/home", "/pay/abc"]:
    s, b, _ = get(PLATFORM, path)
    check(f"{path} is the React app", s == 200 and is_react(b), (s, b[:80]))
for host in (PLATFORM, SALON):
    for path in ["/api/v1/public/site", "/api/v1/public/leads"]:
        s, b, _ = get(host, path)
        check(f"{host}{path} reaches the backend", s == 200 and '"stub": true' in b and host in b, (s, b[:80]))
    for path in ["/privacy", "/delete-account"]:
        s, b, _ = get(host, path)
        check(f"{host}{path} is the policy page", s == 200 and "KUW1" in b and "Qassa" not in b and "contact" in b and not is_react(b), s)
    s, b, h = get(host, "/_q/sw.js")
    check(f"{host}/_q/sw.js works and skips the blog", s == 200 and h.get("service-worker-allowed") == "/" and "blog" in b, s)
    check(f"{host}/_q/icons/sprite.svg", get(host, "/_q/icons/sprite.svg")[0] == 200)
for path in ["/admin/login/", "/static/admin/x.css"]:
    s, b, _ = get(PLATFORM, path)
    check(f"{path} reaches the backend", s == 200 and '"stub": true' in b, (s, b[:80]))
check("www address has the blog", is_blog(get("www.platform.test", "/blog")[1]))

# --- salon addresses never show the blog
for path in ["/", "/blog", "/blog/en", "/blog/sample-article", "/sitemap-blog.xml", "/_q/blog/index.html", "/_q/blog/sample-article/index.html", "/_q/sitemap-blog.xml", "/_q/../blog-site/blog/index.html"]:
    s, b, _ = get(SALON, path)
    check(f"salon {path} is not the blog", not is_blog(b) and "<urlset" not in b, (s, b[:80]))
for path in ["/", "/blog"]:
    s, b, _ = get(SALON, path)
    check(f"salon {path} is the customer app", s == 200 and is_flutter(b), (s, b[:80]))
s, b, _ = get(SALON, "/dashboard/pos")
check("salon /dashboard is the React app", s == 200 and is_react(b), s)
s, b, _ = get(SALON, "/manifest.json")
check("salon manifest comes from the backend", s == 200 and "/api/v1/public/manifest" in b, (s, b[:80]))

print(f"\n{failed} failed" if failed else "\nall routes ok")
sys.exit(bool(failed))
