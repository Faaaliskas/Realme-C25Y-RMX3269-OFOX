#!/system/bin/sh
# OrangeFox RMX3269: /dev/block/by-name/socko can appear several seconds after
# the on-boot trigger. Wait for it, mount /socko and load the flash LED modules.
#
# The active slot's socko modules can be signed for a different kernel build
# than the stock prebuilt kernel used by recovery.  If loading them fails (for
# example "Required key not available" on slot _b), fall back to the other
# slot's socko partition instead of leaving the flashlight daemon waiting for
# /sys/devices/virtual/misc/sprd_flash/test forever.

wait_for_block() {
    dev="$1"
    i=0
    while [ "$i" -lt 120 ] && [ ! -e "$dev" ]; do
        sleep 0.5
        i=$((i + 1))
    done
    i=0
    while [ "$i" -lt 40 ] && [ ! -b "$dev" ]; do
        sleep 0.25
        i=$((i + 1))
    done
    [ -b "$dev" ]
}

mount_socko() {
    dev="$1"
    mnt="$2"
    mkdir -p "$mnt"
    if ! grep -q " $mnt " /proc/mounts; then
        mount -t ext4 -o ro,noatime "$dev" "$mnt" || return 1
    fi
    return 0
}

load_modules() {
    dir="$1"
    i=0
    while [ "$i" -lt 40 ] && [ ! -f "$dir/sprd_flash_drv.ko" ]; do
        sleep 0.25
        i=$((i + 1))
    done
    [ -f "$dir/sprd_flash_drv.ko" ] || return 1

    for m in sprd_flash_drv flash_ic_sc2703 flash_ic_ocp8137 flash_ic_ocp8132; do
        [ -f "$dir/$m.ko" ] || continue
        if ! grep -q "^$m " /proc/modules; then
            insmod "$dir/$m.ko" 2>/dev/null || true
        fi
    done

    i=0
    while [ "$i" -lt 20 ] && [ ! -e /sys/devices/virtual/misc/sprd_flash/test ]; do
        sleep 0.25
        i=$((i + 1))
    done
    if [ ! -e /sys/devices/virtual/misc/sprd_flash/test ]; then
        return 1
    fi
    grep -q "^sprd_flash_drv " /proc/modules || return 1
    grep -q "^flash_ic_" /proc/modules || return 1
    chmod 0666 /sys/devices/virtual/misc/sprd_flash/test 2>/dev/null
    return 0
}

active_slot=$(getprop ro.boot.slot_suffix)
if [ "$active_slot" != "_a" ] && [ "$active_slot" != "_b" ]; then
    active_slot="_a"
fi
if [ "$active_slot" = "_a" ]; then
    other_slot="_b"
else
    other_slot="_a"
fi

if wait_for_block "/dev/block/by-name/socko$active_slot"; then
    if mount_socko "/dev/block/by-name/socko$active_slot" /socko; then
        if load_modules /socko; then
            exit 0
        fi
    fi
fi

if wait_for_block "/dev/block/by-name/socko$other_slot"; then
    if mount_socko "/dev/block/by-name/socko$other_slot" /mnt/socko_alt; then
        if load_modules /mnt/socko_alt; then
            echo "flashlight_setup: loaded modules from socko$other_slot" >&2
            exit 0
        fi
    fi
fi

echo "flashlight_setup: failed to load flash LED modules" >&2
exit 1
