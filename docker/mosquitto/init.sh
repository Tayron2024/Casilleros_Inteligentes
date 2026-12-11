#!/bin/sh
# Genera usuarios y ACL de Mosquitto a partir de variables de entorno.
# Se ejecuta en cada arranque del contenedor (idempotente).
set -eu

PASS_FILE=/mosquitto/config/passwd
ACL_FILE=/mosquitto/config/acl

: "${MQTT_USER:=django}"
: "${MQTT_PASSWORD:?MQTT_PASSWORD es obligatorio}"
: "${MQTT_DEVICE_PASSWORD:?MQTT_DEVICE_PASSWORD es obligatorio}"
: "${MQTT_DEVICE_COUNT:=8}"

mkdir -p /mosquitto/config /mosquitto/data /mosquitto/log

rm -f "$PASS_FILE" "$ACL_FILE"

# Usuario de Django
mosquitto_passwd -b -c "$PASS_FILE" "$MQTT_USER" "$MQTT_PASSWORD"

# Dispositivos device-1..device-N
i=1
while [ "$i" -le "$MQTT_DEVICE_COUNT" ]; do
    mosquitto_passwd -b "$PASS_FILE" "device-$i" "$MQTT_DEVICE_PASSWORD"
    i=$((i + 1))
done

{
    echo "user $MQTT_USER"
    echo "topic readwrite smartlock/#"
    echo "topic read \$SYS/#"
    i=1
    while [ "$i" -le "$MQTT_DEVICE_COUNT" ]; do
        echo ""
        echo "user device-$i"
        echo "topic readwrite smartlock/$i/#"
        i=$((i + 1))
    done
} > "$ACL_FILE"

chown mosquitto:mosquitto "$PASS_FILE" "$ACL_FILE"
chmod 600 "$PASS_FILE"
chmod 644 "$ACL_FILE"

exec mosquitto -c /mosquitto/config/mosquitto.conf
