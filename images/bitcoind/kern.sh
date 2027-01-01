#!/bin/sh
# SatoshiCortex — which Bitcoin Core program runs: bitcoind or bitcoin-node?
#
# The mining pool gets its work over a Unix socket that Core opens with
# "ipcbind=unix". Only "bitcoin-node" can do that; it ships in the same signed
# release, next to bitcoind. Plain bitcoind does not know the line: it logs
# "Ignoring unknown configuration value ipcbind" and runs on without a socket
# (measured with 32.1 on 2027-01-01).
#
# So the configuration decides. The application writes the line when mining is
# switched on (nodeconfig.MINING_IPC_ZEILE). Whoever never mines keeps running
# exactly the program they ran before.
#
#   kern.sh -datadir=... -conf=<file> [arguments...]

set -eu

CONF=""
for argument in "$@"; do
  case "$argument" in
    -conf=*) CONF="${argument#-conf=}" ;;
  esac
done

# exec, so that Core keeps PID 1's place and receives Docker's signals itself:
# an orderly shutdown decides whether the chainstate survives.
if [ -n "$CONF" ] && grep -q '^ipcbind=' "$CONF"; then
  exec bitcoin-node "$@"
fi
exec bitcoind "$@"
