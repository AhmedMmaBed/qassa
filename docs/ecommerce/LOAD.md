# Can the shops slow the tills down?

Measured 2026-12-31 with `loadtest/`: 100 made-up companies, 812 people at work, everything on one machine with 4 processors: 3 for the servers and 1 for the simulated people and shoppers. Shoppers ask for a trial page made by the theme engine from real products. The machine is not production, so compare the rows with each other and not with a clock.

"Checkout" is one sale at the till during normal hours. The middle value is what half of the sales stay under; "slowest 5%" is where the slowest twentieth begins.

| Run | Shop pages asked | Kept by nginx | Processor limit | Checkout, middle | Checkout, slowest 5% | Shop pages refused or failed |
|---|---|---|---|---|---|---|
| s-base1 | none | | | 238 ms | 605 ms | |
| s-base2 | none | | | 261 ms | 1207 ms | |
| s-shared60 | 60/s | no | none | **6192 ms** | 9772 ms | 0 |
| s-cached60 | 60/s | yes | 1 processor | 256 ms | 1925 ms | 0 |
| s-shared200 | 200/s | no | none | **11690 ms** | 16218 ms | 68% |
| s-boxed200 | 200/s | no | 1 processor | **5672 ms** | 8090 ms | 93% |
| s-half200 | 200/s | no | half, last in the queue, at most 300 visits at once | 382 ms | 3045 ms | 89% |
| **s-halfcached60** | 60/s | yes | half, last in the queue, at most 300 visits at once | **223 ms** | 800 ms | 0 |

In every run the books were right, no request of a till failed, and no company could open another's data.

## What was decided
- The shops are a process of their own with `cpus: 0.5` and `cpu_shares: 128`, and nginx keeps a page for a minute and refuses visits beyond 300 at once. That is the last row: no slower than with no shops at all.
- One whole processor was not enough, because a shop page also makes work for the database that the tills use.

## What this does not show
- The two runs without shops differ twofold in the slowest 5%, so differences of that size mean nothing here. Each setting was run once.
- With 200 different pages a second and nothing kept, tills stay usable (0.4 s) but their slowest sales reach 3 s, and most visitors are turned away. A shop with a big campaign needs more processors or a machine of its own.
- With the cache on, a page that nginx did not have yet took up to about 2 to 3 s (slowest 5% of pages: 1.9 s) on half a processor.
- The page measured was the trial page of `loadtest/storefront.py`. The real shop pages also read categories and prices and were not put under this load.

To repeat: `loadtest/storefront.sh` and `loadtest/run.sh`, with `SHARES=128 MOST=300`.
