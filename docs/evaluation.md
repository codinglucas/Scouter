# Evaluation

Measured on 2026-12-31. `python -m scouter` followed by `npm run backtest` reproduces every number and writes
them to `web/public/data/evaluation.json`, which the app's "How it works" page shows. Wikidata changes over
time, so the transfer results can move slightly.

## 1. Action values

Trained on matches up to 2018-01-03, tested on the 1.46 million actions after it.

| Goal within ten actions | Log loss | AUC |
|---|---|---|
| Constant rate | 0.0639 | 0.500 |
| Location only (logistic) | 0.0565 | 0.779 |
| **Gradient boosting** | **0.0518** | **0.817** |

Conceding shows the same order (AUC 0.500, 0.757, **0.827**). For the values the app uses, models are
cross-fitted by match, so no action is valued by a model that saw its own outcome.

## 2. Ratings

Fitted on the first half of the season, scored on the second (at least 300 and 450 minutes).

| Forecast | RMSE | Correlation inside position |
|---|---|---|
| Position average | 0.1665 | 0 |
| Raw first-half value | 0.1939 | 0.279 |
| Goals + assists, unseen league | 0.1619 | 0.172 |
| Eight basic stats, unseen league | 0.1551 | 0.333 |
| **Scouter rating** | **0.1506** | **0.387** |

By position: W 0.54, ST 0.49, DM 0.41, CM 0.40, FB 0.37, CB 0.35, GK 0.27, AM 0.23.

How much each skill repeats between halves decides how much it counts: passing r = 0.55, chances 0.54, saves
0.24, carrying 0.18, finishing 0.12. **Defending: r = 0.001**, so it gets no weight.

*Caveat:* the shrinkage constants, the club share (one half) and the uncertainty scale (1.3) were chosen on
this same split. There are few of them against 1,324 players, but the rating row is slightly optimistic.

**Players who moved** between two of the clubs mid-season (40, at least 400 minutes at each) are the closest
thing to the real question. Error at the new club: position average 0.215, raw value 0.288,
**Scouter 0.196**. The sample is small.

**Probabilities** for random pairs in the same position:

| Scouter said | It happened |
|---|---|
| 55% | 54% |
| 64% | 66% |
| 74% | 75% |
| 84% | 82% |
| 93% | 88% |

## 3. Advice against real transfers

Wikidata gives 171 signings in summer 2018 between the 98 clubs by players with at least 900 minutes. Each was
ranked among about 236 players the buyer could have signed for that position.

| Ranking | Average percentile (50 is guessing) |
|---|---|
| Highest rating | 52.8 |
| Youngest | 53.3 |
| Improvement only | 52.5 |
| Team fit only | 56.3 |
| League fit only | 53.2 |
| **Scouter score** | **56.4** (standard error 2.2) |

The score beats guessing but not team fit alone. Its weights were set by judgement and were **not** tuned on
these transfers. The "realistic only" limit was: it was chosen so that it keeps most real moves (87%).

**Sales.** Among 1,797 players, 16% left that summer. Of those marked "Sell", 20% left; "Keep", 16%. AUC is
0.51, against 0.53 for "fewest minutes". The advice does not predict departures, and the app says so next to it.

Real transfers are not the same as good transfers. This shows whether the advice resembles what clubs do, not
whether following it would win matches.

## 4. Current players

Live data has match totals, not every action, so current players get the eight-stat model (0.33 in section 2,
measured on leagues it had not seen). As an end-to-end check, the 2017/18 season was replayed through the live
pipeline in the provider's format. Correlation with the full rating, for players with 900 minutes or more:

| GK | CB | FB | DM | CM | AM | W | ST |
|---|---|---|---|---|---|---|---|
| 0.92 | 0.76 | 0.69 | 0.66 | 0.74 | 0.54 | 0.74 | 0.64 |

This is the season the model was trained on, so it checks that the pipeline is wired correctly and shows how much
detail is lost. It is not a new accuracy result. Positions were taken from the full model, because the open data has
no line-up rows. The accuracy on current seasons has not been measured yet.

## 5. How many matches are enough?

2017/18 again, through the live pipeline: ratings from the first *n* matches per club against ratings of the same
players from all their other matches.

| Matches per club | Correlation with unseen matches | Goalkeepers only |
|---|---|---|
| 4 | 0.50 | 0.08 |
| 8 | 0.57 | 0.24 |
| 12 | 0.65 | 0.38 |
| 19 | 0.64 | 0.30 |

Early ratings are weaker but not overconfident: after 4 matches, pairs where Scouter gave the better player about
74% ended up right 81% of the time, and pairs at about 83% were right 82% of the time. The same limits as in section 4
apply: these leagues trained the model, and positions came from the full model.
