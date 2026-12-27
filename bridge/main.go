// Qassa bridge: a small program on the shop's computer that lets the till's web page print on printers the browser cannot
// reach itself (network printers, and printers shared by the computer).
//
// It listens on this computer only, answers only the pages named in its settings, only with its key, and prints only on the
// printers named there. A page can never give it an address to send to.
package main

import (
	"crypto/rand"
	"crypto/subtle"
	"encoding/hex"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"log"
	"net"
	"net/http"
	"net/url"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"sync"
	"time"
)

const (
	version  = "1.0.0"
	address  = "127.0.0.1:17777"
	maxBytes = 4 << 20
)

// Config is the file bridge.json beside the program.
type Config struct {
	Key      string            `json:"key"`
	Origins  []string          `json:"origins"`  // the addresses of the dashboard: https://shop.example.com
	Printers map[string]string `json:"printers"` // name: tcp://192.168.1.50:9100, or a device or share: /dev/usb/lp0, \\localhost\Receipt
}

func (c Config) check() error {
	if len(c.Key) < 32 {
		return errors.New("the key must have at least 32 characters")
	}
	for _, o := range c.Origins {
		u, err := url.Parse(o)
		if err != nil || u.Host == "" || (u.Scheme != "https" && u.Scheme != "http") || u.Scheme+"://"+u.Host != o {
			return fmt.Errorf("origin %q must look like https://shop.example.com", o)
		}
	}
	for name, to := range c.Printers {
		if strings.HasPrefix(to, "tcp://") {
			if _, _, err := net.SplitHostPort(strings.TrimPrefix(to, "tcp://")); err != nil {
				return fmt.Errorf("printer %q: %v", name, err)
			}
		} else if to == "" {
			return fmt.Errorf("printer %q has no address", name)
		}
	}
	return nil
}

// load reads the settings, and writes a first file with a new key when there is none.
func load(path string) (Config, bool, error) {
	var c Config
	raw, err := os.ReadFile(path)
	if errors.Is(err, os.ErrNotExist) {
		b := make([]byte, 24)
		if _, err := rand.Read(b); err != nil {
			return c, false, err
		}
		c = Config{Key: hex.EncodeToString(b), Origins: []string{"https://shop.example.com"}, Printers: map[string]string{"receipt": "tcp://192.168.1.50:9100"}}
		out, _ := json.MarshalIndent(c, "", "  ")
		return c, true, os.WriteFile(path, append(out, '\n'), 0o600)
	}
	if err != nil {
		return c, false, err
	}
	if err := json.Unmarshal(raw, &c); err != nil {
		return c, false, err
	}
	return c, false, c.check()
}

type server struct {
	c     Config
	locks map[string]*sync.Mutex // two receipts must not mix on one printer
}

func newServer(c Config) *server {
	s := &server{c: c, locks: map[string]*sync.Mutex{}}
	for name := range c.Printers {
		s.locks[name] = &sync.Mutex{}
	}
	return s
}

func (s *server) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	// Another site may point its own name at this computer; only our two names are answered.
	host, _, err := net.SplitHostPort(r.Host)
	if err != nil || (host != "127.0.0.1" && host != "localhost") {
		http.Error(w, "host", http.StatusForbidden)
		return
	}
	origin := r.Header.Get("Origin")
	if !slices.Contains(s.c.Origins, origin) {
		http.Error(w, "origin", http.StatusForbidden)
		return
	}
	h := w.Header()
	h.Set("Access-Control-Allow-Origin", origin)
	h.Set("Vary", "Origin")
	h.Set("Cache-Control", "no-store")
	if r.Method == http.MethodOptions {
		h.Set("Access-Control-Allow-Methods", "GET, POST")
		h.Set("Access-Control-Allow-Headers", "Authorization, Content-Type")
		h.Set("Access-Control-Allow-Private-Network", "true")
		w.WriteHeader(http.StatusNoContent)
		return
	}
	if subtle.ConstantTimeCompare([]byte(r.Header.Get("Authorization")), []byte("Bearer "+s.c.Key)) != 1 {
		http.Error(w, "key", http.StatusUnauthorized)
		return
	}
	switch {
	case r.URL.Path == "/status" && r.Method == http.MethodGet:
		names := make([]string, 0, len(s.c.Printers))
		for n := range s.c.Printers {
			names = append(names, n)
		}
		slices.Sort(names)
		h.Set("Content-Type", "application/json")
		_ = json.NewEncoder(w).Encode(map[string]any{"version": version, "printers": names})
	case r.URL.Path == "/print" && r.Method == http.MethodPost:
		s.print(w, r)
	default:
		http.NotFound(w, r)
	}
}

func (s *server) print(w http.ResponseWriter, r *http.Request) {
	name := r.URL.Query().Get("printer")
	to, ok := s.c.Printers[name]
	if !ok {
		http.Error(w, "printer", http.StatusNotFound)
		return
	}
	data, err := io.ReadAll(http.MaxBytesReader(w, r.Body, maxBytes))
	if err != nil || len(data) == 0 {
		http.Error(w, "size", http.StatusRequestEntityTooLarge)
		return
	}
	s.locks[name].Lock()
	defer s.locks[name].Unlock()
	if err := send(to, data); err != nil {
		log.Printf("%s: %v", name, err)
		http.Error(w, "the printer did not take it", http.StatusBadGateway)
		return
	}
	w.WriteHeader(http.StatusNoContent)
}

func send(to string, data []byte) error {
	if at, ok := strings.CutPrefix(to, "tcp://"); ok {
		c, err := net.DialTimeout("tcp", at, 5*time.Second)
		if err != nil {
			return err
		}
		defer c.Close()
		_ = c.SetDeadline(time.Now().Add(15 * time.Second))
		_, err = c.Write(data)
		return err
	}
	f, err := os.OpenFile(to, os.O_WRONLY, 0) // never creates a file
	if err != nil {
		return err
	}
	_, err = f.Write(data)
	return errors.Join(err, f.Close())
}

func main() {
	exe, _ := os.Executable()
	path := flag.String("config", filepath.Join(filepath.Dir(exe), "bridge.json"), "settings file")
	flag.Parse()
	c, fresh, err := load(*path)
	if err != nil {
		log.Fatalf("%s: %v", *path, err)
	}
	if fresh {
		fmt.Printf("A settings file was made: %s\nWrite your dashboard's address and your printers in it, copy the key to the Devices page, and start this program again.\n", *path)
		return
	}
	s := &http.Server{Addr: address, Handler: newServer(c), ReadTimeout: 20 * time.Second, WriteTimeout: 30 * time.Second, IdleTimeout: time.Minute}
	log.Printf("Qassa bridge %s on %s, %d printers", version, address, len(c.Printers))
	log.Fatal(s.ListenAndServe())
}
