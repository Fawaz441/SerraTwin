#!/bin/bash
set -euo pipefail
hour="$((3600 / SIM_SPEED))s"
day="$((86400 / SIM_SPEED))s"

influx bucket create --name greenhouse_history --retention 0

for task in /tasks/*.flux; do
  sed -e "s/__HOUR__/$hour/g" -e "s/__DAY__/$day/g" "$task" > /tmp/task.flux
  influx task create --file /tmp/task.flux
done
