#!/usr/bin/env bash
# Put the chosen Quaternius CC0 models into assets/models, plus three.js r160's FBX loader
set -eu
pip install -q gdown
T=$RUNNER_TEMP/q; mkdir -p "$T"
declare -A P=( [animatedmen]=17LibivOaUidsQhSkcxP3YYvDr0n7wIwu [animatedwomen]=1c13R--fMqdR6r2MRlcKKsbPky0__T-yJ [furniture]=1CLWStkb7cipC1ZdTunYJXKVqEVwtXWXK )
for k in "${!P[@]}"; do mkdir -p "$T/$k"; gdown -q --folder "https://drive.google.com/drive/folders/${P[$k]}" -O "$T/$k" || true; done
M=assets/models/quaternius; mkdir -p "$M/men" "$M/women" "$M/furniture"
cp "$T"/animatedmen/FBX/Smooth_Male_*.fbx "$M/men/"; cp "$T"/animatedmen/License.txt "$M/men/" || true
cp "$T"/animatedwomen/FBX/*.fbx "$M/women/" 2>/dev/null || true; cp "$T"/animatedwomen/License.txt "$M/women/" || true
cp "$T"/furniture/FBX/*.fbx "$M/furniture/"; cp "$T"/furniture/License.txt "$M/furniture/" 2>/dev/null || true
cp "$T"/animatedmen/Blends/Tie.png "$M/men/" 2>/dev/null || true
ls -la "$M"/* > demo/assets/out/models.txt
cat "$M"/men/License.txt >> demo/assets/out/models.txt 2>/dev/null || true
V=assets/vendor/three; B=https://cdn.jsdelivr.net/npm/three@0.160.0/examples/jsm
curl -sSfL "$B/loaders/FBXLoader.js" -o "$V/FBXLoader.js"
curl -sSfL "$B/curves/NURBSCurve.js" -o "$V/NURBSCurve.js"
curl -sSfL "$B/curves/NURBSUtils.js" -o "$V/NURBSUtils.js"
curl -sSfL "$B/libs/fflate.module.js" -o "$V/fflate.module.js"
sed -i "s#from 'three'#from './three.module.js'#; s#'../libs/fflate.module.js'#'./fflate.module.js'#; s#'../curves/NURBSCurve.js'#'./NURBSCurve.js'#" "$V/FBXLoader.js"
sed -i "s#from 'three'#from './three.module.js'#; s#'../curves/NURBSUtils.js'#'./NURBSUtils.js'#" "$V/NURBSCurve.js"
sed -i "s#from 'three'#from './three.module.js'#" "$V/NURBSUtils.js"
grep -n "^import" "$V/FBXLoader.js" "$V/NURBSCurve.js" "$V/NURBSUtils.js" >> demo/assets/out/models.txt
ls "$V" >> demo/assets/out/models.txt
