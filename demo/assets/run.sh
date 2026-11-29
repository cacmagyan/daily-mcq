#!/usr/bin/env bash
# Discovery 2: download links on Quaternius pack pages (CC0)
set -u
O=demo/assets/out; mkdir -p "$O"
UA="Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 Chrome/124 Safari/537.36"
: > "$O/quaternius_packs.txt"
for p in ultimateanimatedcharacter animatedmen animatedwomen animatedman animatedwoman universalanimationlibrary furniture downtowncitymegakit buildings backgroundposedhumans; do
  html=$(curl -sSL -A "$UA" --max-time 40 "https://quaternius.com/packs/$p.html")
  echo "== $p ($(echo "$html" | wc -c) bytes)" >> "$O/quaternius_packs.txt"
  echo "$html" | grep -oiE '(href|src)="[^"]+"' | grep -viE '\.(css|js|png|jpg|webp|ico)"|fonts' | sort -u >> "$O/quaternius_packs.txt"
  echo "$html" | grep -oiE 'licen[^<]{0,80}' | head -3 >> "$O/quaternius_packs.txt"
done
