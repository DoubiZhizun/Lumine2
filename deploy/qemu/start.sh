#!/usr/bin/env bash
# Upstream sources this hook before creating the QMP/QGA sockets. Keep those
# sockets accessible to the workstation user, without making them public.
umask 0007
return 0
