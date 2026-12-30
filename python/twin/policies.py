"""Control policies in python, for offline training and experiments"""

from .physics import SUBSTRATE_MM, Weather, Zone


def hysteresis(value: float, on_at: float, off_at: float, current: bool) -> bool:
    rising = on_at > off_at
    if (value >= on_at) if rising else (value <= on_at):
        return True
    if (value <= off_at) if rising else (value >= off_at):
        return False
    return current


def control_climate(zone: Zone, crop: dict, weather: Weather, hour: float) -> None:
    low, high = crop["day_temp"] if 7 <= hour < 20 else crop["night_temp"]
    on, t = zone.actuators, zone.air_temp
    hot = hysteresis(t, high, high - 2, on["vent"])
    humid = (
        hysteresis(zone.rh, crop["max_rh"], crop["max_rh"] - 8, on["vent"])
        and t > low + 2
    )
    storm = weather.wind > 6 or weather.rain > 1
    on["vent"] = (hot or humid) and not storm
    on["heater"] = hysteresis(t, low, low + 1.5, on["heater"]) and not on["vent"]
    on["fan"] = hysteresis(t, high + 1.5, high, on["fan"]) and on["vent"]


class Threshold:
    """Open below the minimum, close above the maximum."""

    def __init__(self, low: float, high: float):
        self.low, self.high = low, high

    def __call__(self, zone: Zone, vwc: float, now: float) -> bool:
        return hysteresis(vwc, self.low, self.high, zone.actuators["valve"])


class Dose:
    """Give one measured dose when `is_due` says so, then let it soak in."""

    MIN_DOSE = 3.0  # % VWC: do not bother the valve for less

    def __init__(self, high: float, is_due):
        self.high, self.is_due = high, is_due
        self.stop_at = None
        self.wait_until = 0.0

    def __call__(self, zone: Zone, vwc: float, now: float) -> bool:
        if self.stop_at is not None:
            if zone.liters_total < self.stop_at:
                return True
            self.stop_at, self.wait_until = None, now + 3600
        if (
            now < self.wait_until
            or vwc > self.high - self.MIN_DOSE
            or not self.is_due(vwc, now)
        ):
            return False
        self.stop_at = (
            zone.liters_total + (self.high - vwc) / 100 * SUBSTRATE_MM * zone.area_m2
        )
        return True
