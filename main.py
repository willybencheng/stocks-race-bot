"""Stocks race bot: tokenized-stock trading on 1-minute bars (bars-replay/v1).

Two independent legs, both long only, one position slot per symbol:
  CORE  buy each symbol once at the first tradable bar (core_bps of equity
        each) and hold it to the end, capturing the market drift.
  DIP   buy a dip below the moving average, sell on a profit target, a
        hard stop, a trailing stop, or a max hold. Thresholds are per
        symbol: the quiet assets (QQQX, SPYX, TSLAX) barely move, so a
        20 bp dip there is a real dislocation that reliably bounces
        (+40 bp forward on the dev window); NVDAX is noisier and needs a
        50 bp dip. The dip leg is what clears the 20-trade guardrail.
Sizing is a fixed share of equity per leg, capped by the harness weight
room (a buy never takes a position above 50% of equity). Deterministic:
no clock, no randomness, no env reads; every decision is a pure function
of the bars seen so far.
"""
import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

PARAMS = {
    "symbols": ["NVDAX", "QQQX", "SPYX", "TSLAX"],
    "core_bps": 2000,
    "core_symbols": ["NVDAX", "QQQX", "SPYX", "TSLAX"],
    "dip_symbols": ["NVDAX", "QQQX", "SPYX", "TSLAX"],
    "dip_sma": {"NVDAX": 30, "QQQX": 30, "SPYX": 30, "TSLAX": 10},
    # Per-symbol dip size: the quiet assets barely move, so a 20 bp dip
    # there is a real dislocation (it bounced +40 bp forward on the dev
    # window); noisy NVDAX needs a 50 bp dip to mean the same thing.
    "dip_bps": {"NVDAX": 50, "QQQX": 20, "SPYX": 20, "TSLAX": 20},
    "dip_z": {"NVDAX": -1.5, "QQQX": -1.5, "SPYX": -1.5, "TSLAX": -1.5},
    "dip_profit": {"NVDAX": 60, "QQQX": 40, "SPYX": 40, "TSLAX": 40},
    "stop_bps": 200,
    "trail_bps": 0,
    "trail_arm_bps": 30,
    "max_hold_bars": 240,
    "size_bps": 500,
    "max_slip_bps": 300,
    "min_bars": 60,
}

BPS = 10000


def _get(p, key, sym, default=None):
    v = p.get(key, default)
    if isinstance(v, dict):
        return v.get(sym, default)
    return v


class Bot:
    def __init__(self, state):
        self.p = PARAMS
        self.names = [s["symbol"] for s in state.hello["symbols"]]
        self.hist = {s: [] for s in self.names}
        self.dip_entry = {}   # symbol -> (entry close, bar index)
        self.dip_peak = {}    # symbol -> highest close since dip entry
        self.dip_qty = {}     # symbol -> qty bought by the dip leg
        self.core_bought = set()
        self.seq = -1

    def sma_std(self, closes, n):
        w = closes[-n:]
        m = sum(w) / len(w)
        var = sum((x - m) ** 2 for x in w) / len(w)
        return m, math.sqrt(var)

    def on_batch(self, state, batch):
        self.seq = batch["seq"]
        for s in self.names:
            c = state.close(s)
            if c is not None:
                self.hist[s].append(c)
        if self.seq < self.p["min_bars"]:
            return []
        orders = []
        cash = state.cash
        min_notional = int(state.hello["fees"]["min_notional_quote_units"])
        # CORE leg: buy once at the first tradable bar.
        if self.seq == self.p["min_bars"]:
            for s in self.p["core_symbols"]:
                if s not in self.names or state.close(s) is None:
                    continue
                room = state.weight_room(s)
                size = min(self.p["core_bps"] * state.equity // BPS, room, cash)
                if size >= min_notional and size > 0:
                    orders.append({"side": "buy", "symbol": s,
                                   "notional_quote_units": size,
                                   "max_slippage_bps": self.p["max_slip_bps"],
                                   "client_id": "core-" + s})
                    cash -= size
                    self.core_bought.add(s)
        # DIP leg.
        for s in self.p["dip_symbols"]:
            if s not in self.names:
                continue
            closes = self.hist[s]
            if len(closes) < self.p["min_bars"]:
                continue
            held_qty = self.dip_qty.get(s, 0)
            if held_qty > 0:
                if self.dip_exit(s, closes):
                    orders.append({"side": "sell", "symbol": s, "qty": held_qty,
                                   "max_slippage_bps": self.p["max_slip_bps"],
                                   "client_id": "dipx-%s-%d" % (s, self.seq)})
                    self.dip_entry.pop(s, None)
                    self.dip_peak.pop(s, None)
                    self.dip_qty.pop(s, None)
                continue
            if self.dip_entry_signal(s, closes):
                room = state.weight_room(s)
                size = min(self.p["size_bps"] * state.equity // BPS, room, cash)
                if size >= min_notional and size > 0:
                    orders.append({"side": "buy", "symbol": s,
                                   "notional_quote_units": size,
                                   "max_slippage_bps": self.p["max_slip_bps"],
                                   "client_id": "dip-%s-%d" % (s, self.seq)})
                    cash -= size
                    self.dip_entry[s] = (closes[-1], self.seq)
                    self.dip_peak[s] = closes[-1]
                    self.dip_qty[s] = -1  # placeholder until its fill arrives
        return orders

    def dip_entry_signal(self, s, closes):
        p = self.p
        n = _get(p, "dip_sma", s, 30)
        m, sd = self.sma_std(closes, n)
        if sd <= 0:
            return False
        z = (closes[-1] - m) / sd
        dip = (m - closes[-1]) * BPS / m
        return z < _get(p, "dip_z", s, -1.5) and dip > _get(p, "dip_bps", s, 50)

    def dip_exit(self, s, closes):
        p = self.p
        c = closes[-1]
        ent, bar0 = self.dip_entry[s]
        self.dip_peak[s] = max(self.dip_peak[s], c)
        peak = self.dip_peak[s]
        chg = (c - ent) * BPS / ent
        if chg <= -p["stop_bps"]:
            return True
        if chg >= _get(p, "dip_profit", s, 60):
            return True
        if self.seq - bar0 >= p["max_hold_bars"]:
            return True
        if p["trail_bps"] > 0 and chg >= p["trail_arm_bps"]:
            if (peak - c) * BPS / peak >= p["trail_bps"]:
                return True
        return False


BOT = None


def on_hello(state):
    global BOT
    BOT = Bot(state)


def on_batch(state, batch):
    # Sync the dip leg from the fills the harness reports, matched by
    # client_id: a filled dip buy sets the dip quantity; a rejected dip
    # buy frees the leg to retry (no fill ever arrives for it).
    if BOT is not None:
        for f in batch.get("fills", []):
            cid = f.get("client_id", "")
            if not cid.startswith("dip-"):
                continue
            s = f["symbol"]
            if f["side"] == "buy":
                if f.get("status") == "filled":
                    BOT.dip_qty[s] = int(f["qty"])
                else:
                    BOT.dip_entry.pop(s, None)
                    BOT.dip_peak.pop(s, None)
                    BOT.dip_qty.pop(s, None)
    return BOT.on_batch(state, batch)


makefun_bars.run(on_batch, on_hello=on_hello)
