"""A small neural network that forecasts the 48 half hours of a day at once.

It predicts a correction to a starting guess: the operator forecast, or the typical
day where there is no operator forecast (before October 2018). Inputs come from
features.build, so they hold only what was known when the day was planned.

PyTorch is needed only to fit; it is in the optional "nn" dependency group.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import numpy as np

from nz_battery import features, holidays
from nz_battery.baselines import Days, from_slots, to_slots

OPERATOR_FROM = date(2018, 10, 21)  # the first day with an operator forecast
LAG = 2
BLOCKS = ("operator", "operator_error", "price_lag", "price_week_before", "typical")
OPERATOR, ERROR, TYPICAL = 0, 1, 4
SEEDS = (0, 1, 2)
VALID_SHARE = 0.1  # the latest known days, used to decide when to stop
EPOCHS, PATIENCE = 200, 15


@dataclass(frozen=True)
class Rows:
    """One row for each delivery day of one grid point."""

    days: np.ndarray  # datetime64[D]
    prices: np.ndarray  # (days, blocks, 48) in NZD per MWh
    calendar: np.ndarray  # (days, 11): weekday, holiday, season, has operator
    target: np.ndarray  # (days, 48)


def fill(slots: np.ndarray) -> np.ndarray:
    """A half hour the day did not have takes the one before it."""
    out = slots.copy()
    for k in range(48):
        if np.isnan(out[k]):
            out[k] = out[k - 1] if k else out[~np.isnan(out)][0]
    return out


def day_rows(actual: Days, operator: Days, first: date, last: date) -> Rows:
    """Inputs and targets of every day from first to last that has what it needs."""
    tables = []
    if first < OPERATOR_FROM:
        # features.build asks for an operator forecast to keep a day. Without the
        # operator inputs it only checks that one is there, so the prices stand in.
        until = min(last, OPERATOR_FROM - timedelta(days=1))
        early = {d: v for d, v in actual.items() if d < OPERATOR_FROM}
        tables.append(
            features.build(actual, early, first, until, lag=LAG, use_operator=False)
        )
    if last >= OPERATOR_FROM:
        since = max(first, OPERATOR_FROM)
        tables.append(
            features.build(actual, operator, since, last, lag=LAG, use_operator=True)
        )
    days: list[date] = []
    prices, calendar, target = [], [], []
    for table in tables:
        for day, x, y in zip(table.days, table.x, table.y, strict=True):
            columns = dict(zip(table.names, x.T, strict=True))
            has = "operator" in columns
            blocks = [
                fill(to_slots(columns[name], day)) if name in columns else np.zeros(48)
                for name in BLOCKS
            ]
            angle = 2 * np.pi * day.timetuple().tm_yday / 365.25
            flags = [
                *np.eye(7)[day.weekday()],
                float(day in holidays.public_holidays(day.year)),
                np.sin(angle),
                np.cos(angle),
                float(has),
            ]
            days.append(day)
            prices.append(blocks)
            calendar.append(flags)
            target.append(fill(to_slots(y, day)))
    return Rows(
        np.array(days, dtype="datetime64[D]"),
        np.array(prices, dtype=np.float32),
        np.array(calendar, dtype=np.float32),
        np.array(target, dtype=np.float32),
    )


def scale_of(target: np.ndarray) -> tuple[float, float]:
    middle = float(np.median(target))
    return middle, float(np.median(np.abs(target - middle))) or 1.0


def inputs(
    rows: Rows, keep: np.ndarray, middle: float, scale: float, node: int, nodes: int
) -> tuple[np.ndarray, np.ndarray]:
    """Network inputs and the starting guess, both squeezed like the target."""
    prices, calendar = rows.prices[keep], rows.calendar[keep]
    squeezed = np.arcsinh((prices - middle) / scale)
    squeezed[:, ERROR] = np.arcsinh(prices[:, ERROR] / scale)
    has = calendar[:, -1:]
    squeezed[:, [OPERATOR, ERROR]] *= has[:, :, None]
    base = np.where(has > 0, squeezed[:, OPERATOR], squeezed[:, TYPICAL])
    point = np.zeros((len(prices), nodes), dtype=np.float32)
    point[:, node] = 1
    x = np.hstack([squeezed.reshape(len(prices), -1), calendar, point])
    return x.astype(np.float32), base.astype(np.float32)


def quarters(first: date, last: date) -> list[date]:
    """The days on which the network is fitted again."""
    out, day = [], date(first.year, 3 * ((first.month - 1) // 3) + 1, 1)
    while day <= last:
        out.append(day)
        month = day.month + 3
        day = date(day.year + (month > 12), (month - 1) % 12 + 1, 1)
    return out


# Inputs, the target minus the starting guess, and the starting guess itself.
Data = tuple[np.ndarray, np.ndarray, np.ndarray]
CAP = 10.0  # a price gap counts for at most this many usual daily spreads


def pair_loss(guess: Any, target: Any) -> Any:
    """How badly a forecast orders the half hours of each day, weighted by the money.

    guess and target are torch tensors of shape (days, 48) in squeezed units. Every
    pair of half hours counts: wrong when the forecast puts the dearer one lower,
    and it weighs the real price gap between them, in usual daily spreads up to CAP.
    A battery earns the gap between the hours it sells in and the hours it buys in,
    so getting a wide pair the wrong way round costs more than a narrow one.
    """
    import torch as installed

    torch: Any = installed
    real = torch.sinh(target)  # the price in usual spreads, from the squeezed value
    gap = real[:, :, None] - real[:, None, :]
    weight = gap.abs().clamp(max=CAP)
    wrong = torch.nn.functional.softplus(
        -torch.sign(gap) * (guess[:, :, None] - guess[:, None, :])
    )
    return (weight * wrong).sum() / weight.sum().clamp(min=1e-9)


def train(
    learn: Data,
    check: Data,
    width: int,
    huber: bool,
    seed: int,
    pairs: float = 0.0,
) -> Callable[[np.ndarray], np.ndarray]:
    """Fit until the loss on the check days stops improving.

    With pairs above zero the loss is the usual error plus pairs times pair_loss.
    """
    import torch as installed

    torch: Any = installed  # its own type hints are not needed here
    torch.manual_seed(seed)
    error_of: Any = torch.nn.HuberLoss() if huber else torch.nn.MSELoss()

    def loss_of(out: Any, y: Any, start: Any) -> Any:
        loss = error_of(out, y)
        if pairs:
            loss = loss + pairs * pair_loss(out + start, y + start)
        return loss

    x, y, start = (torch.from_numpy(a) for a in learn)
    check_x, check_y, check_start = (torch.from_numpy(a) for a in check)
    model = torch.nn.Sequential(
        torch.nn.Linear(x.shape[1], width),
        torch.nn.ReLU(),
        torch.nn.Dropout(0.2),
        torch.nn.Linear(width, width),
        torch.nn.ReLU(),
        torch.nn.Dropout(0.2),
        torch.nn.Linear(width, 48),
    )
    with torch.no_grad():  # start from the starting guess, with no correction
        model[-1].weight.zero_()
        model[-1].bias.zero_()
    step = torch.optim.Adam(model.parameters(), lr=1e-3, weight_decay=1e-4)
    batch = 64 if len(x) < 5000 else 256
    best, kept, since = float("inf"), None, 0
    for _ in range(EPOCHS):
        model.train()
        for part in torch.randperm(len(x)).split(batch):
            step.zero_grad()
            loss_of(model(x[part]), y[part], start[part]).backward()
            step.step()
        model.eval()
        with torch.no_grad():
            error = float(loss_of(model(check_x), check_y, check_start))
        if error < best - 1e-5:
            best, since = error, 0
            kept = {k: v.clone() for k, v in model.state_dict().items()}
        else:
            since += 1
            if since == PATIENCE:
                break
    if kept is not None:
        model.load_state_dict(kept)
    model.eval()

    def predict(rows: np.ndarray) -> np.ndarray:
        with torch.no_grad():
            return np.asarray(model(torch.from_numpy(rows)).numpy())

    return predict


def thinned(days: np.ndarray, share: float) -> np.ndarray:
    """True for about `share` of the days, spread evenly through the years.

    A day is in or out the same way for every grid point, and the days kept at a
    smaller share are also kept at a larger one.
    """
    spread = (days.astype("datetime64[D]").astype(np.int64) * 2654435761) % 2**32
    return np.asarray(spread < share * 2**32)


def assemble(
    tables: dict[str, Rows],
    target: str,
    since: date,
    until: date,
    share: float = 1.0,
) -> tuple[Data, Data]:
    """Rows of every grid point known by `until`, split into learning and checking.

    The check days are the latest ones, by the dates of the target grid point. Only
    the learning days are thinned to `share`; the check days stay whole.
    """
    start, end = np.datetime64(since), np.datetime64(until)
    mine = tables[target].days
    mine = mine[(mine >= start) & (mine <= end)]
    if len(mine) < 30:
        raise ValueError(f"only {len(mine)} days to fit on by {until}")
    cut = mine[int(len(mine) * (1 - VALID_SHARE))]
    parts: dict[bool, list[Data]] = {False: [], True: []}
    for node, name in enumerate(sorted(tables)):
        rows = tables[name]
        known = (rows.days >= start) & (rows.days <= end)
        if not known.any():
            continue
        middle, scale = scale_of(rows.target[known])
        for checking in (False, True):
            keep = known & ((rows.days >= cut) == checking)
            if not checking:
                keep &= thinned(rows.days, share)
            x, base = inputs(rows, keep, middle, scale, node, len(tables))
            y = np.arcsinh((rows.target[keep] - middle) / scale) - base
            parts[checking].append((x, y.astype(np.float32), base))
    learn, check = (
        (
            np.vstack([x for x, _, _ in p]),
            np.vstack([y for _, y, _ in p]),
            np.vstack([b for _, _, b in p]),
        )
        for p in (parts[False], parts[True])
    )
    return learn, check


def walk_forward(
    tables: dict[str, Rows],
    target: str,
    since: date,
    first: date,
    last: date,
    *,
    width: int,
    huber: bool,
    cache: Path,
    share: float = 1.0,
    pairs: float = 0.0,
) -> dict[date, np.ndarray]:
    """Forecasts of the target grid point for first to last.

    Each quarter's networks are fitted on what was known when the plan for its first
    day was made. Finished quarters are kept on disk, so a stopped run carries on.
    With pairs above zero the loss also counts how well each day's half hours are
    put in order (see pair_loss).
    """
    rows = tables[target]
    node = sorted(tables).index(target)
    made: dict[date, np.ndarray] = {}
    starts = quarters(first, last)
    for number, start in enumerate(starts):
        path = cache / f"{start:%Y%m}.npz"
        if not path.exists():
            end = starts[number + 1] if number + 1 < len(starts) else None
            keep = rows.days >= np.datetime64(max(start, first))
            keep &= rows.days <= np.datetime64(last)
            if end:
                keep &= rows.days < np.datetime64(end)
            known_until = start - timedelta(days=LAG)
            learn, check = assemble(tables, target, since, known_until, share)
            used = (rows.days >= np.datetime64(since)) & (
                rows.days <= np.datetime64(known_until)
            )
            middle, scale = scale_of(rows.target[used])
            x, base = inputs(rows, keep, middle, scale, node, len(tables))
            guesses = [
                np.sinh(train(learn, check, width, huber, seed, pairs)(x) + base)
                * scale
                + middle
                for seed in SEEDS
            ]
            cache.mkdir(parents=True, exist_ok=True)
            partial = cache / f"{start:%Y%m}.partial.npz"
            arrays: dict[str, Any] = {
                str(day): from_slots(slots, day.item())
                for day, slots in zip(rows.days[keep], np.mean(guesses, 0), strict=True)
            }
            np.savez(partial, **arrays)
            partial.replace(path)
            print(f"{cache.name}: {start:%Y-%m} done", flush=True)
        with np.load(path) as saved:
            made |= {date.fromisoformat(k): saved[k] for k in saved.files}
    return made
