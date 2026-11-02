#!/usr/bin/env bash
# git pre-push hook: refuse to push commits that contain blocked words.
# The word list is NOT in the repo: ~/.config/smedverk/blocklist.txt
#   one case-insensitive regex per line; "allow: <literal text>" lines are ignored when matching.
# Scans commit messages, author lines and every added line of the commits being pushed.
# Bypass (don't): git push --no-verify
LIST="${SMEDVERK_BLOCKLIST:-$HOME/.config/smedverk/blocklist.txt}"
[ -f "$LIST" ] || { echo "pre-push: no blocklist at $LIST; pushing unchecked" >&2; exit 0; }

patterns=$(grep -v -E '^\s*(#|allow:|$)' "$LIST" | paste -sd'|')
[ -n "$patterns" ] || exit 0
allow_sed=(-e "s/^\$//")   # never empty: sed needs at least one script
while IFS= read -r line; do
  lit=${line#allow:}; lit=${lit# }
  [ -n "$lit" ] && allow_sed+=(-e "s/$(printf '%s' "$lit" | sed 's/[][\.*^$/]/\\&/g')//g")
done < <(grep -E '^\s*allow:' "$LIST")

zero=0000000000000000000000000000000000000000
bad=0
while read -r _ local_sha _ remote_sha; do
  [ "$local_sha" = "$zero" ] && continue                       # deleting a branch
  if [ "$remote_sha" = "$zero" ]; then range="$local_sha"; else range="$remote_sha..$local_sha"; fi
  set -o pipefail
  hits=$(git log -p --format='COMMIT %h %an <%ae>%n%B' $range 2>/dev/null \
         | grep -E '^COMMIT |^\+[^+]|^[^+ -@d]' \
         | sed "${allow_sed[@]}" \
         | grep -n -i -E "$patterns" | cut -c1-160 | head -5)
  if [ -n "$hits" ]; then
    echo "pre-push: blocked. Commits in $range contain blocked words:" >&2
    echo "$hits" >&2
    bad=1
  fi
done
[ "$bad" = 0 ] || { echo "Fix or rewrite those commits, then push again." >&2; exit 1; }
