"""Plan when a battery charges and discharges over one day, given prices."""

from dataclasses import dataclass

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp

HOURS = 0.5  # length of a trading period
TOLERANCE = 1e-6


@dataclass(frozen=True)
class Battery:
    """Values and their sources are in docs/evaluation_plan.md."""

    power_mw: float = 1.0
    energy_mwh: float = 2.0
    efficiency: float = 0.85  # round trip, split evenly between the two ways
    cycles_per_day: float = 1.0
    cycle_cost: float = 0.0  # NZD per MWh sent out


@dataclass(frozen=True)
class Plan:
    charge: np.ndarray  # MW taken from the grid in each half hour
    discharge: np.ndarray  # MW sent to the grid in each half hour


def plan(
    prices: np.ndarray,
    battery: Battery,
    *,
    start_mwh: float = 0.0,
    used_mwh: float = 0.0,
) -> Plan:
    """The most profitable plan if these prices came true.

    It ends empty. It starts with start_mwh stored, having already taken used_mwh out
    of the store today (both zero when planning a whole day). It never charges and
    discharges in the same half hour: that only pays when prices are negative, and
    then needs on/off variables.
    """
    if not np.isfinite(prices).all():
        raise ValueError("prices must be finite numbers")
    cost = _cost(prices, battery)
    start = min(max(start_mwh, 0.0), battery.energy_mwh)
    left = max(battery.cycles_per_day * battery.energy_mwh - used_mwh, start)
    return _one_way(cost, battery, start, left)


def careful_plan(
    futures: np.ndarray,
    battery: Battery,
    *,
    caution: float = 0.5,
    tail: float = 0.1,
) -> Plan:
    """A whole-day plan that gives up some average money to do better on bad days.

    futures: one row of prices for each way the day could turn out. The plan
    maximises (1 - caution) x the average revenue over all rows plus caution x the
    average revenue over the worst `tail` share of rows.
    """
    if not np.isfinite(futures).all():
        raise ValueError("prices must be finite numbers")
    count = len(futures)
    costs = np.array([_cost(prices, battery) for prices in futures])
    # Extra variables: a revenue level (eta), then how far each row falls short of
    # it. This is the usual linear form of the average of the worst share.
    extra_cost = np.concatenate([[-caution], np.full(count, caution / (tail * count))])
    short = np.hstack([np.ones((count, 1)), -np.eye(count)])
    return _one_way(
        (1 - caution) * costs.mean(axis=0),
        battery,
        0.0,
        battery.cycles_per_day * battery.energy_mwh,
        extra_cost=extra_cost,
        extra_lowest=np.concatenate([[-np.inf], np.zeros(count)]),
        extra_rows=(costs, short),
    )


def revenue(made: Plan, prices: np.ndarray, battery: Battery) -> float:
    """NZD earned by a plan at these prices, after any cycling cost."""
    sent = HOURS * made.discharge
    taken = HOURS * made.charge
    return float(prices @ (sent - taken) - battery.cycle_cost * sent.sum())


def _cost(prices: np.ndarray, battery: Battery) -> np.ndarray:
    """What each MW of charge and of discharge costs, one half hour each."""
    return np.asarray(HOURS * np.concatenate([prices, battery.cycle_cost - prices]))


def _one_way(
    cost: np.ndarray,
    battery: Battery,
    start: float,
    left: float,
    **extra: object,
) -> Plan:
    """Solve, and add on/off switches only if the plain answer overlaps."""
    made = _solve(cost, battery, start, left, one_way_at_a_time=False, **extra)  # type: ignore[arg-type]
    if np.any((made.charge > TOLERANCE) & (made.discharge > TOLERANCE)):
        made = _solve(cost, battery, start, left, one_way_at_a_time=True, **extra)  # type: ignore[arg-type]
    return made


def _solve(
    cost: np.ndarray,
    battery: Battery,
    start: float,
    left: float,
    *,
    one_way_at_a_time: bool,
    extra_cost: np.ndarray | None = None,
    extra_lowest: np.ndarray | None = None,
    extra_rows: tuple[np.ndarray, np.ndarray] | None = None,
) -> Plan:
    """Variables: charge (n), discharge (n), on/off switches, then any extras.

    extra_rows: (on the flows, on the extras), each row held at or below zero.
    """
    n, power = len(cost) // 2, battery.power_mw
    one_way = battery.efficiency**0.5
    identity, none = np.eye(n), np.zeros((n, n))
    switches = n if one_way_at_a_time else 0
    extra_cost = np.empty(0) if extra_cost is None else extra_cost
    extra_lowest = np.empty(0) if extra_lowest is None else extra_lowest
    more = len(extra_cost)

    def row(charge: np.ndarray, discharge: np.ndarray) -> np.ndarray:
        block = np.hstack([charge, discharge])
        return np.hstack([block, np.zeros((len(block), switches + more))])

    running = np.tril(np.ones((n, n))) * HOURS
    # Bounds on the change in stored energy since the first half hour.
    lowest = np.full(n, -start)
    highest = np.full(n, battery.energy_mwh - start)
    highest[-1] = -start  # end the day empty
    taken_out = row(np.zeros((1, n)), np.full((1, n), HOURS / one_way))
    constraints = [
        LinearConstraint(row(running * one_way, -running / one_way), lowest, highest),
        LinearConstraint(taken_out, -np.inf, left),
    ]
    if one_way_at_a_time:
        unused = np.zeros((n, more))
        charge_only = np.hstack([identity, none, -power * identity, unused])
        discharge_only = np.hstack([none, identity, power * identity, unused])
        constraints += [
            LinearConstraint(charge_only, -np.inf, 0),
            LinearConstraint(discharge_only, -np.inf, power),
        ]
    if extra_rows is not None:
        flows, extras = extra_rows
        unused = np.zeros((len(flows), switches))
        constraints.append(
            LinearConstraint(np.hstack([flows, unused, extras]), -np.inf, 0)
        )
    result = milp(
        np.concatenate([cost, np.zeros(switches), extra_cost]),
        constraints=constraints,
        bounds=Bounds(
            np.concatenate([np.zeros(2 * n + switches), extra_lowest]),
            np.concatenate(
                [np.full(2 * n, power), np.ones(switches), np.full(more, np.inf)]
            ),
        ),
        integrality=np.concatenate(
            [np.zeros(2 * n), np.ones(switches), np.zeros(more)]
        ),
        options={"mip_rel_gap": 0},
    )
    if not result.success:
        raise RuntimeError(f"no plan found: {result.message}")
    flows_found = np.clip(result.x[: 2 * n], 0, power)
    return Plan(flows_found[:n], flows_found[n:])
