\# DeskForecast Performance Metrics



\## Test environment

\- Date: 12/3/2026

\- Computer: Intel(R) Core(TM) i5-10210U CPU @ 1.60GHz (2.11 GHz), 8.00 GB (7.77 GB usable) RAM

\- Operating system: Windows 11 Enterprise Version 26H2

\- Python: Python 3.12.10

\- Server: Flask built-in development server (not a production server)

\- Database: SQLite



| Action | Simultaneous users | Requests | Succeeded | Failed | Avg (ms) | 95th pct (ms) | Max (ms) | Requests/sec |

|---|---|---|---|---|---|---|---|---|

| Submit ticket (POST) | 1 | 10 | 10 | 0 | 174 | 200 | 202 | 5.7 |

| Submit ticket (POST) | 5 | 50 | 50 | 0 | 266 | 319 | 355 | 17.7 |

| Submit ticket (POST) | 10 | 100 | 100 | 0 | 455 | 611 | 671 | 21.3 |

| Submit ticket (POST) | 25 | 250 | 250 | 0 | 1082 | 1313 | 1476 | 22.2 |

| Submit ticket (POST) | 50 | 500 | 500 | 0 | 2338 | 2650 | 2990 | 20.5 |

| List tickets (GET) | 1 | 10 | 10 | 0 | 173 | 233 | 280 | 5.8 |

| List tickets (GET) | 5 | 50 | 50 | 0 | 281 | 439 | 480 | 17.3 |

| List tickets (GET) | 10 | 100 | 100 | 0 | 617 | 956 | 1028 | 15.8 |

| List tickets (GET) | 25 | 250 | 250 | 0 | 1978 | 2151 | 2891 | 12.4 |

| List tickets (GET) | 50 | 500 | 500 | 0 | 3994 | 5004 | 6091 | 12.3 |



No failed requests.



\## Findings

\- All 1,820 requests succeeded, including 500 ticket submissions from

&#x20; 50 simultaneous users. SQLite's write-locking limit (identified as a

&#x20; risk in our Unit 1 pitch) was not reached on this machine: the slowest

&#x20; submission took 2.99s, under SQLite's default 5s lock-wait timeout.

&#x20; Slower hardware or heavier load could exceed that limit, so PostgreSQL

&#x20; remains our planned upgrade.

\- Ticket submission throughput levels off at about 20-22 requests/second

&#x20; from 10 users upward, while average response time grows from 455 ms

&#x20; (10 users) to 2,338 ms (50 users): requests queue once the server is

&#x20; saturated. API requests check the password (with deliberately slow

&#x20; hashing) on every call, which likely sets this ceiling.

\- Listing tickets slowed more than submitting under load (3,994 ms

&#x20; average at 50 users vs. 2,338 ms). The list endpoint returns all of a

&#x20; user's tickets with no pagination, and the test account held about

&#x20; 900 tickets during these runs. Adding pagination is a recommended

&#x20; improvement before real-world use.

\- A single user's request completes in about 174 ms.





\## Run 2: 75 and 100 simultaneous users





| Action | Simultaneous users | Requests | Succeeded | Failed | Avg (ms) | 95th pct (ms) | Max (ms) | Requests/sec |

|---|---|---|---|---|---|---|---|---|

| Submit ticket (POST) | 75 | 750 | 750 | 0 | 3163 | 3611 | 3708 | 22.6 |

| Submit ticket (POST) | 100 | 1000 | 1000 | 0 | 4634 | 4977 | 5163 | 20.6 |

| List tickets (GET) | 75 | 750 | 750 | 0 | 15053 | 15891 | 19288 | 4.9 |

| List tickets (GET) | 100 | 1000 | 1000 | 0 | 20415 | 21491 | 26190 | 4.8 |



No failed requests.



\### Run 2 findings

\- All 3,500 requests succeeded. No "database is locked" errors occurred

&#x20; even at 100 simultaneous users, so SQLite write locking was not the

&#x20; limiting factor on this machine.

\- Submission throughput stayed at about 21-22 requests/second (same

&#x20; ceiling as Run 1), and average response time rose to 3,163 ms (75 users)

&#x20; and 4,634 ms (100 users). The server queues requests rather than failing,

&#x20; but waits of 4-5 seconds would feel slow to real users.

\- Ticket listing degraded sharply: 15,053 ms average at 75 users and

&#x20; 20,415 ms at 100 users, with throughput falling to about 5 requests/second.

&#x20; The test account grew from about 900 to about 2,650 tickets between runs,

&#x20; and the list endpoint returns every ticket with no pagination. Data

&#x20; growth, not user count, explains most of this slowdown.



\## Overall conclusions

\- On this machine, the bottlenecks are (1) per-request password hashing for

&#x20; API calls and (2) the unpaginated ticket list, not SQLite write locking

&#x20; as predicted in our Unit 1 pitch.

\- Recommended improvements, in priority order: add pagination to

&#x20; GET /api/tickets; use token or session authentication for API clients

&#x20; instead of checking the password on every request; move to PostgreSQL

&#x20; before multi-site or higher-volume deployment.

\- Limitation: the load generator and the app ran on the same computer and

&#x20; used Flask's development server, so these figures describe the local test setup,

&#x20; where the load generator and Flask development server ran on the same machine.



\## Test suite

\- 58 automated tests, all passing (Windows, Python 3.12.10)

\- Coverage: 94% overall (app.py 94%, classifier.py 93%; 395 statements, 25 not covered)

- **Lint:** [flake8 passed in GitHub Actions](https://github.com/TheKingCasper/DeskForecast/pull/1).
- **Code review:** [Reviewed pull request for the ticket assignment dropdown](https://github.com/TheKingCasper/DeskForecast/pull/5).


