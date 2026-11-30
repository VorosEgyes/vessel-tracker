#!/usr/bin/env bash
# A safe staging recovery and reporting path is not yet configured.
echo "ERROR: restore-drill is blocked; staging backup access and production job_run reporting are not configured" >&2
exit 1
