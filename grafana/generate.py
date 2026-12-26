"""Writes the Grafana dashboard: python3 grafana/generate.py"""

import json
from pathlib import Path

HERE = Path(__file__).parent
CONFIG = json.loads((HERE.parent / "config/greenhouse.json").read_text())
SOURCE = {"type": "influxdb", "uid": "influxdb"}
panels = []


def flux(
    measurement: str,
    fields: list[str],
    where: str = "",
    tail: str = "",
    bucket="greenhouse",
) -> str:
    wanted = " or ".join(f'r._field == "{field}"' for field in fields)
    return (
        f'from(bucket: "{bucket}")\n'
        f"  |> range(start: v.timeRangeStart, stop: v.timeRangeStop)\n"
        f'  |> filter(fn: (r) => r._measurement == "{measurement}" and ({wanted}){where})\n'
        f"{tail}"
    )


SMOOTH = "  |> aggregateWindow(every: v.windowPeriod, fn: mean, createEmpty: false)\n"
ZONE = ' and r.zone == "${zone}"'


def panel(
    title: str,
    kind: str,
    queries: list[str],
    x: int,
    y: int,
    w: int,
    h: int,
    unit="none",
    options=None,
    custom=None,
    overrides=(),
    **defaults,
) -> None:
    panels.append(
        {
            "id": len(panels) + 1,
            "title": title,
            "type": kind,
            "datasource": SOURCE,
            "gridPos": {"x": x, "y": y, "w": w, "h": h},
            "targets": [
                {"refId": chr(65 + i), "datasource": SOURCE, "query": q}
                for i, q in enumerate(queries)
            ],
            "fieldConfig": {
                "defaults": {"unit": unit, "custom": custom or {}, **defaults},
                "overrides": list(overrides),
            },
            "options": options or {},
        }
    )


def override(series: str, **properties) -> dict:
    """Change how one single series is drawn."""
    return {
        "matcher": {"id": "byName", "options": series},
        "properties": [
            {"id": key.replace("__", "."), "value": value}
            for key, value in properties.items()
        ],
    }


def label(text: str) -> str:
    """Give a series a readable name instead of its full tag set."""
    return f'  |> map(fn: (r) => ({{_time: r._time, _value: r._value, _field: {text}}}))\n  |> group(columns: ["_field"])\n'


LAST = {"reduceOptions": {"calcs": ["lastNotNull"]}}

panel(
    "Water tank",
    "gauge",
    [flux("tank", ["percent"], tail="  |> last()\n")],
    0,
    0,
    4,
    6,
    unit="percent",
    options=LAST,
    min=0,
    max=100,
    thresholds={
        "mode": "absolute",
        "steps": [{"color": "red", "value": None}, {"color": "green", "value": 10}],
    },
)
panel(
    "Time in the greenhouse",
    "stat",
    [flux("weather", ["hour"], tail="  |> last()\n")],
    4,
    0,
    4,
    6,
    unit="suffix: h",
    options=LAST,
    decimals=1,
)
panel(
    "Outside weather",
    "timeseries",
    [
        flux("weather", ["temp"], tail=SMOOTH + label('"temperature"')),
        flux("weather", ["wind"], tail=SMOOTH + label('"wind m/s"')),
    ],
    8,
    0,
    8,
    6,
)
panel(
    "Events",
    "table",
    [
        flux(
            "event",
            ["message"],
            tail='  |> group()\n  |> sort(columns: ["_time"], desc: true)\n'
            '  |> keep(columns: ["_time", "severity", "place", "_value"])\n',
        )
    ],
    16,
    0,
    8,
    12,
)

crop_limits = [
    {"color": "red", "value": None},
    {"color": "green", "value": 25},
    {"color": "blue", "value": 36},
]
panel(
    "Air temperature in $zone",
    "timeseries",
    [
        flux("climate", ["air_temp"], ZONE, SMOOTH + label('"inside"')),
        flux("weather", ["temp"], tail=SMOOTH + label('"outside"')),
    ],
    0,
    6,
    8,
    8,
    unit="celsius",
)
panel(
    "Humidity and VPD in $zone",
    "timeseries",
    [
        flux("climate", ["rh"], ZONE, SMOOTH + label('"humidity %"')),
        flux("climate", ["vpd"], ZONE, SMOOTH + label('"VPD"')),
    ],
    8,
    6,
    8,
    8,
    overrides=[override("VPD", unit="suffix: kPa", custom__axisPlacement="right")],
)
panel(
    "Soil moisture in $zone, with the 6 h forecast",
    "timeseries",
    [
        flux("soil", ["vwc"], ZONE, SMOOTH + label('"measured"')),
        flux("forecast", ["vwc"], ZONE, SMOOTH + label('"forecast if not watered"')),
    ],
    0,
    14,
    16,
    8,
    unit="percent",
    custom={"thresholdsStyle": {"mode": "line"}},
    thresholds={"mode": "absolute", "steps": crop_limits},
)
panel(
    "Who controls the valve in $zone",
    "state-timeline",
    [flux("actuators", ["valve_source"], ZONE, label('"decided by"'))],
    16,
    12,
    8,
    4,
)
panel(
    "Actuators in $zone",
    "state-timeline",
    [
        flux(
            "actuators",
            ["valve", "vent", "fan", "heater"],
            ZONE,
            "  |> aggregateWindow(every: v.windowPeriod, fn: max, createEmpty: false)\n"
            + label("r._field"),
        )
    ],
    16,
    16,
    8,
    6,
    mappings=[
        {
            "type": "value",
            "options": {
                "0": {"text": "off", "color": "dark-blue"},
                "1": {"text": "on", "color": "orange"},
            },
        }
    ],
)
panel(
    "Soil moisture: threshold (zone1) against forecast (zone2)",
    "timeseries",
    [
        flux(
            "soil",
            ["vwc"],
            ' and (r.zone == "zone1" or r.zone == "zone2")',
            SMOOTH + label("r.zone"),
        )
    ],
    0,
    22,
    12,
    8,
    unit="percent",
)
panel(
    "Water per greenhouse day",
    "barchart",
    [
        flux(
            "daily_water",
            ["liters"],
            bucket="greenhouse_history",
            tail='  |> group()\n  |> pivot(rowKey: ["_time"], columnKey: ["zone"], valueColumn: "_value")\n'
            '  |> drop(columns: ["_start", "_stop", "_measurement", "_field"])\n',
        )
    ],
    12,
    22,
    12,
    8,
    unit="litre",
    overrides=[override("_time", unit="time:HH:mm")],
)


dashboard = {
    "uid": "greenhouse",
    "title": "Smart Greenhouse",
    "timezone": "browser",
    "schemaVersion": 39,
    "refresh": "5s",
    "time": {"from": "now-30m", "to": "now+6m"},
    "panels": panels,
    "templating": {
        "list": [
            {
                "name": "zone",
                "type": "custom",
                "query": ",".join(CONFIG["zones"]),
                "current": {"text": "zone1", "value": "zone1"},
                "options": [
                    {"text": z, "value": z, "selected": z == "zone1"}
                    for z in CONFIG["zones"]
                ],
            }
        ]
    },
}
target = HERE / "dashboards/greenhouse.json"
target.parent.mkdir(exist_ok=True)
target.write_text(json.dumps(dashboard, indent=2))
print(f"wrote {len(panels)} panels to {target}")
