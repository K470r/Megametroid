#!/bin/sh
# MegaMetroid — el nombre de versión de la ROM (Makefile: out/Megametroid_<versión>.bin).
# La versión es el número del último pull request que entró a main (su commit "Merge pull request #N"): beta_062.
# Si hay commits después de ese (una rama de trabajo sin pasar a main), lleva "_dev". Sin git o sin ese commit: beta_000.
cd "$(dirname "$0")/.." || exit 0
m=$(git log -1 --merges --grep='^Merge pull request #' --format='%H %s' 2>/dev/null)
n=$(echo "$m" | sed -n 's/.*Merge pull request #\([0-9][0-9]*\).*/\1/p')
[ -n "$n" ] || { echo beta_000; exit 0; }
v=$(printf 'beta_%03d' "$n")
d=$(git rev-list --count "${m%% *}..HEAD" 2>/dev/null)
[ "${d:-0}" -gt 0 ] && v="${v}_dev"
echo "$v"
