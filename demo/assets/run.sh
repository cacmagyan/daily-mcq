#!/usr/bin/env bash
# Download Quaternius CC0 packs (public Google Drive folders) and keep their glTF/GLB files
set -u
O=demo/assets/out; mkdir -p "$O" demo/assets/raw
pip install -q gdown
T=$RUNNER_TEMP/q; mkdir -p "$T"
declare -A P=( [animatedmen]=17LibivOaUidsQhSkcxP3YYvDr0n7wIwu [animatedwomen]=1c13R--fMqdR6r2MRlcKKsbPky0__T-yJ [furniture]=1CLWStkb7cipC1ZdTunYJXKVqEVwtXWXK )
: > "$O/tree.txt"
for k in "${!P[@]}"; do
  mkdir -p "$T/$k"
  gdown --folder "https://drive.google.com/drive/folders/${P[$k]}" -O "$T/$k" --remaining-ok -q >> "$O/gdown.log" 2>&1 || echo "gdown failed $k" >> "$O/gdown.log"
  echo "== $k" >> "$O/tree.txt"
  (cd "$T/$k" && find . -type f -printf "%s %p\n" | sort -k2) >> "$O/tree.txt"
done
# keep glb/gltf(+bin+textures) up to 60 MB total
python3 - <<'PY'
import os, shutil, pathlib
T=pathlib.Path(os.environ['RUNNER_TEMP'])/'q'; out=pathlib.Path('demo/assets/raw'); total=0
for f in sorted(T.rglob('*')):
    if f.is_file() and f.suffix.lower() in ('.glb', '.gltf', '.bin') and '/fbx' not in str(f).lower():
        if total + f.stat().st_size > 60e6: break
        d = out / f.relative_to(T); d.parent.mkdir(parents=True, exist_ok=True); shutil.copy(f, d); total += f.stat().st_size
for f in T.rglob('*'):
    if f.is_file() and 'licen' in f.name.lower():
        d = out / f.relative_to(T); d.parent.mkdir(parents=True, exist_ok=True); shutil.copy(f, d)
print('kept', total)
PY
