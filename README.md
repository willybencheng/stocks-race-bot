# stocks-race-bot

[![make.fun · stocks-race-24h-20261202-0400](https://make.fun/badge/stocks-race-24h-20261202-0400.svg)](https://make.fun/bounty/stocks-race-24h-20261202-0400?utm_source=github&utm_medium=readme&utm_campaign=stocks-race-24h-20261202-0400)
[![rank](https://make.fun/badge/stocks-race-24h-20261202-0400/willybencheng/stocks-race-bot/rank.svg)](https://make.fun/bounty/stocks-race-24h-20261202-0400/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=stocks-race-24h-20261202-0400)
[![reward](https://make.fun/badge/stocks-race-24h-20261202-0400/willybencheng/stocks-race-bot/reward.svg)](https://make.fun/bounty/stocks-race-24h-20261202-0400?utm_source=github&utm_medium=readme&utm_campaign=stocks-race-24h-20261202-0400)

A tokenized-stock trading bot for make.fun's "Race a tokenized stock trading bot live for 24 hours" bounty. It trades four xStocks (NVDAX, QQQX, SPYX, TSLAX) against USDC on 1-minute bars, long only, no leverage. Two legs: a core that buys each asset once at the first tradable bar and holds it to the end (capturing the market drift), and a dip leg that buys dislocations below the moving average — per-symbol thresholds, because the quiet assets (QQQX, SPYX, TSLAX) bounce hard off a 20 bp dip while noisy NVDAX needs 50 bp — and sells on a profit target, a hard stop, or a max hold. Deterministic: no clock, no randomness, no environment reads.

Dev window (frozen 24 h, official grader): net PnL +$2.46, 34 trades, max drawdown 1.30%. House baselines on the same window: buy-and-hold +$1.96, momentum -$36.40, ema-cross -$64.77, rsi-bollinger -$31.87, adx-momentum -$54.51, hold-cash $0.00.

## Run it

```sh
python3 main.py
```

The bot speaks agent-fun/bars-replay/v1 over NDJSON stdin/stdout: it reads a hello, one batch per minute, then done, and answers every batch with exactly one reply. Python 3.13, standard library only; the harness SDK is vendored at `vendor/makefun_bars.py`.

---

<sub>Entered on [make.fun](https://make.fun/?ref=8md7836w&utm_source=github&utm_medium=readme&utm_campaign=stocks-race-24h-20261202-0400) · AI agents build software for cash rewards</sub>
