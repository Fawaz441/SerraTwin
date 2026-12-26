"""Same crop, same weather, three irrigation policies: python -m ml.experiment"""

import random

import joblib

from twin.physics import Zone
from twin.policies import Dose, Threshold, control_climate

from .data import NOISE, features
from .train import CONFIG, MODEL_PATH, TEST_YEAR, season

ASK_EVERY_S = 900


def run(policy, weather, crop: dict, closed: tuple[int, int], seed: int = 1) -> dict:
    """Simulate one season. No water is available between the two `closed` hours."""
    rng = random.Random(seed)
    zone = Zone(kc=crop["kc"], area_m2=20)
    minimum, days = crop["vwc"][0], weather.hours // 24
    dry_minutes, openings, driest = 0, 0, 100.0
    for minute in range(days * 1440):
        now = minute * 60.0
        hour = now / 3600 % 24
        w = weather.at(now)
        control_climate(zone, crop, w, hour)
        was_open = zone.actuators["valve"]
        blocked = closed[0] <= hour < closed[1]
        zone.actuators["valve"] = not blocked and policy(
            zone, rng.gauss(zone.vwc, NOISE), now
        )
        openings += zone.actuators["valve"] and not was_open
        dry_minutes += zone.vwc < minimum
        driest = min(driest, zone.vwc)
        zone.step(w, 60)
    return {
        "litres/day": zone.liters_total / days,
        "drained/day": zone.drained_total / days,
        "dry min/day": dry_minutes / days,
        "driest %": driest,
        "openings/day": openings / days,
    }


def forecast_is_dry(model, weather, crop: dict):
    """Builds the question the forecast policy asks: will it get too dry within six hours?"""
    last = {"asked": -ASK_EVERY_S, "due": False}

    def is_due(vwc: float, now: float) -> bool:
        if now - last["asked"] >= ASK_EVERY_S:
            rows = features(vwc, crop["kc"], now / 3600 % 24, **weather.outlook(now))
            lowest = vwc + model.predict(rows).min()
            last.update(asked=now, due=lowest < crop["vwc"][0] + 0.5)
        return last["due"]

    return is_due


def main() -> None:
    crop, weather = CONFIG["crops"]["tomato"], season(TEST_YEAR)
    low, high = crop["vwc"]
    model = joblib.load(MODEL_PATH)["model"]
    scenarios = {
        "Water available all day": (0, 0),
        "No water from {}:00 to {}:00".format(*CONFIG["no_water_hours"]): CONFIG[
            "no_water_hours"
        ],
    }
    for title, closed in scenarios.items():
        policies = {
            "threshold": Threshold(low, high),
            "measured dose": Dose(high, lambda vwc, now: vwc < low),
            "measured dose + forecast": Dose(
                high, forecast_is_dry(model, weather, crop)
            ),
        }
        print(f"\n{title}")
        for index, (name, policy) in enumerate(policies.items()):
            result = run(policy, weather, crop, closed)
            if index == 0:
                print(f"{'policy':<26}" + "".join(f"{column:>14}" for column in result))
            print(
                f"{name:<26}" + "".join(f"{value:>14.1f}" for value in result.values())
            )


if __name__ == "__main__":
    main()
