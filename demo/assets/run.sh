#!/usr/bin/env bash
# Discovery 3: every URL inside the Quaternius pack pages (download buttons are script links)
set -u
O=demo/assets/out; mkdir -p "$O"
UA="Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 Chrome/124 Safari/537.36"
: > "$O/quaternius_urls.txt"
for p in animatedmen animatedwomen universalanimationlibrary furniture downtowncitymegakit ultimateanimatedcharacter; do
  html=$(curl -sSL -A "$UA" --max-time 40 "https://quaternius.com/packs/$p.html")
  echo "== $p" >> "$O/quaternius_urls.txt"
  echo "$html" | grep -oE "https?://[^\"' <>)]+" | grep -viE "creativecommons|twitter|patreon\.com/quaternius$|fonts\.|googleapis|gstatic" | sort -u >> "$O/quaternius_urls.txt"
  echo "$html" | grep -oiE "(onclick|window\.open|location)[^>]{0,160}" | grep -viE "license" | head -8 >> "$O/quaternius_urls.txt"
done
curl -sSL -A "$UA" --max-time 40 "https://quaternius.com/assets/js/main.js" | grep -oE "https?://[^\"' <>)]+" | sort -u | head -40 >> "$O/quaternius_urls.txt" || true
