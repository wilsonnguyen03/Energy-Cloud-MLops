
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
Our 7 day window really allowed for the actions to survive while i was inactive.


## 2026-12-12 SA1 price prediction - precisely one hour ahead
Chose this amongst the other states because it was most volatile with alot of negative intervals, roughly 28% of the time negative. 
This means theres more capital gains potential. Victoria was close with 23$ but lower max price and min price.
1 hour ahead prediction means 12 interval because data is in 5 minutes ranges. Given t time, we want to predict t + 12.

## 2026-12-12 Persistance
Used for time-series data as a base line. Hypothesis : the price in one hour will be exactly the price right now.... No model used. 
Current value is carried forward,  t = t-12. Measure the error (MAE and RMSE) between these values to get benchmark.
We aim to beat this.

## 2026-12-12 Train/test split
Train on old, test on new. No shuffling, we dont want to leak future information for the model to 'learn'.

## 2026-12-12 Error calculation
MAE because of the negative interval. RMSE to punish large errors or difference between prediction and actual value. 