case "$-" in
    *i*) if [ -t 1 ] && [ -x /usr/bin/fastfetch ] && [ "${TERM:-dumb}" != dumb ]; then /usr/bin/fastfetch || :; fi ;;
esac
