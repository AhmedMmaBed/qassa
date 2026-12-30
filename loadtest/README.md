# Load test: 150 invented companies, played by bots

Everything here runs against an **isolated copy on one machine**. The copy lives in a network namespace that has nothing but loopback: no request can reach
kuw1.com, test.kuw1.com, WhatsApp, a payment gateway or any other address, whatever the code asks for. `run.py` and `seed.py` refuse to work anywhere else.
Results: [docs/performance](../docs/performance/).

| file | what it does |
|---|---|
| `stack.sh` | PostgreSQL 16, Redis, gunicorn and nginx with production's settings, the Celery worker; `up`, `down`, `blank`, `seed`, `save`, `restore`, `wipe` |
| `world.py` | the companies as plain data, always the same ones (fixed seed); each one's address starts with `lt-` and its name with «شركة اختبار» |
| `seed.py` | writes them through the application's own services: branches, tills, people by role, products, stock, customers, suppliers, a month of sales |
| `bots.py` | the people: cashier, salon reception, storekeeper, branch manager, accountant, owner, online visitor, and one owner who tries other companies' doors |
| `run.py` | the scenarios: `prepare`, `day`, `rise`, `steady` |
| `monitor.py` | processor, memory, connections, locks, Redis, queues every 3 seconds |
| `check.py` | after every run: books balance, stock agrees with its moves, each sale once, drawers agree, nothing points at another company |
| `plant.sh` | plants faults and shows that `check.py` sees them |
| `summary.py` | a run's figures as a page |

```sh
apt-get install -y nginx-light postgresql-16 redis-server
python3 -m venv /tmp/lt/venv && /tmp/lt/venv/bin/pip install -r backend/requirements.txt -r loadtest/requirements.txt
loadtest/stack.sh up && loadtest/stack.sh blank && loadtest/stack.sh seed && loadtest/stack.sh restart-app
FRESH=0 loadtest/run.sh prepare prepare && loadtest/stack.sh save     # tills' devices and managers' cards, through the API; then the starting point is kept
loadtest/run.sh rise-1 rise                                           # every run starts from that same point
loadtest/run.sh day-1 day
loadtest/run.sh steady-1 steady --minutes 60
/tmp/lt/venv/bin/python loadtest/summary.py /tmp/lt/run/runs/rise-1
loadtest/plant.sh /tmp/lt/run/runs/steady-1
```

`APP_DIR=/another/checkout` measures other code with the same bots (`stack.sh restart`, then `run.sh`, both with it).
`SERVER_CPUS=0-1`, `WORKERS=5`, `PG_EXTRA="-c shared_buffers=1GB"` try another size of server. The bots and the monitor have a core of their own (`BOT_CPUS`).
Passwords and keys are made at random on first use and stay in `$LT_DIR/secrets` (never in the repository).

**Removing it.** The companies exist only in the copy: `loadtest/stack.sh wipe` deletes the whole of it.

**Addresses.** Sign-in is limited to ten tries a minute from one address, and all bots sit on one machine. The bots take the place of the outer proxy and name an
invented address for each branch, as real branches would have; no limit was raised. Behind the real proxy this has no effect: there an outsider cannot name an address.
