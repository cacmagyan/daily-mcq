#!/usr/bin/env bash
# Discovery: what free CC0 3D assets each library offers (output to demo/assets/out/)
set -u
O=demo/assets/out; mkdir -p "$O"
UA="Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 Chrome/124 Safari/537.36"
curl -sSL -A "$UA" "https://api.polyhaven.com/assets?type=models" -o "$O/polyhaven_models.json" || echo fail polyhaven
python3 - <<'PY' > "$O/polyhaven_list.txt"
import json
d=json.load(open('demo/assets/out/polyhaven_models.json'))
for k,v in sorted(d.items()): print(k, '|', v.get('name'), '|', ','.join(v.get('categories',[])), '|', ','.join(v.get('tags',[])[:8]))
PY
for p in "https://quaternius.com/" "https://quaternius.com/packs/ultimateanimatedcharacter.html" "https://quaternius.com/packs/universalanimationlibrary.html" "https://kenney.nl/assets/category:3D" "https://poly.pizza/u/Quaternius"; do
  n=$(echo "$p" | tr -c 'a-zA-Z0-9' '_' | cut -c1-80)
  curl -sSL -A "$UA" --max-time 40 "$p" -o "$O/$n.html" && echo "ok $p $(wc -c < "$O/$n.html")" || echo "fail $p"
done
grep -oE 'href="[^"]*"' "$O"/https___quaternius_com_*.html | sort -u | head -200 > "$O/quaternius_links.txt"
grep -oE 'href="[^"]*(assets/[a-z0-9-]+)"' "$O"/https___kenney_nl_*.html | sort -u > "$O/kenney_links.txt"
grep -oE '(drive\.google\.com|dl\.|\.zip|\.glb|\.gltf)[^"]*' "$O"/*.html | sort -u | head -100 > "$O/download_links.txt"
rm -f "$O"/*.html
