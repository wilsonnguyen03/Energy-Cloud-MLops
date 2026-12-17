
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

## 2026-12-13 what I found:
Persistence is reasonable most of the time. Off by roughly 41 dollars per megawatt hour on a typical interval, which against prices averaging 71 is not great but not absurd.

Persistence is catastrophic during spikes. When the price jumps from 100 to 15,000 in five minutes, "assume it stays the same" is wrong by 14,900, and no amount of being right the rest of the time compensates.

## 2026-12-14: Chronological 70/15/15 split, and its seasonal limitation

Split: train = oldest 70%, validation = next 15%, test = newest 15%, by row
position, never shuffled. Percentages rather than fixed dates so the split
moves forward automatically as the pipeline keeps collecting.

Shuffling is excluded: adjacent 5-minute intervals are nearly identical, so a
random split would put 14:05 in training and 14:00 in test, leaking the answer
and producing a fake score.

Known limitation, found by evaluating the persistence baseline on all three
sets:

  Set    MAE     RMSE    ratio
  train  46.29   586.48  12.7
  val    20.82    51.38   2.5
  test   39.61   124.18   3.1

The train period (Nov 2025 to Aug 2026) contains a full Australian summer,
when demand spikes drive extreme prices. Validation and test (Aug to Dec 2026)
cover late winter and spring, the mildest months. So the extreme eventss sit
almost entirely in training, and reported test error understates performance
under the conditions that actually matter.

Consequence worth watching: summer begins now. The live pipeline is collecting
data from conditions no evaluation set contains, which is a real distribution
shift the drift monitoring should detect.

Fix deferred: rolling-origin cross-validation, training and evaluating over
several windows so every season appears in evaluation. Not done now because it
requires multiple training runs and the baseline does not justify it yet.
Logged as a research-track item.

## 2026-12-14: Metrics shift as the dataset grows

Percentage-based splits move as the pipeline collects data. Persistence test
MAE read 39.61 one evening and 39.72 the next morning with no code change,
because the 85% boundary had moved.

Consequence: scores from different runs are not comparable, since they are
computed on different rows. Any model comparison must happen within a single
run on the same data.

This is why champion/challenger promotion evaluates both models on one shared
window rather than comparing stored scores from different days.

## 2026-12-15: Promotion requires a strict improvement

Champion and challenger are scored on the same validation window in the same
run. The challenger replaces the champion only if it is strictly better on
val MAE. Ties go to the incumbent.

Deliberate: versions trained days apart on near-identical data score within
noise of each other. Promoting on any non-inferior result would churn the
deployed model constantly on random variation.

Observed 2026-12-15: v5 scored 18.689 against champion v3 on the same window
and was rejected. Correct behaviour.

Also observed: metrics shift as data grows. Persistence val MAE moved 20.878
to 21.076 between runs while model val MAE moved 18.378 to 18.689. Both moved
together, so the window got harder rather than the model getting worse. This
is why persistence is logged alongside the model on every run.

## 2026-12-15: Battery parameters for the arbitrage layer

CAPACITY_MWH = 2.0        total storage
MAX_POWER_MW = 1.0        max charge/discharge rate
ROUND_TRIP_EFF = 0.88     energy out divided by energy in
DEGRADATION_COST = 10.0   $/MWh of throughput
INTERVAL_HOURS = 5/60     NEM dispatch interval

Capacity and power: 2 MWh at 1 MW gives a two-hour duration unit, the most
common configuration for grid batteries in the NEM. Duration matters more
than absolute size, since the results scale linearly with capacity.

Round-trip efficiency: 88% is in the normal range for lithium-ion grid
storage. Energy is lost to heat in both conversion directions. Applied once
on discharge rather than split across both legs, which is simpler and
arithmetically equivalent.

Degradation: batteries have a finite cycle life, so every MWh moved consumes
some of the asset. Charging a free interval is not actually free. Without
this cost the optimiser would cycle constantly for tiny margins.
$10/MWh is a rough order-of-magnitude figure, not a sourced number.

All five are assumptions, not measurements. Results are indicative of the
strategy rather than a revenue forecast for a real asset.

## 2026-12-17 — Battery arbitrage layer

**Why build it at all.** The model's output was "val MAE 18.38", which nobody can
judge. Dispatching a simulated battery against the forecasts converts that into
dollars, which anyone can judge. It also tests the forecast honestly: a model can
have good MAE and still be useless for dispatch if it misses the turning points,
which is where the money is.

**Battery spec: 2 MWh, 1 MW, 88% round trip, $10/MWh degradation.** A 2-hour
battery is the common grid-scale configuration. The efficiency and degradation
figures are representative rather than taken from a specific product. They are not
precise, and their job is to stop the policy trading on gaps too small to cover
real costs.

**Physics separated from policy.** `step()` applies the rules and has no opinions.
`decide()` chooses the action. Keeping them apart means the forecast policy and the
naive benchmark run through identical physics, so any difference in result is down
to the policy and nothing else.

**Full-rate dispatch only.** The policy picks a direction, never a quantity. The
amount is always `min(power limit, space available)`. Choosing a rate is a separate
problem from choosing a direction, and v1 does not attempt it.

**Efficiency applied entirely on discharge.** Real losses happen on both legs. A
more careful model takes the square root of 0.88 on each. Lumping it onto discharge
gives the same round-trip answer with one less thing to explain.

**Break-even computed per price level, not a flat threshold.** Degradation is a
flat $20 per round trip. Efficiency is a percentage, so its cost grows with the
price. The required gap is $22.73 at $0, $29.55 at $50, and $63.64 at $300. A
single threshold would be far too permissive at high prices, which is exactly where
the losses would be largest.

**Minimum profit margin of $18/MWh, set to the forecast's validation MAE.** At $50
the break-even gap is $29.55, so the typical forecast error is about two thirds of
the gap being traded on. A trade with $5 expected profit is a coin flip with
transaction costs. Requiring expected profit to clear the forecast error means only
acting when the signal exceeds the noise. The backtest will settle whether $18 is
the right value.

**Charge checked before discharge when both clear.** Both directions can be
profitable at once, but only at deeply negative prices where multiplying by 0.88
turns a loss into a gain. At -$1000 both come out near +$100/MWh. Charging is
checked first because it leaves the battery able to sell into a later spike. SA1 is
negative 28% of intervals, so this is not hypothetical.

**Naive benchmark hours taken from the data, not from intuition.** The obvious
benchmark is "charge overnight, sell into the evening peak". The data says
overnight is not cheap: midnight to 5am averages $77 to $87, while 1pm averages
$8.84 and is negative 58% of intervals. Rooftop solar has moved the trough to the
middle of the day. The benchmark charges 10:00 to 15:59 and discharges 18:00 to
21:59, which earns about $207 on an average day, roughly $75,000 a year. A
benchmark that charged overnight would have been easy to beat and would have
flattered the model for no reason.

**One cycle a day is the ceiling here.** The overnight-to-morning trade looks
tempting but does not clear: charging at 3am ($76.82) needs a sale above $110.02,
and the 7am peak is $96.85. The benchmark idling 14 hours a day is correct, not a
gap. The forecast policy is not restricted to windows, so catching irregular spikes
is where it can win.

**Backtest runs on the test set.** The chronological test split has been computed
and deliberately never used since training began. This is what it was reserved for.

**Backtest counts actions separately and reports final state of charge.** Charges
and discharges should roughly balance, since every MWh in has to come back out. A
large imbalance means the battery is filling up and getting stuck, which a single
combined trade count would hide. Final state of charge matters because energy left
in the battery was paid for and never sold, so a non-zero ending distorts the
comparison.