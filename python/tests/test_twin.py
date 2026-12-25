from twin.physics import FIELD_CAPACITY, Weather, Zone
from twin.weather import WeatherSeries, synthetic

NIGHT = Weather(temp=8, rh=80, wind=2, rain=0, radiation=0)
NOON = Weather(temp=22, rh=50, wind=2, rain=0, radiation=850)


def simulate(zone: Zone, weather: Weather, hours: float, **faults) -> Zone:
    for _ in range(int(hours * 60)):
        zone.step(weather, 60, **faults)
    return zone


def zone(**actuators) -> Zone:
    z = Zone(kc=1.0, area_m2=20)
    z.actuators.update(actuators)
    return z


def test_vent_cools_and_heater_warms():
    assert (
        simulate(zone(vent=True), NOON, 2).air_temp
        < simulate(zone(), NOON, 2).air_temp - 5
    )
    assert (
        simulate(zone(heater=True), NIGHT, 4).air_temp
        > simulate(zone(), NIGHT, 4).air_temp + 5
    )


def test_plants_dry_the_soil_faster_in_the_sun():
    assert simulate(zone(), NOON, 3).vwc < simulate(zone(), NIGHT, 3).vwc - 2


def test_water_is_conserved():
    z = simulate(zone(valve=True), NIGHT, 1)
    assert z.liters_total == 240  # valve flow per min == 4L
    # simulate(zone(), NIGHT, 1)  # ?
    assert z.vwc > FIELD_CAPACITY and z.drained_total > 0


def test_faults():
    assert simulate(zone(valve=True), NIGHT, 1, valve_stuck=True).liters_total == 0
    assert simulate(zone(), NIGHT, 1, leak=True).liters_total > 0


def test_weather_is_interpolated_and_repeats():
    series = WeatherSeries(synthetic(days=2))
    assert series.at(12.5 * 3600).radiation < series.at(12 * 3600).radiation
    assert series.at(0) == series.at(2 * 86400)
    assert len(series.outlook(0)["temp"]) == 6
