
## 2026-11-15: Data source — Open Electricity API
Chose the Open Electricity platform over AEMO's NEMWEB directly.
NEMWEB is the authoritative source but publishes raw CSV dumps that need
parsing and assembling. Open Electricity wraps the same data in a documented
API with an official Python client. Faster to build against.
Risk: platform is in beta. Mitigated by pinning the SDK version.

## 2026-11-15: SDK over raw HTTP
Used the official `openelectricity` client rather than building requests by hand.
It handles authentication, URL construction and response parsing. Writing my own
wrapper when an official one exists is wasted effort and more code to maintain.
A breaking server-side change would affect either approach equally.

## 2026-11-15: uv over pip and conda
Chose uv for dependency management. Faster installs, which matters because
GitHub Actions reinstalls dependencies on every run. Produces a lock file
recording exact versions of every package including indirect ones, so my
machine and the Actions runner build identical environments.
Disabled conda auto-activation to avoid two environment managers competing.

## 2026-11-15: Interval — 5 minutes
The NEM dispatches and settles in 5-minute intervals, so that is the resolution
a battery actually makes decisions at. Hourly averages would smooth away the
price spikes and negative-price events that the arbitrage depends on.

## 2026-11-15: All five regions, not one
Used `primary_grouping="network_region"` rather than filtering to a single
region. Same API call, no extra cost, and it allows comparison across regions.
Cannot recover data that was never collected.
First look at the data: at 13:15 on 15 Nov, SA1 was -94.00 $/MWh while NSW1
was +118.40. SA has the most volatility and is the likely focus for the
arbitrage model.

## 2026-11-15: Naive datetimes computed in NEM time
The API rejects timezone-aware datetimes with a 400. It expects naive values
interpreted as NEM time, which is a fixed UTC+10 with no daylight saving.
Using `datetime.now()` would read the local machine clock. That is correct in
Brisbane by coincidence, but GitHub Actions runs in UTC, which would silently
shift every request ten hours into the past without any error.
Fix: `datetime.now(NEM_TZ).replace(tzinfo=None)` where NEM_TZ is UTC+10.
Produces the same correct window from any machine.

## 2026-11-15: API key expiry
Key expires one year from this date, so 2027-11-15. Pipeline will fail with an auth error after that.

## 2026-11-15: Using Neon which hosts postgres instead of Supabase
Just because its simply, supabase offers more security and authentication which isnt needed for us. 
Choosing pooled route over direct because we reconnect every hour so we dont have redunant rerouting.

## 2026-11-16 Checking if Action is scheduling properly: isn't
We wanted hourly but we got irregular run time such 5 and 7 hours apart.
Documented github behaviour as schedule workflows are best effort and delayed or dropped based on current load.
Changing fetch window from 6 to 24 to cover all rows and have no gaps.