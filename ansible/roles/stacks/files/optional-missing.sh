#!/bin/bash
# For a stack that builds from a clone under ~/projects: prints the source folders and .env files that
# are missing, on one line. Prints nothing for any other stack. Prints no setting's value but *_SRC.
#   optional-missing.sh <stack folder>
set -euo pipefail
cd "$1"
missing=()
optional=0
while read -r var path rest; do
  optional=1
  set_to=""
  [ ! -f .env ] || set_to=$(sed -n "s/^$var=//p" .env | tail -n1 | tr -d "\"'")
  set_to=${set_to//'${HOME}'/$HOME}
  src="${set_to:-$HOME/$path}$rest"
  [ -d "$src" ] || [[ " ${missing[*]-} " == *" $src "* ]] || missing+=("$src")
done < <(sed -nE 's/^ +(context|build): *\$\{([A-Z_]+):-\$\{HOME\}\/(projects\/[^}]+)\}(.*)$/\2 \3 \4/p' compose.yaml)
((optional)) || exit 0
for example in .env.example *.env.example; do
  [ ! -f "$example" ] || [ -f "${example%.example}" ] || missing+=("$PWD/${example%.example}")
done
echo "${missing[*]-}"
