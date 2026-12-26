"""Turn simulated seasons into training examples."""

import random

import numpy as np

from twin.physics import Zone
from twin.policies import Threshold, control_climate
from twin.weather import WeatherSeries

HORIZON_H = 6
FEATURES = [
    "vwc",
    "kc",
    "hour_sin",
    "hour_cos",
    "mean_temp",
    "mean_radiation",
    "hours_ahead",
]
NOISE = 0.25


def features(
    vwc: float, kc: float, hour: float, temp: list, radiation: list
) -> np.ndarray:
    """One row per hour ahead: the same function serves training and production."""
    angle = 2 * np.pi * hour / 24
    return np.array(
        [
            [
                vwc,
                kc,
                np.sin(angle),
                np.cos(angle),
                np.mean(temp[:h]),
                np.mean(radiation[:h]),
                h,
            ]
            for h in range(1, len(temp) + 1)
        ]
    )


def simulate_season(weather: WeatherSeries, crop: dict, seed: int) -> list[dict]:
    """Run one season and log it every 30 minutes."""
    rng = random.Random(seed)
    zone = Zone(kc=crop["kc"] * rng.uniform(0.85, 1.15), area_m2=20)
    policy, log = None, []
    for minute in range((weather.hours - HORIZON_H - 1) * 60):
        now = minute * 60.0
        if minute % (3 * 1440) == 0:
            policy = Threshold(rng.uniform(14, 27), rng.uniform(29, 35))
        now_weather = weather.at(now)
        control_climate(zone, crop, now_weather, now / 3600 % 24)
        measured = rng.gauss(zone.vwc, NOISE)
        zone.actuators["valve"] = policy(zone, measured, now)
        zone.step(now_weather, 60)
        if minute % 30 == 0:
            log.append(
                {
                    "now": now,
                    "vwc": measured,
                    "truth": zone.vwc,
                    "kc": crop["kc"],
                    "liters": zone.liters_total,
                    "transit": zone.in_transit_mm,
                }
            )
    return log


def examples(
    weather: WeatherSeries, log: list[dict]
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Keep only windows without irrigation: 'what happens if I do nothing?'"""
    rows, targets, groups = [], [], []
    steps = 2 * HORIZON_H
    for i in range(4, len(log) - steps):
        start = log[i]
        if log[i + steps]["liters"] > log[i - 4]["liters"]:
            continue
        outlook = weather.outlook(start["now"], HORIZON_H)
        rows.append(
            features(start["vwc"], start["kc"], start["now"] / 3600 % 24, **outlook)
        )
        targets.append(
            [log[i + 2 * h]["vwc"] - start["vwc"] for h in range(1, HORIZON_H + 1)]
        )
        groups.append(np.arange(1, HORIZON_H + 1))
    return np.vstack(rows), np.concatenate(targets), np.concatenate(groups)
