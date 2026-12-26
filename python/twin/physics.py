"""Physics of one greenhouse zone"""

from dataclasses import dataclass, field
from math import exp

SUBSTRATE_MM = 40.0  # water the root zone would hold at 100 % moisture, in mm
"""Water the root zone would hold at 100% moisture"""

FIELD_CAPACITY = 36.0  # % VWC above which water drains away
WILTING_POINT = 10.0  # % VWC below which plants can no longer extract water
VALVE_LPM = 4.0  # valve flow when open, litres per simulated minute
AIR_HEIGHT_M = 4.0  # average height of the greenhouse

HEAT_CAPACITY = 60_000  # J/(m2 K): air + plants + benches
COVER_LOSS = 6.0  # W/(m2 K): heat lost through the cover when closed
VENT_LOSS = 25.0  # W/(m2 K): extra exchange with the vent open
FAN_LOSS = 20.0  # W/(m2 K): extra exchange with the fan on
HEATER_W = 110.0  # W/m2
TRANSMISSION = 0.65  # share of sunlight that passes through the cover
SUN_TO_HEAT = 0.35  # share of that light that ends up warming the air


def saturation_pressure(temp_c: float) -> float:
    """Tetens equation: vapour pressure of saturated air, in kPa."""
    return 0.6108 * exp(17.27 * temp_c / (temp_c + 237.3))


def vapour_density(temp_c: float, rh: float):
    """Grams of water vapour in one cubic metre of air."""
    return 2165.0 * saturation_pressure(temp_c) * rh / 100 / (temp_c + 273.15)


@dataclass
class Weather:
    temp: float
    rh: float
    wind: float
    rain: float
    radiation: float


@dataclass
class Zone:
    kc: float
    area_m2: float
    air_temp: float = 18
    rh: float = 70
    vwc: float = 30
    in_transit_mm: float = 0
    liters_total: float = 0
    drained_total: float = 0
    flow_lpm: float = 0
    actuators: dict = field(
        default_factory=lambda: dict.fromkeys(("valve", "vent", "fan", "heater"), False)
    )

    def step(
        self,
        w: Weather,
        dt: float,
        water_available: bool = True,
        valve_stuck: bool = False,
        leak: bool = False,
    ) -> None:
        """Advance this zone by dt seconds of simulated time"""

        on = self.actuators

        # Air temperature: energy in - energy out
        exchange = COVER_LOSS
        if on["vent"]:
            exchange += VENT_LOSS * (0.6 + 0.1 * min(w.wind, 8))
        if on["fan"]:
            exchange += FAN_LOSS
        light = w.radiation * TRANSMISSION
        heat_in = light * SUN_TO_HEAT + (HEATER_W if on["heater"] else 0.0)
        heat_out = exchange * (self.air_temp - w.temp)
        vapour = vapour_density(self.air_temp, self.rh)
        self.air_temp += (heat_in - heat_out) / HEAT_CAPACITY * dt

        # Plant water use (evapotranspiration), in mm/s
        vpd = saturation_pressure(self.air_temp) * (1 - self.rh / 100)
        stress = min(1.0, max(0.0, (self.vwc - WILTING_POINT) / 10))
        et = self.kc * stress * (0.6 * light / 2.45e6 + 0.02 * vpd / 3600)

        # Humidity: plants add vapour, ventilation swaps it with outside air
        air_swap = (exchange - COVER_LOSS + 1.0) / 1200
        outside = vapour_density(w.temp, w.rh)
        vapour += (et * 1000 - air_swap * (vapour - outside)) / AIR_HEIGHT_M * dt
        self.rh = min(98.0, max(10, 100 * vapour / vapour_density(self.air_temp, 100)))

        # Water through the valve
        open_now = on["valve"] and not valve_stuck and water_available
        self.flow_lpm = VALVE_LPM if open_now else 0.0
        if leak and water_available:
            self.flow_lpm += 0.8
        liters = self.flow_lpm * dt / 60
        self.liters_total += liters
        self.in_transit_mm += liters / self.area_m2

        # Root area: if water arrives late, plants drink, the excess drains
        arriving = self.in_transit_mm * min(1.0, dt / 1500)
        self.in_transit_mm -= arriving
        drained = max(0.0, self.vwc - FIELD_CAPACITY) * min(1.0, dt / 3600)
        self.vwc += (arriving - et * dt) / SUBSTRATE_MM * 100 - drained
        self.vwc = max(0.0, self.vwc)
        self.drained_total += drained / 100 * SUBSTRATE_MM * self.area_m2
