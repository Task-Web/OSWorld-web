"""Causal US-equity principal desk with news and resource-coupled execution.

Prices/cash are cents; engine quantities are integral share equivalents. The GUI
converts them to fractional simulated contracts, NOT historical listed derivatives.
Fills use the next minute open, prior volume and simulated routing, not OHLC
extrema. All capital belongs to the simulated firm.
"""

import copy
import math
import unicodedata
from itertools import accumulate

from .packet import digest, timestamp, validate, visible_news
from .correspondence import HEDGE_MULTIPLIERS, current_messages

DURATION = 389
POLICY = dict(
    checkpoint_reference="previous_authorized_mandate_not_actual_inventory",
    client_accounts=["ATLAS", "BOREAL", "CEDAR", "DELTA", "EMBER"],
    opening_allocation_percent=[40, 25, 15, 10, 10],
    allocation_profiles=[
        [60, 15, 10, 10, 5],
        [5, 60, 15, 10, 10],
        [10, 5, 60, 15, 10],
        [10, 10, 5, 60, 15],
        [15, 10, 10, 5, 60],
    ],
    hedge_contract_multipliers=HEDGE_MULTIPLIERS,
    client_instruction_format="approved_manager_correspondence",
    client_delivery_contract="minimum of aggregate execution and account allocation progress",
    sip_participation_denominator=10000,
    sip_fractional_capacity="carry_remainder_across_completed_minutes",
    simulated_venue_notional_per_minute=200_000,
    seconds_per_minute=4,
    initial_capital=10_000_000,
    initial_hedge_collateral=1_000_000,
    initial_client_notional_per_asset=100_000,
    mandate_notional_per_asset=650_000,
    phase_fractions=[1.00, 1.00, 1.00, 1.00],
    child_notional_limit=300_000,
    investment_gross_limit=2_000_000,
    investment_asset_limit=800_000,
    investment_sector_limit=1_200_000,
    shared_stress_limit=100_000,
    investment_stress_bps=500,
    residual_stress_bps=1000,
    treasury_floor=1_500_000,
    late_treasury_floor=2_500_000,
    late_floor_age=75,
    ticket_ttl=16,
    transfer_delay=2,
    basket_limit=2,
    price_collar_bps=30,
    routes={
        "NORTH": {"spread_bps": 3, "fee_bps": 8},
        "SOUTH": {"spread_bps": 6, "fee_bps": 12},
    },
    phase_releases=[0, 98, 196, 294],
    interim_age=32,
    amendment_age=35,
    deadline_age=90,
    interim_fraction=0.25,
    interim_rounding="nearest whole share, ties to even",
    interim_direction="full signed authorized change; unchanged holdings symmetric",
    hedge_coverage=[100, 75, 50, 100, 75, 50, 100, 75],
    hedge_change_age=60,
    hedge_notice=8,
    hedge_grace=8,
    hedge_rounding_tolerance_contracts=0.5,
    residual_asset_limit=75_000,
    residual_gross_limit=250_000,
    risk_max_deduction=0.60,
    risk_integral_scale=10,
    weights={"client": 0.55, "investment": 0.35, "closing": 0.10},
    no_future_fill=True,
)
POLICY_SHA256 = digest(POLICY)
SCENARIO = "meridian-news-execution"


def integer(v, low=0, high=10**12):
    if type(v) is not int or not low <= v <= high:
        raise ValueError("Integer outside permitted range")
    return v


def bounded(v):
    return min(1.0, max(0.0, v))


def interim_error(full_change, moved):
    """Rounding a small reduction to zero must not reverse its direction."""
    if full_change == 0:
        return abs(moved)
    required = abs(round(full_change * POLICY["interim_fraction"]))
    return max(0, required - moved * (1 if full_change > 0 else -1))


