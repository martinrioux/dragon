---
description: Install the table on this PC and start it at every boot
disable-model-invocation: true
---
Run `./install.sh` from the root of the repository. If sudo needs a password, do not ask for it here: have the user
run `./install.sh` in a terminal, then continue. Afterwards check `systemctl --user status 'table-*'`, that
http://localhost:8800 answers, and report anything that is not running and why (the dragon retries until its
controller is plugged in).
