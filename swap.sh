#!/bin/sh
set -eu
is_active() { awk -v dev="$1" '$1==dev {found=1} END{exit !found}' /proc/swaps; }
modprobe zram
z=/sys/block/zram0
if ! is_active /dev/zram0; then
    if [ "$(cat "$z/disksize")" = 0 ]; then
        if grep -q lz4 "$z/comp_algorithm"; then echo lz4 > "$z/comp_algorithm"; fi
        echo 192M > "$z/disksize"
        udevadm settle --timeout=10 || :
        mkswap -L pepisgw-zram /dev/zram0
    fi
    test "$(blkid -s LABEL -o value /dev/zram0)" = pepisgw-zram
    swapon --priority 150 /dev/zram0
fi
umask 077
dir=/var/lib/pepisgw-swap
file=$dir/reserve
install -d -m700 "$dir"
if ! is_active "$file"; then
    if [ ! -e "$file" ]; then
        test "$(df -Pk "$dir" | awk 'END{print $4}')" -ge 786432
        tmp=$(mktemp "$dir/.swap.XXXXXX")
        trap 'unlink "$tmp" 2>/dev/null || :' EXIT
        fallocate -l 256M "$tmp" || dd if=/dev/zero of="$tmp" bs=1M count=256
        mkswap -L pepisgw-flash "$tmp"
        mv "$tmp" "$file"
    fi
    test "$(blkid -s LABEL -o value "$file")" = pepisgw-flash
    swapon --priority 10 "$file"
fi
swapon --show
