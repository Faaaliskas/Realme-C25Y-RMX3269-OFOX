#!/system/bin/sh
mkdir -p /flashlight
echo 0 > /flashlight/brightness
chmod 0666 /flashlight/brightness /flashlight/max_brightness 2>/dev/null

# The flash LED modules are loaded asynchronously by flashlight_setup.
while [ ! -e /sys/devices/virtual/misc/sprd_flash/test ]; do
    sleep 0.2
done

last=""
while true; do
    v=$(cat /flashlight/brightness 2>/dev/null)
    if [ "$v" != "$last" ]; then
        if [ "$v" = "0" ]; then
            echo 3 > /sys/devices/virtual/misc/sprd_flash/test 2>/dev/null
            last="0"
        elif [ "$v" = "1" ]; then
            if echo 12 > /sys/devices/virtual/misc/sprd_flash/test 2>/dev/null; then
                last="1"
            fi
        fi
    fi
    sleep 0.2
done
