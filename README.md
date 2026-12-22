# PHP 8.6.1: NTS vs ZTS

Does `sleep(2)` count toward a one-second PHP execution limit? And how much does enabling thread safety cost when the PHP workers don't use threads?

## Try the timeout in Docker

```sh
code='set_time_limit(1); sleep(2); echo "done\n";'
docker run --rm php:8.6.1-nts php -n -r "$code"
docker run --rm php:8.6.1-cli php -n -r "$code"
```

On Linux x86-64 the first printed `done`. The second exited with code 255 and a maximum execution time error. These images differ in more than one build option. A third local build isolates the timer setting:

| PHP 8.6.1 CLI build | Zend Max Execution Timers | Three trials each |
|---|---|---|
| NTS | off | `done` |
| ZTS | on by default here | timeout |
| NTS with `--enable-zend-max-execution-timers` | on | timeout |

Check `php -i | grep 'Zend Max Execution Timers'`. On this host the default NTS build measures process CPU time; the Zend timer measures elapsed time. The script explicitly sets a limit. Other operating systems, builds and blocking calls may behave differently.

[Local trials](results/timeouts.jsonl) · [Docker trials](results/docker.jsonl) · [PHP build defaults](https://github.com/php/php-src/blob/php-8.6.1/Zend/Zend.m4#L465-L483)

## Symfony JSON benchmark

6,344,914 validated responses. Each cell is the median of ten paired changes from NTS to ZTS on the same server.

| Server | Responses | Throughput | p95 latency | p99 latency | NTS throughput wins |
|---|---:|---:|---:|---:|---:|
| PHP-FPM | 3,981,084 | −5.6% | +7.8% | +11.4% | 10/10 |
| RoadRunner 3.5.0 | 2,363,830 | −3.6% | +11.1% | +11.6% | 7/10 |

Individual throughput changes ranged from −30.6% to −3.5% on FPM and −29.5% to +22.2% on RoadRunner. These are ten comparisons per server on a laptop with variable clocks and background load. The request count is not the number of independent observations.

[All 40 runs](results/short.jsonl) · [Summary CSV](results/short.csv) · [Endpoint](app.php) · [Load generator](load.cpp)

### Check the numbers without running a server

```sh
check=$(mktemp -d)
cp results/short.jsonl "$check/"
python3 report.py "$check/short.jsonl"
diff -u results/short.csv "$check/short.csv"
```

`matrix.py` resumes from an existing `short.jsonl` in the project root. Move that file aside before starting a new measurement.

### Reproduce locally

Use a regular Linux x86-64 user in a short directory path without spaces. Dependencies: GCC and G++ with C++20 support, make, autoconf, libtool, pkg-config, curl, tar, xz, taskset, Python 3 with SQLite, Composer 2 with PHP 8.5+, and development headers for libxml2, Oniguruma, SQLite and libcurl. Builds stay under `build/`. The two PHP builds run concurrently with six jobs each; set `JOBS` to reduce this.

```sh
composer install --no-plugins --no-scripts -o
bash build.sh
bash build.sh control
python3 timeout.py
python3 timeout.py php:8.6.1-nts php:8.6.1-cli
```

For HTTP, check `lscpu -e=CPU,CORE` first. Adapt the logical CPU IDs in `matrix.py` and the `CPUS` setting in `run.py` if necessary. Here client CPUs 2,4 and server CPUs 6,8,10,12 are on six different physical cores.

```sh
bash servers.sh
bash sqlite.sh
g++ -std=c++20 -O3 -pthread load.cpp -lcurl -o build/load
python3 matrix.py --short
python3 report.py short.jsonl
```

The focused run takes about nine minutes with a 765-second safety cutoff. Both builds load SQLite, but `/feed` makes no queries. `--smoke` is a short setup check across other workloads. `--full` selects an optional 12-hour sweep; the article uses only `--short`.

### Method

* AMD Ryzen 7 8845HS, Linux x86-64, GCC 16.2.1, `-O2 -g0`. Same PHP source archive and configure arguments except for the ZTS flag. Configure can select other defaults as a consequence. OPcache enabled, JIT disabled.
* Symfony HttpKernel and Routing 8.2.2 generate 50 records per response. Four PHP workers and 16 closed-loop clients. Every fresh server warms for three seconds, then serves ten seconds of measured traffic. The client checks every body byte for byte. Five pairs per server start with NTS and five with ZTS.
* FPM uses FastCGI over a new Unix socket per request. RoadRunner uses HTTP keep-alive, PSR-7 and a pipe relay. Compare builds within a server only. The clients issue the next request when the previous one finishes, so latency under fixed arrival rates may differ.
* `_nts` and `_zts` are separate medians. `_pct` is the median of `100 × (ZTS / NTS − 1)` computed within each pair. `_lo` and `_hi` are the second and ninth sorted changes, a sign interval for the median with nominal 97.85% coverage for independent, continuous observations. Correlation and background load limit that interpretation.
* Latencies are nearest-rank client times in microseconds. CPU is process-group CPU time per response, including server overhead. RSS sums process snapshots and can double-count shared pages.
