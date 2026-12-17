## 2026-12-14: Changing the loss objective from squared error to absolute error

**The problem**
The first model lost to the persistence baseline on validation: MAE 21.64
against 20.86. A model with nine features was beaten by "assume the price
stays the same."

**What the data showed**
Comparing the training and validation target distributions:

              train      val
  mean        77.26     49.74
  median      54.06     53.00
  std        544.59     69.34
  max      20300.00   3210.98

The quartiles are nearly identical, so ordinary market behaviour is the same
in both periods. The difference is entirely in the extremes: training has
eight times the standard deviation and six times the maximum.

Training is heavily right-skewed, with the mean 43% above the median.
Validation is nearly symmetric.

**The hypothesis**
LightGBM minimises squared error by default. Squaring means one interval at
20,300 counts roughly as much as 140,000 ordinary intervals, so the model is
effectively told that only spikes matter. It responds by biasing predictions
upward. That pays off in the spike-heavy training period and costs it in the
calm validation period.

**Prediction made before running**
Switching to objective="mae" would improve validation MAE and worsen
validation RMSE, because the model would stop chasing spikes.

**Result**

                     before (L2)    after (L1)
  val MAE               21.64          18.31
  val RMSE              51.43          40.49
  train MAE             30.67          28.78
  train RMSE           172.99         360.46

Against persistence on validation, the model went from losing by 4% to
winning by 12% on MAE and 21% on RMSE.

**The prediction was half wrong**
MAE improved as expected. Validation RMSE also improved, which I expected to
get worse. Training RMSE did get worse, from 173 to 360.

**Why**
The trade-off between absolute and squared error only exists where there are
spikes to trade against. On training, giving up spike-chasing costs real
accuracy and RMSE doubles. On validation, spikes are rare, so the upward bias
was costing accuracy on nearly every ordinary interval and buying almost
nothing back. Removing it helped on both metrics at once.

**Conclusion**
Kept objective="mae". The right objective depends on the regime: in volatile
conditions L2's spike sensitivity earns its keep, in calm conditions it is
pure cost. Worth revisiting when summer data arrives and the live period
becomes volatile.

## 2026-12-17 — Arbitrage backtest, and a wrong diagnosis

**Setup.** Two battery dispatch policies over the held-out test set, 17,105
intervals of SA1 prices covering 59.4 days. The forecast policy trades on the
champion model's 1-hour-ahead prediction. The naive policy ignores the model and
runs on a clock: charge 10:00 to 15:59, discharge 18:00 to 21:59, with hours taken
from the observed average price by hour.

**First result: naive won by 20.6%.** $9,624.74 against $7,638.44.

**My first diagnosis was wrong.** I concluded the forecast horizon did not match
the trade horizon: the model predicts 1 hour ahead, while the profitable duck-curve
trade (buy near $8.84 at 1pm, sell near $200.76 at 7pm) is six hours wide, so the
policy was structurally blind to the best trade of each day. The story was
plausible and internally consistent, and I was fairly confident in it.

**Then I swept MIN_PROFIT_MARGIN, which was one line and one minute.**

| margin | revenue   | trades | $/trade | end soc | vs naive |
|--------|-----------|--------|---------|---------|----------|
| $18    | $7,638.44 |    819 |   $9.33 |   0.333 |   79.4%  |
| $5     | $8,677.32 |  1,250 |   $6.94 |   0.583 |   90.2%  |
| $0     | $9,341.46 |  1,502 |   $6.22 |   1.250 |   97.1%  |
| naive  | $9,624.74 |  2,993 |   $3.22 |   0.500 |  100.0%  |

Monotonic. At zero margin the gap falls from $1,986.30 to $283.28, so **the margin
I set was responsible for 86% of the shortfall I had attributed to the forecast
horizon.**

**Why the margin was wrong.** I set it to $18 to match the model's validation MAE,
reasoning that trading on an expected profit smaller than the typical forecast
error is trading on noise. That reasoning does not hold. If the forecast is roughly
unbiased, errors cancel across many trades, so a trade with positive expected
profit has positive expected value regardless of variance. The correct threshold is
zero. The 683 extra trades unlocked by dropping from $18 to $0 earned $2.49 each on
average, which is what an unbiased forecast predicts.

**Lesson.** Test the cheap one-line hypothesis before accepting the elegant
structural one. The horizon explanation required rebuilding the target and
retraining; the margin test required changing a single constant. I reached for the
interesting answer first.

**What is still unexplained: $283.28, or 2.9%.** Some of that is the forecast
horizon, and the per-trade figures suggest the model is picking better trades
($6.22 each against naive's $3.22) but far fewer of them (1,502 against 2,993),
which is consistent with missing the daily cycle. But the gap is now small enough
that I cannot attribute it confidently.

**Caveat on the comparison, to fix before quoting any of these numbers.** The
forecast policy ends holding 1.250 MWh of unsold energy and the naive policy ends
holding 0.500 MWh. Both paid for that energy and never sold it, so both totals are
understated, and the forecast policy is understated more. Valuing the leftover at
the final price narrows the gap to somewhere between $159 and $258 depending on
that price. The backtest now marks the final state of charge to market so this
stops distorting the result.

**Next.** Re-run with zero margin and end-of-run liquidation to get a clean number.
Only then is the horizon question worth testing, by replacing the point target with
future_max and future_min over the next 72 intervals.

**Leak check on the naive benchmark.** Levels differ because the full-data query adds the Oct-Dec period, which is spring
into summer. That deepens the midday trough ($8.84 against $14.11) and lowers the
evening peak ($200.76 against $240.28), consistent with stronger solar and no
winter heating demand. The block boundaries are unchanged, so the comparison
stands.

Caveat on the test period: 19 October to 17 December is spring into summer, when
the duck curve is most pronounced. That is the naive policy's best season, since it
harvests a wide and reliable daily spread. The 2.2% gap is therefore measured on
terrain that favours the benchmark. Evaluating across a full seasonal cycle is
needed before concluding the model adds no value.