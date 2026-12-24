#!/bin/sh
set -eu
file=/mosquitto/data/passwords
rm -f "$file"
touch "$file"
chmod 600 "$file"
mosquitto_passwd -b "$file" simulator "$MQTT_SIMULATOR_PASSWORD"
mosquitto_passwd -b "$file" gateway "$MQTT_GATEWAY_PASSWORD"
mosquitto_passwd -b "$file" nodered "$MQTT_NODERED_PASSWORD"
mosquitto_passwd -b "$file" operator "$MQTT_OPERATOR_PASSWORD"
chown mosquitto:mosquitto "$file"
exec mosquitto -c /mosquitto/config/mosquitto.conf