package main

import (
	"bytes"
	"io"
	"net"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

const key = "0123456789abcdef0123456789abcdef"
const page = "https://shop.example.com"

func ask(s *server, method, path string, body []byte, change func(*http.Request)) *httptest.ResponseRecorder {
	r := httptest.NewRequest(method, "http://127.0.0.1:17777"+path, bytes.NewReader(body))
	r.Header.Set("Origin", page)
	r.Header.Set("Authorization", "Bearer "+key)
	if change != nil {
		change(r)
	}
	w := httptest.NewRecorder()
	s.ServeHTTP(w, r)
	return w
}

func TestOnlyTheShopsPageWithItsKey(t *testing.T) {
	s := newServer(Config{Key: key, Origins: []string{page}, Printers: map[string]string{"receipt": "tcp://127.0.0.1:1"}})
	for name, c := range map[string]struct {
		change func(*http.Request)
		want   int
	}{
		"right":         {nil, 200},
		"other site":    {func(r *http.Request) { r.Header.Set("Origin", "https://evil.example") }, 403},
		"no origin":     {func(r *http.Request) { r.Header.Del("Origin") }, 403},
		"other name":    {func(r *http.Request) { r.Host = "evil.example:17777" }, 403},
		"no key":        {func(r *http.Request) { r.Header.Del("Authorization") }, 401},
		"wrong key":     {func(r *http.Request) { r.Header.Set("Authorization", "Bearer x") }, 401},
		"localhost too": {func(r *http.Request) { r.Host = "localhost:17777" }, 200},
	} {
		if got := ask(s, "GET", "/status", nil, c.change).Code; got != c.want {
			t.Errorf("%s: %d, want %d", name, got, c.want)
		}
	}
	w := ask(s, "OPTIONS", "/print", nil, func(r *http.Request) { r.Header.Del("Authorization") })
	if w.Code != 204 || w.Header().Get("Access-Control-Allow-Origin") != page || w.Header().Get("Access-Control-Allow-Private-Network") != "true" {
		t.Errorf("preflight: %d %v", w.Code, w.Header())
	}
}

func TestPrints(t *testing.T) {
	l, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	defer l.Close()
	got := make(chan []byte, 1)
	go func() {
		c, err := l.Accept()
		if err != nil {
			return
		}
		b, _ := io.ReadAll(c)
		got <- b
	}()
	dev := filepath.Join(t.TempDir(), "lp0")
	if err := os.WriteFile(dev, nil, 0o600); err != nil {
		t.Fatal(err)
	}
	s := newServer(Config{Key: key, Origins: []string{page}, Printers: map[string]string{"net": "tcp://" + l.Addr().String(), "dev": dev, "gone": dev + ".none"}})
	job := []byte{0x1b, '@', 0, 0xff}
	if w := ask(s, "POST", "/print?printer=net", job, nil); w.Code != 204 {
		t.Fatalf("net: %d %s", w.Code, w.Body)
	}
	if b := <-got; !bytes.Equal(b, job) {
		t.Errorf("the printer got %v", b)
	}
	if w := ask(s, "POST", "/print?printer=dev", job, nil); w.Code != 204 {
		t.Errorf("dev: %d", w.Code)
	}
	if b, _ := os.ReadFile(dev); !bytes.Equal(b, job) {
		t.Errorf("the device got %v", b)
	}
	if w := ask(s, "POST", "/print?printer=gone", job, nil); w.Code != 502 {
		t.Errorf("gone: %d", w.Code)
	}
	if _, err := os.Stat(dev + ".none"); err == nil {
		t.Error("it made a file")
	}
	for _, p := range []string{"", "tcp://10.0.0.1:22", "../lp0"} {
		if w := ask(s, "POST", "/print?printer="+p, job, nil); w.Code != 404 {
			t.Errorf("%q: %d", p, w.Code)
		}
	}
	if w := ask(s, "POST", "/print?printer=dev", make([]byte, maxBytes+1), nil); w.Code != 413 {
		t.Errorf("too large: %d", w.Code)
	}
}

func TestSettings(t *testing.T) {
	path := filepath.Join(t.TempDir(), "bridge.json")
	c, fresh, err := load(path)
	if err != nil || !fresh || len(c.Key) != 48 {
		t.Fatal(c, fresh, err)
	}
	if again, fresh, err := load(path); err != nil || fresh || again.Key != c.Key {
		t.Fatal(again, fresh, err)
	}
	for _, bad := range []Config{{Key: "short"}, {Key: key, Origins: []string{"*"}}, {Key: key, Origins: []string{page + "/"}}, {Key: key, Printers: map[string]string{"a": "tcp://host"}}} {
		if bad.check() == nil {
			t.Errorf("accepted %s", strings.TrimSpace(bad.Key))
		}
	}
}
