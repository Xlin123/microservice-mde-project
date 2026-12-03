#!/bin/sh
# Run an Ant validation command and succeed only if EVL rejected the model.
#
# Usage: tools/expect-evl-failure.sh ANT_COMMAND...
#
# Example:
#   tools/expect-evl-failure.sh ant -f build.xml -Dmodel.file="$PWD/Bad.uml"
#
# A plain "command failed" check would also pass when Ant fails for an unrelated reason,
# such as missing Papyrus jars, so require build.xml's validation-failure message.
set -u

output=$("$@" 2>&1)
status=$?
printf '%s\n' "$output"

if [ "$status" -eq 0 ]; then
	echo 'expect-evl-failure: validation passed, but the model should have been rejected' >&2
	exit 1
fi
if ! printf '%s\n' "$output" | grep -Eq '[1-9][0-9]* error\(s\) and [0-9]+ warning\(s\) found during validation'; then
	echo 'expect-evl-failure: Ant failed before EVL reported validation errors' >&2
	exit 1
fi

# Each violation starts with a line "[epsilon.evl - <file>] [CON-xx] <title>". Count them per
# constraint, e.g. "SUMMARY 14 violations of 8 constraints: CON-10 x2, CON-22".
printf '%s\n' "$output" |
	sed -n 's/^\[epsilon\.evl[^]]*\] \[\(CON-[0-9]*\)\] .*/\1/p' |
	sort | uniq -c |
	awk '{ total += $1; kinds++; list = list (kinds > 1 ? ", " : "") $2 ($1 > 1 ? " x" $1 : "") }
	     END { printf "SUMMARY %d violations of %d constraints: %s\n", total, kinds, list }'
