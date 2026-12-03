#!/bin/sh
# Run one pipeline step quietly and print a one-line, coloured result.
#
# Usage: tools/step.sh NAME LABEL SUMMARY -- COMMAND...
#   NAME     log file name; the full output goes to .build/logs/NAME.log
#   LABEL    shown to the left of the result
#   SUMMARY  shell snippet that reads the log on stdin and prints a short summary
#
# Example:
#   tools/step.sh tests 'Generator tests' "grep -o '[0-9]* passed'" -- uv run pytest
#
# With VERBOSE=1 the output also streams to the terminal. On failure the
# last 40 log lines are printed so the failure is visible without opening the log.
set -u

name=$1 label=$2 summary=$3
shift 3
[ "$1" = "--" ] && shift

green='' red='' dim='' bold='' reset='' cr=''
if [ -t 1 ]; then
	cr=$(printf '\r')
	if [ -z "${NO_COLOR:-}" ]; then
		green=$(printf '\033[32m') red=$(printf '\033[31m') dim=$(printf '\033[2m')
		bold=$(printf '\033[1m') reset=$(printf '\033[0m')
	fi
fi

mkdir -p .build/logs
log=.build/logs/$name.log
# On a terminal, show the step while it runs; the result line overwrites it via \r.
[ -n "$cr" ] && printf '  %s…%s %s' "$dim" "$reset" "$label"

start=$(date +%s)
if [ "${VERBOSE:-0}" = 1 ]; then
	printf '\n'
	# POSIX sh has no pipefail; carry the command's status out of the pipeline in a file.
	{ "$@" 2>&1; echo $? >"$log.status"; } | tee "$log"
	status=$(cat "$log.status")
	rm -f "$log.status"
else
	"$@" >"$log" 2>&1
	status=$?
fi
elapsed=$(( $(date +%s) - start ))

detail=$(sh -c "$summary" <"$log" 2>/dev/null | tail -n 1)
if [ "$status" -eq 0 ]; then
	printf '%s  %s✓%s %-30s %s%s%s %s(%ss)%s\n' \
		"$cr" "$green" "$reset" "$label" "$bold" "$detail" "$reset" "$dim" "$elapsed" "$reset"
	exit 0
fi

printf '%s  %s✗ %s%s\n' "$cr" "$red" "$label" "$reset"
printf '%s--- last 40 lines of %s ---%s\n' "$dim" "$log" "$reset"
tail -n 40 "$log"
exit 1
