#!/system/bin/sh
# OrangeFox RMX3269: /dev/block/by-name/socko can appear several seconds after
# the on-boot trigger. Wait for it, mount /socko and load the flash LED modules.

i=0
while [ "$i" -lt 120 ] && [ ! -e /dev/block/by-name/socko ]; do
    sleep 0.5
    i=$((i + 1))
done
if [ ! -e /dev/block/by-name/socko ]; then
    echo "flashlight_setup: /dev/block/by-name/socko not found" >&2
    exit 1
fi

i=0
while [ "$i" -lt 40 ] && [ ! -b /dev/block/by-name/socko ]; do
    sleep 0.25
    i=$((i + 1))
done
if [ ! -b /dev/block/by-name/socko ]; then
    echo "flashlight_setup: /dev/block/by-name/socko is not a block device" >&2
    exit 1
fi

mkdir -p /socko
if ! grep -q ' /socko ' /proc/mounts; then
    mount -t ext4 -o ro,noatime /dev/block/by-name/socko /socko
    if [ $? -ne 0 ]; then
        echo "flashlight_setup: failed to mount /socko" >&2
        exit 1
    fi
fi

i=0
while [ "$i" -lt 40 ] && [ ! -f /socko/sprd_flash_drv.ko ]; do
    sleep 0.25
    i=$((i + 1))
done

for m in sprd_flash_drv flash_ic_sc2703 flash_ic_ocp8137 flash_ic_ocp8132; do
    [ -f "/socko/$m.ko" ] || continue
    if ! grep -q "^$m " /proc/modules; then
        insmod "/socko/$m.ko"
    fi
done

i=0
while [ "$i" -lt 40 ] && [ ! -e /sys/devices/virtual/misc/sprd_flash/test ]; do
    sleep 0.25
    i=$((i + 1))
done
chmod 0666 /sys/devices/virtual/misc/sprd_flash/test 2>/dev/null

if [ ! -e /sys/devices/virtual/misc/sprd_flash/test ]; then
    echo "flashlight_setup: sprd_flash device not found" >&2
    exit 1
fi