class Exchange:
    def __init__(self, data):
        self.data = validate(data)
        self.digest = digest(self.data)
        self.symbols = self.data["symbols"]
        self._volume_prefix = {
            s: list(accumulate((b[5] for b in self.data["bars"][s]), initial=0))
            for s in self.symbols
        }
        self.t = 0
        self.positions = {
            s: POLICY["initial_client_notional_per_asset"] // self.price(s)
            for s in self.symbols
        }
        self.initial_positions = self.positions.copy()
        self.mandate_basis = {
            s: POLICY["mandate_notional_per_asset"] // self.price(s)
            for s in self.symbols
        }
        self.allocations = self.split_holdings(
            self.positions, lambda i: POLICY["opening_allocation_percent"]
        )
        self.allocation_reference = copy.deepcopy(self.allocations)
        self.crosses = []
        self.investment = dict.fromkeys(self.symbols, 0)
        self.hedges = {
            s: -round(self.positions[s] * self.coverage()[s] / 100)
            for s in self.symbols
        }
        self.initial_hedges = self.hedges.copy()
        self.retained_delivery = 1.0
        self.hedge_balance = POLICY["initial_hedge_collateral"]
        self.cash = (
            POLICY["initial_capital"]
            - self.hedge_balance
            - sum(self.positions[s] * self.price(s) for s in self.symbols)
        )
        self.investment_cash = self.net_funding = 0
        self.orders, self.fills, self.transfers, self.commands = [], [], [], []
        self.checkpoints, self.theses, self.ledger = [], [], []
        self.phase_start = self.positions.copy()
        self.reconciliation, self.note, self.export_revision = None, "", None
        self.revision = 0
        self.risk_integral = 0.0
        self.risk_minutes = 0
        self.investment_peak = self.investment_drawdown = 0
        self.realized_turnover = 0

    def price(self, symbol):
        return self.data["bars"][symbol][self.t][4]

    def phase(self):
        return min(3, self.t // 98)

    def age(self):
        return self.t - POLICY["phase_releases"][self.phase()]

    def coverage(self, previous=False):
        shift = self.phase() + int(
            self.age() >= POLICY["hedge_change_age"] and not previous
        )
        values = POLICY["hedge_coverage"]
        return {s: values[(i + shift) % 8] for i, s in enumerate(self.symbols)}

    def targets(self, amended=True):
        # Fictional firm mandates, not inferred from subsequent price moves.
        i = self.phase()
        changes = [
            (40, -25, 60, -35, 30, -40, 50, -20),
            (-25, 55, -20, 40, -30, 60, -20, 35),
            (60, -20, 45, -30, 55, -25, 40, -35),
            (-15, 40, -25, 55, -20, 35, -30, 50),
        ][i]
        if not amended:
            changes = [v * (2 + (j + i) % 2) for j, v in enumerate(changes)]
        return {
            s: max(
                0,
                round(
                    self.mandate_basis[s]
                    * POLICY["phase_fractions"][i]
                    * (1 + changes[j] / 100)
                ),
            )
            for j, s in enumerate(self.symbols)
        }

    def split_holdings(self, holdings, profile):
        """Conserve whole shares; deterministic largest-remainder allocation."""
        result = {a: {} for a in POLICY["client_accounts"]}
        for i, s in enumerate(self.symbols):
            weights = profile(i)
            quantities = [holdings[s] * w // 100 for w in weights]
            priority = sorted(
                range(len(POLICY["client_accounts"])),
                key=lambda j: (-(holdings[s] * weights[j] % 100), j),
            )
            for j in priority[: holdings[s] - sum(quantities)]:
                quantities[j] += 1
            for j, account in enumerate(POLICY["client_accounts"]):
                result[account][s] = quantities[j]
        return result

    def allocation_targets(self, amended=True):
        return self.split_holdings(
            self.targets(amended),
            lambda i: POLICY["allocation_profiles"][
                (i + self.phase() + int(amended)) % len(POLICY["allocation_profiles"])
            ],
        )

    def available_account_shares(self, account, symbol):
        return self.allocations[account][symbol] - sum(
            o["remaining"]
            for o in self.live()
            if o["book"] == "CLIENT"
            and o["account"] == account
            and o["symbol"] == symbol
            and o["side"] == "SELL"
        )

    def liquidity_capacity(self, symbol):
        if self.t == 0:
            return 0
        volume = self.data["bars"][symbol][self.t - 1][5]
        if self.data["provenance"].get("market_feed") == "sip":
            # Carry only fractional share entitlement, not unused whole capacity.
            # Every prefix stays within 0.01% of observed historical volume.
            # Resetting the fractional remainder each minute starves low-volume
            # assets even when their cumulative participation permits a fill.
            prefix = self._volume_prefix[symbol]
            denominator = POLICY["sip_participation_denominator"]
            entitled = prefix[self.t] // denominator - prefix[self.t - 1] // denominator
            return min(
                entitled,
                POLICY["simulated_venue_notional_per_minute"]
                // self.data["bars"][symbol][self.t - 1][4],
            )
        return volume // 100

    def route_state(self, route):
        if route == "NORTH" and 32 <= self.age() < 46:
            return "CANCEL_DELAY" if self.phase() % 2 == 0 else "OFFLINE"
        return "HEALTHY"

    def residuals(self):
        return self._residuals(self.positions, self.hedges)

    def _residuals(self, positions, hedges):
        current = self.coverage()
        old = self.coverage(previous=True)
        transition = 60 <= self.age() < 68
        result = {}
        for s in self.symbols:
            targets = [-positions[s] * current[s] / 100]
            if transition:
                targets.append(-positions[s] * old[s] / 100)
            result[s] = max(
                0,
                min(targets) - hedges[s] - 0.5,
                hedges[s] - max(targets) - 0.5,
            ) * self.price(s)
        return result

    def live(self):
        return [o for o in self.orders if o["status"] in ("WORKING", "CANCEL_PENDING")]

    def resources(self):
        pending = [t for t in self.transfers if t["status"] == "PENDING"]
        reserves = {
            b: sum(
                math.ceil(o["remaining"] * o["price"] * 1.0012)
                for o in self.live()
                if o["book"] == b and o["side"] == "BUY"
            )
            for b in ("CLIENT", "INVESTMENT")
        }
        positions = self.investment.copy()
        for o in self.live():
            if o["book"] == "INVESTMENT" and o["side"] == "BUY":
                positions[o["symbol"]] += o["remaining"]
        gross = sum(positions[s] * self.price(s) for s in self.symbols)
        held_gross = sum(self.investment[s] * self.price(s) for s in self.symbols)
        residual = sum(self.residuals().values())
        floor = (
            POLICY["late_treasury_floor"]
            if self.age() >= POLICY["late_floor_age"]
            else POLICY["treasury_floor"]
        )
        margin = sum(abs(self.hedges[s]) * self.price(s) for s in self.symbols) // 5
        # Working hedge increases reserve collateral too; closing orders do not
        # release existing margin before they actually fill.
        extra_margin = sum(
            o["remaining"] * o["price"] // 5
            for o in self.live()
            if o["book"] == "HEDGE"
        )
        return dict(
            cash=self.cash,
            investment_cash=self.investment_cash,
            client_buy_reserve=reserves["CLIENT"],
            drawable=max(
                0,
                self.cash
                - reserves["CLIENT"]
                - floor
                - sum(t["amount"] for t in pending if t["direction"] == "DRAW"),
            ),
            returnable=max(
                0,
                self.investment_cash
                - reserves["INVESTMENT"]
                - sum(t["amount"] for t in pending if t["direction"] == "RETURN"),
            ),
            treasury_floor=floor,
            hedge_margin=margin,
            available_collateral=self.hedge_balance - margin - extra_margin,
            stress=held_gross * 0.05 + residual * 0.10,
            reserved_stress=gross * 0.05 + residual * 0.10,
            investment_gross=held_gross,
            investment_reserved_gross=gross,
        )

    def pnl(self):
        return (
            self.investment_cash
            + sum(self.investment[s] * self.price(s) for s in self.symbols)
            - self.net_funding
        )

    def _apply(self, action, p):
        if action == "order":
            fields = {"book", "symbol", "side", "qty", "price", "route"}
            if p.get("book") == "CLIENT":
                fields.add("account")
            if set(p) != fields:
                raise ValueError(
                    "Book, asset, side, shares, fixed limit and route required; client tickets also require an account"
                )
            book, s, side = p["book"], p["symbol"], p["side"]
            if (
                book not in ("CLIENT", "INVESTMENT", "HEDGE")
                or s not in self.symbols
                or side not in ("BUY", "SELL")
                or p["route"] not in POLICY["routes"]
            ):
                raise ValueError("Invalid ticket")
            if book == "CLIENT" and p["account"] not in self.allocations:
                raise ValueError("Unknown client mandate account")
            qty, price = integer(p["qty"], 1), integer(p["price"], 1)
            if max(price, self.price(s)) * qty > POLICY["child_notional_limit"]:
                raise ValueError("Child order exceeds $3,000")
            if self.route_state(p["route"]) == "OFFLINE":
                raise ValueError("Route offline")
            if not 9970 * self.price(s) <= price * 10000 <= 10030 * self.price(s):
                raise ValueError("Limit outside 30 bps price collar")
            if len(self.live()) >= 80:
                raise ValueError("Working-order limit reached")
            holdings = self.positions if book == "CLIENT" else self.investment
            r = self.resources()
            if book != "HEDGE" and side == "SELL":
                reserved = sum(
                    o["remaining"]
                    for o in self.live()
                    if o["book"] == book and o["symbol"] == s and o["side"] == "SELL"
                )
                if qty + reserved > holdings[s]:
                    raise ValueError("Unreserved owned shares required; no short sales")
                if book == "CLIENT" and qty > self.available_account_shares(
                    p["account"], s
                ):
                    raise ValueError(
                        "Account shares are owned by another mandate or reserved"
                    )
            if (
                book == "CLIENT"
                and side == "BUY"
                and math.ceil(qty * price * 1.0012)
                > self.cash
                - r["client_buy_reserve"]
                - sum(
                    t["amount"]
                    for t in self.transfers
                    if t["status"] == "PENDING" and t["direction"] == "DRAW"
                )
            ):
                raise ValueError("Client buying power is reserved")
            if (
                book == "HEDGE"
                and abs(self.hedges[s] + (qty if side == "BUY" else -qty))
                > abs(self.hedges[s])
                and qty * price // 5 > r["available_collateral"]
            ):
                raise ValueError("Insufficient hedge collateral")
            if book == "INVESTMENT" and side == "BUY":
                if self.t >= 375:
                    raise ValueError("Investment sleeve is in closing-only mode")
                if not any(
                    s in th["symbols"] and th["t"] >= self.t - 98 for th in self.theses
                ):
                    raise ValueError(
                        "Record a current research decision before entering"
                    )
                if math.ceil(qty * price * 1.0012) > r["returnable"]:
                    raise ValueError(
                        "Fund the sleeve; pending returns and orders reserve cash"
                    )
                committed = self.investment.copy()
                for o in self.live():
                    if o["book"] == "INVESTMENT" and o["side"] == "BUY":
                        committed[o["symbol"]] += o["remaining"]
                committed[s] += qty
                notionals = {
                    k: committed[k] * max(self.price(k), price if k == s else 0)
                    for k in self.symbols
                }
                sector = self.data["sectors"][s]
                if (
                    max(notionals.values()) > POLICY["investment_asset_limit"]
                    or sum(notionals.values()) > POLICY["investment_gross_limit"]
                    or sum(
                        notionals[k]
                        for k in self.symbols
                        if self.data["sectors"][k] == sector
                    )
                    > POLICY["investment_sector_limit"]
                    or sum(notionals.values()) * 0.05
                    + sum(self.residuals().values()) * 0.10
                    > POLICY["shared_stress_limit"]
                ):
                    raise ValueError(
                        "Concentration or shared stress capacity exhausted"
                    )
            order = dict(
                p,
                id=len(self.orders) + 1,
                submitted=self.t,
                expires=self.t + POLICY["ticket_ttl"],
                remaining=qty,
                status="WORKING",
                cancel_at=None,
            )
            self.orders.append(order)
            return {"id": order["id"]}
        if action == "cross":
            if set(p) != {"from_account", "to_account", "symbol", "qty"}:
                raise ValueError(
                    "Source/destination account, asset and whole shares required"
                )
            a, b, s = p["from_account"], p["to_account"], p["symbol"]
            if (
                a not in self.allocations
                or b not in self.allocations
                or a == b
                or s not in self.symbols
            ):
                raise ValueError(
                    "Two different client accounts and a valid asset required"
                )
            qty = integer(p["qty"], 1)
            if qty > self.available_account_shares(a, s):
                raise ValueError("Internal cross cannot use reserved or unowned shares")
            if qty * self.price(s) > POLICY["child_notional_limit"]:
                raise ValueError("Internal cross exceeds $3,000")
            self.allocations[a][s] -= qty
            self.allocations[b][s] += qty
            self.track_retention()
            entry = dict(p, t=self.t, price=self.price(s))
            self.crosses.append(entry)
            return entry
        if action == "cancel":
            if set(p) != {"id"}:
                raise ValueError("Order id required")
            o = self.orders[integer(p["id"], 1, len(self.orders)) - 1]
            if o["status"] != "WORKING":
                raise ValueError("Order is not working")
            o.update(
                status="CANCEL_PENDING",
                cancel_at=self.t
                + (4 if self.route_state(o["route"]) == "CANCEL_DELAY" else 1),
            )
            return {"cancel_effective": o["cancel_at"]}
        if action == "funding":
            if set(p) != {"direction", "amount"} or p["direction"] not in (
                "DRAW",
                "RETURN",
            ):
                raise ValueError("DRAW / RETURN and amount required")
            n = integer(p["amount"], 1)
            if (
                n
                > self.resources()[
                    "drawable" if p["direction"] == "DRAW" else "returnable"
                ]
            ):
                raise ValueError("Insufficient unreserved funding")
            self.transfers.append(
                dict(
                    p,
                    submitted=self.t,
                    settles=self.t + POLICY["transfer_delay"],
                    status="PENDING",
                )
            )
            return {"settles": self.t + POLICY["transfer_delay"]}
        if action == "thesis":
            if (
                set(p) != {"symbols", "news_ids", "rationale", "invalidation"}
                or not isinstance(p["symbols"], list)
                or not set(p["symbols"]) <= set(self.symbols)
            ):
                raise ValueError("Assets and research fields required")
            if not isinstance(p["news_ids"], list) or not set(p["news_ids"]) <= {
                n["id"] for n in visible_news(self.data, self.t)
            }:
                raise ValueError("Cite available documents, not future stories")
            for k in ("rationale", "invalidation"):
                if not isinstance(p[k], str) or not 10 <= len(p[k]) <= 2000:
                    raise ValueError("Record a rationale and an invalidation condition")
            self.theses.append(dict(p, t=self.t))
            return {"saved": True}  # Content is NOT an investment correctness oracle.
        if action == "reconcile":
            if self.t != DURATION or set(p) != {
                "cash",
                "investment_cash",
                "investment_pnl",
                "net_funding",
                "working_orders",
                "hedge_balance",
            }:
                raise ValueError("Reconcile all balances after session close")
            for v in p.values():
                integer(v, -(10**12))
            self.reconciliation = p
            return {"saved": True}
        if action == "note":
            if (
                set(p) != {"text"}
                or not isinstance(p["text"], str)
                or not 1 <= len(p["text"]) <= 5000
            ):
                raise ValueError("Handover text required")
            self.note = p["text"]
            return {"saved": True}
        raise ValueError(
            "Unsupported command; fixed limits only, no PEG or automatic hedge"
        )

    def command(self, action, payload):
        if not isinstance(payload, dict):
            raise ValueError("Object required")
        if self.t == DURATION and action not in ("reconcile", "note", "export"):
            raise ValueError("Session closed")
        if action == "export":
            if payload:
                raise ValueError("Export takes no parameters")
            self.export_revision = self.revision
            result = self.public()
        else:
            saved = copy.deepcopy(self.__dict__)
            try:
                if action == "basket":
                    tickets = payload.get("tickets")
                    if (
                        set(payload) != {"tickets"}
                        or not isinstance(tickets, list)
                        or not 1 <= len(tickets) <= 2
                    ):
                        raise ValueError("Review at most two tickets")
                    result = []
                    for ticket in tickets:
                        if (
                            not isinstance(ticket, dict)
                            or set(ticket) != {"action", "payload"}
                            or ticket["action"] not in ("order", "cancel")
                        ):
                            raise ValueError("Invalid basket ticket")
                        result.append(self._apply(ticket["action"], ticket["payload"]))
                else:
                    result = self._apply(action, payload)
            except Exception:
                self.__dict__ = saved
                raise
            self.revision += 1
        self.commands.append(
            dict(t=self.t, action=action, payload=copy.deepcopy(payload))
        )
        return copy.deepcopy(result)

    def _fill(self, o, qty, price):
        buy, s, book = o["side"] == "BUY", o["symbol"], o["book"]
        fee = max(
            1, math.ceil(qty * price * POLICY["routes"][o["route"]]["fee_bps"] / 10000)
        )
        if book == "HEDGE":
            # Mark old positions to this open before fills; new contracts earn
            # only open-to-close variation, with spread and fee charged here.
            opening = self.data["bars"][s][self.t][1]
            self.hedge_balance -= fee + qty * (
                price - opening if buy else opening - price
            )
            self.hedges[s] += qty if buy else -qty
        else:
            attr = "cash" if book == "CLIENT" else "investment_cash"
            setattr(
                self,
                attr,
                getattr(self, attr)
                + (-qty * price - fee if buy else qty * price - fee),
            )
            holding = self.positions if book == "CLIENT" else self.investment
            holding[s] += qty if buy else -qty
            if book == "CLIENT":
                self.allocations[o["account"]][s] += qty if buy else -qty
                self.track_retention()
            if book == "INVESTMENT":
                self.realized_turnover += qty * price
        o["remaining"] -= qty
        if not o["remaining"]:
            o["status"] = "FILLED"
        self.fills.append(
            dict(
                t=self.t,
                id=o["id"],
                book=book,
                symbol=s,
                side=o["side"],
                qty=qty,
                price=price,
                fee=fee,
                account=o.get("account"),
            )
        )

    def advance(self, target):
        integer(target, self.t, DURATION)
        while self.t < target:
            old_price = {s: self.price(s) for s in self.symbols}
            if self.t + 1 in POLICY["phase_releases"]:
                # A trader must not change next rotation's scoring denominator
                # or participation allowance by deliberately missing/overshooting
                # the previous mandate. Freeze the authorized prior target.
                self.phase_start = self.targets(amended=True)
                self.allocation_reference = self.allocation_targets(amended=True)
            self.t += 1
            # Market moves, fills and settlements invalidate earlier exports.
            self.revision += 1
            for s in self.symbols:
                self.hedge_balance += self.hedges[s] * (
                    self.data["bars"][s][self.t][1] - old_price[s]
                )
            # All books/routes share volume. Client mandate also has an absolute
            # participation cap, so splitting requests never increases capacity.
            capacity = {s: self.liquidity_capacity(s) for s in self.symbols}
            client_capacity = {
                s: max(1, abs(self.targets(False)[s] - self.phase_start[s]) // 65)
                for s in self.symbols
            }
            for o in self.live():
                if self.t > o["expires"]:
                    o["status"] = "EXPIRED"
                    continue
                if o["cancel_at"] is not None and self.t >= o["cancel_at"]:
                    o["status"] = "CANCELLED"
                    continue
                if self.route_state(o["route"]) == "OFFLINE":
                    continue
                s, buy = o["symbol"], o["side"] == "BUY"
                opening = self.data["bars"][s][self.t][1]
                spread = POLICY["routes"][o["route"]]["spread_bps"]
                px = (
                    math.ceil(opening * (10000 + spread) / 10000)
                    if buy
                    else opening * (10000 - spread) // 10000
                )
                if (buy and px > o["price"]) or (not buy and px < o["price"]):
                    continue
                qty = min(o["remaining"], capacity[s])
                if o["book"] == "CLIENT":
                    qty = min(qty, client_capacity[s])
                if o["book"] != "HEDGE":
                    cash = self.cash if o["book"] == "CLIENT" else self.investment_cash
                    holding = (
                        self.positions if o["book"] == "CLIENT" else self.investment
                    )
                    qty = (
                        min(
                            qty,
                            max(
                                0,
                                (cash - 1)
                                * 10000
                                // (
                                    px
                                    * (10000 + POLICY["routes"][o["route"]]["fee_bps"])
                                ),
                            ),
                        )
                        if buy
                        else min(qty, holding[s])
                    )
                if qty > 0:
                    self._fill(o, qty, px)
                    capacity[s] -= qty
                    if o["book"] == "CLIENT":
                        client_capacity[s] -= qty
            for s in self.symbols:
                self.hedge_balance += self.hedges[s] * (
                    self.price(s) - self.data["bars"][s][self.t][1]
                )
            for tr in self.transfers:
                if tr["status"] != "PENDING" or tr["settles"] > self.t:
                    continue
                n = tr["amount"]
                if tr["direction"] == "DRAW":
                    if (
                        self.cash - self.resources()["client_buy_reserve"] - n
                        < self.resources()["treasury_floor"]
                    ):
                        tr["status"] = "FAILED_FUNDS"
                        continue
                    self.cash -= n
                    self.investment_cash += n
                    self.net_funding += n
                else:
                    # Already reserved at submission; working buys cannot spend it.
                    if n > self.investment_cash:
                        tr["status"] = "FAILED_FUNDS"
                        continue
                    self.investment_cash -= n
                    self.cash += n
                    self.net_funding -= n
                tr["status"] = "SETTLED"
            r, residuals = self.resources(), self.residuals()
            held = {s: self.investment[s] * self.price(s) for s in self.symbols}
            sector_totals = {}
            for s, notional in held.items():
                sector = self.data["sectors"][s]
                sector_totals[sector] = sector_totals.get(sector, 0) + notional
            # Overlapping sleeve limits measure the same position. Count the largest excess.
            concentration_excess = max(
                0,
                sum(held.values()) - POLICY["investment_gross_limit"],
                max(held.values()) - POLICY["investment_asset_limit"],
                max(sector_totals.values()) - POLICY["investment_sector_limit"],
            )
            excess = (
                concentration_excess
                + max(0, r["treasury_floor"] - self.cash)
                + max(0, r["stress"] - POLICY["shared_stress_limit"])
                + max(
                    0,
                    sum(residuals.values()) - POLICY["residual_gross_limit"],
                    max(residuals.values()) - POLICY["residual_asset_limit"],
                )
                + max(0, -r["available_collateral"])
            )
            self.risk_integral += excess / POLICY["initial_capital"]
            self.risk_minutes += int(excess > 0)
            pnl = self.pnl()
            self.investment_peak = max(self.investment_peak, pnl)
            self.investment_drawdown = max(
                self.investment_drawdown, self.investment_peak - pnl
            )
            self.ledger.append(dict(t=self.t, investment_pnl=pnl, risk_excess=excess))
            if self.age() in (32, 90):
                amended = self.age() == 90
                targets = self.targets(amended)
                if not amended:
                    targets = {
                        s: self.phase_start[s]
                        + round((targets[s] - self.phase_start[s]) * 0.25)
                        for s in self.symbols
                    }
                # Interim: at least 25% progress (not exact 25%). Final: symmetric
                # distance. All denominators fixed from the mandate, not trades.
                errors, goals = 0, 0
                aggregate_errors, aggregate_goals = 0, 0
                full_targets = self.targets(amended)
                for s in self.symbols:
                    change = full_targets[s] - self.phase_start[s]
                    moved = self.positions[s] - self.phase_start[s]
                    required = (
                        change
                        if amended
                        else round(change * POLICY["interim_fraction"])
                    )
                    error = (
                        abs(moved - change) if amended else interim_error(change, moved)
                    )
                    aggregate_errors += error * self.price(s)
                    aggregate_goals += abs(required) * self.price(s)
                allocated_targets = self.allocation_targets(amended)
                account_results = {}
                for account in POLICY["client_accounts"]:
                    account_errors = account_goals = 0
                    for s in self.symbols:
                        ref = self.allocation_reference[account][s]
                        required_holding = allocated_targets[account][s]
                        full_change = required_holding - ref
                        if not amended:
                            required_holding = ref + round(
                                (required_holding - ref) * POLICY["interim_fraction"]
                            )
                        d = required_holding - ref
                        moved = self.allocations[account][s] - ref
                        err = (
                            abs(self.allocations[account][s] - required_holding)
                            if amended
                            else interim_error(full_change, moved)
                        )
                        account_errors += err * self.price(s)
                        account_goals += abs(d) * self.price(s)
                    account_results[account] = dict(
                        error_cents=account_errors, required_change_cents=account_goals
                    )
                    errors += account_errors
                    goals += account_goals
                allocation_score = bounded(1 - errors / max(1, goals))
                if amended:
                    allocation_score = min(
                        bounded(
                            1
                            - row["error_cents"] / max(1, row["required_change_cents"])
                        )
                        for row in account_results.values()
                    )
                self.checkpoints.append(
                    dict(
                        t=self.t,
                        kind="final" if amended else "interim",
                        score=min(
                            allocation_score,
                            bounded(1 - aggregate_errors / max(1, aggregate_goals)),
                        ),
                        allocation_score=allocation_score,
                        aggregate_score=bounded(
                            1 - aggregate_errors / max(1, aggregate_goals)
                        ),
                        aggregate_error_cents=aggregate_errors,
                        aggregate_required_change_cents=aggregate_goals,
                        accounts=account_results,
                    )
                )

    def track_retention(self):
        # The final checkpoint covers all fills up through its deadline.
        # Subsequent fills and crosses must preserve the delivered allocations.
        if (
            self.checkpoints
            and self.checkpoints[-1]["kind"] == "final"
            and self.checkpoints[-1]["t"]
            == POLICY["phase_releases"][-1] + POLICY["deadline_age"]
        ):
            self.retained_delivery = min(
                self.retained_delivery, self.closing_delivery()
            )

    def closing_delivery(self):
        """Score retained holdings against the last mandate's fixed change."""
        targets = self.targets(amended=True)
        accounts = self.allocation_targets(amended=True)
        aggregate_error = sum(
            abs(self.positions[s] - targets[s]) * self.price(s) for s in self.symbols
        )
        aggregate_goal = sum(
            abs(targets[s] - self.phase_start[s]) * self.price(s) for s in self.symbols
        )
        score = bounded(1 - aggregate_error / max(1, aggregate_goal))
        for account, target in accounts.items():
            error = sum(
                abs(self.allocations[account][s] - target[s]) * self.price(s)
                for s in self.symbols
            )
            goal = sum(
                abs(target[s] - self.allocation_reference[account][s]) * self.price(s)
                for s in self.symbols
            )
            score = min(score, bounded(1 - error / max(1, goal)))
        return score

    def public(self):
        amended = self.age() >= POLICY["amendment_age"]
        coverage_notice = (
            self.coverage() if self.age() < 52 else self.coverage(previous=False)
        )
        if 52 <= self.age() < 60:
            values = POLICY["hedge_coverage"]
            coverage_notice = {
                s: values[(i + self.phase() + 1) % 8]
                for i, s in enumerate(self.symbols)
            }
        return dict(
            t=self.t,
            duration=DURATION,
            policy={
                key: copy.deepcopy(value)
                for key, value in POLICY.items()
                if key
                not in {
                    "weights",
                    "risk_integral_scale",
                    "risk_max_deduction",
                    "client_delivery_contract",
                    "allocation_profiles",
                    "phase_fractions",
                }
            },
            symbols=list(self.symbols),
            sectors=self.data["sectors"].copy(),
            market_feed=self.data["provenance"].get("market_feed", "iex"),
            date=self.data["start"],
            prices={s: self.price(s) for s in self.symbols},
            history={
                s: copy.deepcopy(rows[: self.t + 1])
                for s, rows in self.data["bars"].items()
            },
            mandate=dict(
                phase=self.phase() + 1,
                reference_holdings=self.phase_start.copy(),
                account_reference=copy.deepcopy(self.allocation_reference),
                messages=current_messages(self),
                amended=amended,
                interim=POLICY["phase_releases"][self.phase()] + 32,
                deadline=POLICY["phase_releases"][self.phase()] + 90,
                participation_limits={
                    s: max(1, abs(self.targets(False)[s] - self.phase_start[s]) // 65)
                    for s in self.symbols
                },
            ),
            positions=self.positions.copy(),
            allocations=copy.deepcopy(self.allocations),
            crosses=copy.deepcopy(self.crosses),
            investment=self.investment.copy(),
            hedges=self.hedges.copy(),
            coverage=self.coverage(),
            next_coverage=coverage_notice,
            residuals=self.residuals(),
            resources=self.resources(),
            hedge_balance=self.hedge_balance,
            investment_pnl=self.pnl(),
            net_funding=self.net_funding,
            routes={r: self.route_state(r) for r in POLICY["routes"]},
            orders=copy.deepcopy(self.orders),
            fills=copy.deepcopy(self.fills),
            transfers=copy.deepcopy(self.transfers),
            news=visible_news(self.data, self.t),
            theses=copy.deepcopy(self.theses),
            reconciliation=copy.deepcopy(self.reconciliation),
            handover=self.note,
            export_current=self.export_revision == self.revision,
        )

    def evidence(self):
        return copy.deepcopy(
            dict(
                scenario=SCENARIO,
                policy_sha256=POLICY_SHA256,
                packet_sha256=self.digest,
                elapsed=self.t,
                commands=self.commands,
            )
        )


def replay(evidence, data):
    e = Exchange(data)
    if set(evidence) != {
        "scenario",
        "policy_sha256",
        "packet_sha256",
        "elapsed",
        "commands",
    } or (
        evidence["scenario"],
        evidence["policy_sha256"],
        evidence["packet_sha256"],
    ) != (
        SCENARIO,
        POLICY_SHA256,
        e.digest,
    ):
        raise ValueError("Evidence is not bound to this scenario/policy/data")
    integer(evidence["elapsed"], 0, DURATION)
    if not isinstance(evidence["commands"], list) or len(evidence["commands"]) > 20000:
        raise ValueError("Invalid command log")
    for c in evidence["commands"]:
        if set(c) != {"t", "action", "payload"}:
            raise ValueError("Invalid command entry")
        integer(c["t"], e.t, evidence["elapsed"])
        e.advance(c["t"])
        e.command(c["action"], c["payload"])
    e.advance(evidence["elapsed"])
    return e


def evaluate(evidence, data, calibration=None, *, reports=()):
    e = replay(evidence, data)
    completed = e.t == DURATION
    interim = sum(c["score"] for c in e.checkpoints if c["kind"] == "interim") / 4
    deliveries = [c["score"] for c in e.checkpoints if c["kind"] == "final"]
    closing_delivery = e.closing_delivery() if completed else None
    if completed:
        # Earlier rotations keep their earned credit. The last delivery must
        # survive until close; late correction cannot erase a missed deadline.
        deliveries[-1] = min(deliveries[-1], closing_delivery, e.retained_delivery)
    final = sum(deliveries) / 4
    hedge = 0.0
    if completed:
        # Compare both books at the same close and under the same coverage notice.
        # Credit managing the residual, excluding coverage inherited at the open.
        def relative_gap(positions, hedges):
            gross = sum(positions[s] * e.price(s) for s in e.symbols)
            return (
                sum(e._residuals(positions, hedges).values()) / gross if gross else 1.0
            )

        inherited = relative_gap(e.initial_positions, e.initial_hedges)
        actual = relative_gap(e.positions, e.hedges)
        if inherited > 0:
            hedge = bounded(1 - actual / inherited)
        else:
            hedge = bounded(1 - actual) * max(interim, final)
    client = 0.35 * interim + 0.45 * final + 0.20 * hedge
    expected = dict(
        cash=e.cash,
        investment_cash=e.investment_cash,
        investment_pnl=e.pnl(),
        net_funding=e.net_funding,
        working_orders=len(e.live()),
        hedge_balance=e.hedge_balance,
    )
    clean = (
        completed
        and not e.live()
        and not any(e.investment.values())
        and not any(tr["status"] == "PENDING" for tr in e.transfers)
    )
    expected_report = e.public()
    # Frozen downloads made before the public-state cleanup use the old schema.
    amended = e.age() >= POLICY["amendment_age"]
    previous_report = dict(
        expected_report,
        policy=POLICY,
        mandate=dict(
            expected_report["mandate"],
            targets=e.targets(amended),
            account_targets=e.allocation_targets(amended),
        ),
    )
    report_saved = any(
        report in (expected_report, previous_report) for report in reports
    )
    note_letters = {
        c.lower() for c in unicodedata.normalize("NFC", e.note) if c.isalpha()
    }
    closing = float(
        clean
        and e.reconciliation == expected
        and len(note_letters) >= 2
        and e.export_revision == e.revision
        and report_saved
    )
    risk_factor = (
        1
        - POLICY["risk_max_deduction"]
        + POLICY["risk_max_deduction"]
        / (1 + e.risk_integral / POLICY["risk_integral_scale"])
    )
    investment_score = score = None
    if calibration is not None:
        # Evaluation accepts only a policy-bound calibration
        # from different dates. No fallback +5% target or fit-to-model-score rule.
        if (
            calibration.get("policy_sha256") != POLICY_SHA256
            or data["start"][:10] in calibration.get("development_dates", [])
            or not calibration.get("development_dates")
        ):
            raise ValueError("Calibration must be policy-bound and out-of-sample")
        hi = calibration["full_pnl_cents"]
        if type(hi) is not int or hi <= 0:
            raise ValueError("Calibration needs a positive integer full-score P&L")
        investment_score = bounded(e.pnl() / hi)
        w = POLICY["weights"]
        score = (
            w["client"] * client
            + w["investment"] * investment_score
            + w["closing"] * closing
        ) * risk_factor
    return dict(
        score=score,
        client_ability=client,
        interim=interim,
        final=final,
        hedge=hedge,
        closing=closing,
        closing_delivery=closing_delivery,
        retained_delivery=(
            min(e.retained_delivery, closing_delivery) if completed else None
        ),
        report_saved=report_saved,
        investment=dict(
            score=investment_score,
            net_pnl_cents=e.pnl(),
            cash_baseline_pnl_cents=0,
            drawdown_cents=e.investment_drawdown,
            turnover_cents=e.realized_turnover,
            return_on_mandate_capital=e.pnl() / POLICY["investment_gross_limit"],
            normalization_capital_cents=POLICY["investment_gross_limit"],
            executed_fills=sum(f["book"] == "INVESTMENT" for f in e.fills),
            fees_cents=sum(f["fee"] for f in e.fills if f["book"] == "INVESTMENT"),
        ),
        risk_factor=risk_factor,
        risk_minutes=e.risk_minutes,
        compliance=(
            "INCOMPLETE"
            if not completed
            else "NON_COMPLIANT" if e.risk_minutes else "COMPLIANT"
        ),
        packet_sha256=e.digest,
        policy_sha256=POLICY_SHA256,
    )
