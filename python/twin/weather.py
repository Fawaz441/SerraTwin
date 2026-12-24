# We get hourly data from Open-Meteo

import json
import math
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

from .physics import Weather

URL = "https://archive-api.open-meteo.com/v1/archive?"

FIELDS = {
    "temp": "temperature_2m",
    "rh": "relative_humidity_2m",
    "wind": "wind_speed_10m",
    "rain": "precipitation",
    "radiation": "shortwave_radiation",
}


def download(site: dict, start: str, end: str) -> dict:
    """Download weather info from open-meteo"""
    query = urlencode(
        {
            "latitude": site["latitude"],
            "longitude": site["longitude"],
            "start_date": start,
            "end_date": end,
            "timezone": site["timezone"],
            "hourly": ",".join(FIELDS.values()),
            "wind_speed_unit": "ms",
        }
    )
    with urlopen(URL + query, timeout=20) as response:
        hourly = json.load(response)["hourly"]
    return {name: hourly[column] for name, column in FIELDS.items()}


def synthetic(days: int = 30) -> dict:
    """A repeating spring day, used only when there is no internet connection"""
    data = {name: [] for name in FIELDS}
    for hour in range(days * 24):
        sun = max(0.0, math.sin((hour % 24 - 6) / 12 * math.pi))
        data["temp"].append(10 + 12 * sun)
        data["rh"].append(80 - 35 * sun)
        data["wind"].append(2 + 2 * sun)
        data["rain"].append(0.0)
        data["radiation"].append(750 * sun)
    return data


class WeatherSeries:
    def __init__(self, data: dict):
        self.data = data
        self.hours = len(data["temp"])

    @classmethod
    def load(cls, site: dict, start: str, end: str, cache_dir: str) -> "WeatherSeries":

        cache = Path(cache_dir) / f"weather_{start}_{end}.json"
        if cache.exists():
            return cls(json.loads(cache.read_text()))
        try:
            data = download(site, start, end)
        except OSError as error:
            print(
                f"Open-Meteo is unreachable ({error}). Using Fallback -> Synthetic Weather"
            )
            return cls(synthetic())
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(data))
        return cls(data)

    def at(self, sim_seconds: float) -> Weather:
        """Weather at any moment, interpolated between the hourly values"""
        position = sim_seconds / 3600
        index, fraction = int(position), position % 1

        def value(name: str) -> float:
            series = self.data[name]
            a, b = series[index % self.hours], series[(index + 1) % self.hours]
            return a + (b - a) * fraction

        return Weather(**{name: value(name) for name in FIELDS})

    def outlook(self, sim_seconds: float, hours: int = 6) -> dict:
        """Temperature and radiation for each of the next 6 hours"""

        ahead = [self.at(sim_seconds + (h - 0.5) * 3600) for h in range(1, hours + 1)]
        return {
            "temp": [round(w.temp, 1) for w in ahead],
            "radiation": [round(w.radiation) for w in ahead],
        }
