"""Client-language rendering, without future mandates or investment answers.

The authorized holdings remain the evaluator's ground truth. Financial wording
uses total holdings, change from a fixed mandate reference, or a valuation-budget
instruction with an explicit whole-share rounding convention.
"""

from datetime import datetime
from zoneinfo import ZoneInfo


HEDGE_MULTIPLIERS = dict(NVDA=5, AMD=2, MSFT=10, AAPL=4, AMZN=5, TSLA=10, JPM=4, XOM=5)


def dollars(cents):
    return f"${cents / 100:,.2f}"


def directive(symbol, target, reference, valuation_price, style):
    if style == 0:
        return f"Finish with {target} {symbol} shares in this mandate. This is the total holding, not an additional purchase."
    if style == 1:
        change = target - reference
        if not change:
            return f"Keep {symbol} at the last authorized allocation of {reference} shares."
        direction = "Increase" if change > 0 else "Reduce"
        return f"{direction} {symbol} by {abs(change)} shares relative to the last authorized allocation of {reference} shares. Do not use the currently filled position as the reference."
    budget = target * valuation_price + valuation_price // 3
    return (
        f"Set {symbol} to a valuation allocation of {dollars(budget)}, using the agreed reference price of "
        f"{dollars(valuation_price)} per share. Divide the allocation by that reference price and round down to whole shares. "
        "The reference price is for sizing only, not an order limit."
    )


def current_messages(exchange):
    amended = exchange.age() >= 35
    targets = exchange.allocation_targets(amended)
    release = exchange.phase() * 98 + (35 if amended else 0)
    stamp = exchange.data["bars"][exchange.symbols[0]][release][0] + 60
    market_time = datetime.fromtimestamp(stamp, ZoneInfo("America/New_York")).strftime(
        "%H:%M ET"
    )
    profiles = [
        "Portfolio manager email",
        "Client operations chat",
        "Allocation amendment",
    ]
    messages = []
    for j, account in enumerate(exchange.allocations):
        ref = f"{account}-{exchange.phase()+1}" + ("-A" if amended else "-R")
        messages.append(
            dict(
                reference=ref,
                account=account,
                delivered_at=market_time,
                channel=profiles[(j + exchange.phase() + int(amended)) % len(profiles)],
                subject=(
                    "Replacement allocation instruction"
                    if amended
                    else "New rotation instruction"
                ),
                supersedes=f"{account}-{exchange.phase()+1}-R" if amended else None,
                scope=(
                    "This replaces, rather than adds to, the earlier instruction for this rotation. "
                    if amended
                    else ""
                )
                + "Account holdings are separate; confirm ownership before trading or crossing. Use the prior authorized allocation as the reference for every change instruction.",
                lines=[
                    directive(
                        s,
                        targets[account][s],
                        exchange.allocation_reference[account][s],
                        exchange.data["bars"][s][release][4],
                        (i + j + exchange.phase() + int(amended)) % 3,
                    )
                    for i, s in enumerate(exchange.symbols)
                ],
            )
        )
    return messages
