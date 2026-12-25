"""The simulated greenhouse: One Physics engine with an MQTT side and a COAP side"""

import asyncio
import json
import os
import random
import time
from queue import Empty, SimpleQueue

import paho.mqtt.client as mqtt

from twin.physics import Zone
from twin.weather import WeatherSeries

from .probes import SoilProbe, serve

SPEED = float(os.environ.get("SIM_SPEED", "60"))
CONFIG = json.load(open(os.environ.get("CONFIG_PATH", "/config/greenhouse.json")))
STATUS = "greenhouse/status/simulator"
TICK_S = 1.0
PUBLISH_EVERY = 2
STEP_S = 60


def noisy(value: float, sigma: float, digits: int = 2) -> float:
    return round(random.gauss(value, sigma), digits)


class Greenhouse:
    def __init__(self):
        site = CONFIG["site"]
        self.weather = WeatherSeries.load(
            site, site["weather_start"], site["weather_end"], "/cache"
        )
        self.zones = {
            name: Zone(kc=CONFIG["crops"][z["crop"]]["kc"], area_m2=z["area_m2"])
            for name, z in CONFIG["zones"].items()
        }
        self.faults = {name: set() for name in self.zones}
        self.valve_deadline = dict.fromkeys(self.zones, 0.0)
        self.tank_l = CONFIG["tank"]["capacity_l"] * 0.8
        self.now = time.time() * SPEED
        self.inbox = SimpleQueue()
        self.probes = {name: SoilProbe(self.soil_reader(name)) for name in self.zones}
        self.client = self.connect()

    def soil_reader(self, name: str):
        return lambda: {"vwc": noisy(self.zones[name].vwc, 0.25)}

    # MQTT
    def connect(self) -> mqtt.Client:
        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="simulator")
        client.username_pw_set("simulator", os.environ.get("MQTT_SIMULATOR_PASSWORD"))
        client.will_set(STATUS, "offline", qos=1, retain=True)
        client.on_connect = self.on_connect
        client.on_message = lambda _c, _u, msg: self.inbox.put((msg.topic, msg.payload))
        client.connect_async(
            os.environ.get("MQTT_HOST", "mosquitto"), 1883, keepalive=15
        )
        client.loop_start()
        return client

    def on_connect(self, client, _userdata, _flags, reason, _properties):
        print("MQTT:", reason, flush=True)
        client.subscribe(
            [
                ("greenhouse/+/actuator/+/cmd", 1),
                ("greenhouse/+/fault", 1),
            ]
        )
        client.publish(STATUS, "online", qos=1, retain=True)
        for name, zone in self.zones.items():
            for actuator in zone.actuators:
                self.publish_state(name, actuator)

    def publish(
        self, topic: str, body: dict, qos: int = 0, retain: bool = False
    ) -> None:
        body = {**body, "ts": int(time.time() * 1000)}
        self.client.publish(
            f"greenhouse/{topic}", json.dumps(body), qos=qos, retain=retain
        )

    # publishing actuator state, cmd and source
    def publish_state(
        self, name: str, actuator: str, cmd_id=None, source="device"
    ) -> None:
        state = "on" if self.zones[name].actuators[actuator] else "off"
        self.publish(
            f"{name}/actuator/{actuator}/state",
            {"state": state, "cmd_id": cmd_id, "source": source},
            qos=1,
            retain=True,
        )

    # commands and faults
    def handle(self, topic: str, payload: bytes) -> None:
        parts = topic.split("/")
        name = parts[1]  # greenhouse/<zone_name>/actuator/<actuator_name>/cmd
        try:
            body = json.loads(payload)
            if name not in self.zones or not isinstance(body, dict):
                raise ValueError("unknown zone or malformed body")
            if parts[2] == "fault":
                change = (
                    self.faults[name].add
                    if body["active"]
                    else self.faults[name].discard
                )
                change(body["fault"])
                self.probes[name].dead = "probe_dead" in self.faults[name]
                print(f"faults in {name}: {sorted(self.faults[name])}", flush=True)
                return
            actuator, wanted = parts[3], body["state"]
            if actuator not in self.zones[name].actuators or wanted not in (
                "on",
                "off",
            ):
                raise ValueError("unknown actuator or state")
            if actuator == "valve":
                minutes = min(float(body.get("max_minutes", 45)), 120)
                self.valve_deadline[name] = self.now + minutes * 60
        except (ValueError, KeyError) as error:
            print(f"rejected message on {topic}: {error}", flush=True)
            return
        self.zones[name].actuators[actuator] = wanted == "on"
        self.publish_state(
            name, actuator, body.get("cmd_id"), body.get("source", "unknown")
        )

    # simulation
    def advance(self) -> None:
        target = time.time() * SPEED
        while self.now < target:
            dt = min(STEP_S, target - self.now)
            weather = self.weather.at(self.now)
            for name, zone in self.zones.items():
                before = zone.liters_total
                zone.step(
                    weather,
                    dt,
                    water_available=self.tank_l > 0,
                    valve_stuck="valve_stuck" in self.faults[name],
                    leak="leak" in self.faults[name],
                )
                self.tank_l -= zone.liters_total - before
                if zone.actuators["valve"] and self.now > self.valve_deadline[name]:
                    zone.actuators["valve"] = False
                    self.publish_state(name, "valve", source="watchdog")
            self.collect_rain(weather, dt)
            self.now += dt

    # collect rain
    def collect_rain(self, weather, dt: float) -> None:
        tank = CONFIG["tank"]
        self.tank_l += weather.rain * tank["roof_area_m2"] * dt / 3600
        # is it just after midnight ?
        if (self.now % 86400) < dt:
            self.tank_l = max(
                self.tank_l, tank["capacity_l"] * 0.8
            )  # we fill it up to at least 80%
        self.tank_l = min(max(self.tank_l, 0), tank["capacity_l"])

    def publish_telemetry(self) -> None:
        w = self.weather.at(self.now)
        self.publish(
            "site/weather",
            {
                "temp": round(w.temp, 1),
                "rh": round(w.rh),
                "wind": round(w.wind, 1),
                "rain": round(w.rain, 2),
                "radiation": round(w.radiation),
                "hour": round(self.now / 3600 % 24, 2),
                "outlook": self.weather.outlook(self.now),
            },
        )
        self.publish(
            "site/tank",
            {"percent": round(100 * self.tank_l / CONFIG["tank"]["capacity_l"], 1)},
        )

        for name, zone in self.zones.items():
            self.publish(
                f"{name}/climate",
                {
                    "air_temp": noisy(zone.air_temp, 0.1),
                    "rh": noisy(zone.rh, 0.8, 1),
                    "light": round(w.radiation * 0.65),
                },
            )
            self.publish(
                f"{name}/water",
                {
                    "flow_lpm": round(zone.flow_lpm, 2),
                    "liters_total": round(zone.liters_total, 2),
                },
            )

    async def run(self):
        tick = 0
        while True:
            while True:
                try:
                    self.handle(*self.inbox.get_nowait())
                except Empty:
                    break
            self.advance()
            if tick % PUBLISH_EVERY == 0:
                self.publish_telemetry()
            tick += 1
            await asyncio.sleep(TICK_S)


async def main():
    greenhouse = Greenhouse()
    await asyncio.gather(serve(greenhouse.probes), greenhouse.run())


if __name__ == "__main__":
    asyncio.run(main())
