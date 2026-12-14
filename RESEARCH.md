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