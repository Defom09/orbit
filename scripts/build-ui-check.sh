#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
sdk="${ANDROID_SDK_ROOT:-${ANDROID_HOME:-$HOME/Android/Sdk}}"
bt="$sdk/build-tools/36.0.0"
platform="$sdk/platforms/android-35/android.jar"
build="$PWD/android/build/ui-check"
mkdir -p "$build/classes" "$build/dex"
"$bt/aapt2" link -o "$build/base.apk" -I "$platform" --manifest tests/android/AndroidManifest.xml
javac --release 8 -classpath "$platform:android/build/classes" -d "$build/classes" tests/android/src/com/orbit/companion/RadialSmoke.java
jar cf "$build/classes.jar" -C "$build/classes" .
"$bt/d8" --lib "$platform" --classpath android/build/classes.jar --min-api 28 --output "$build/dex" "$build/classes.jar"
cp "$build/base.apk" "$build/unsigned.apk"
python3 - "$build" <<'PY'
import sys,zipfile
from pathlib import Path
b=Path(sys.argv[1])
with zipfile.ZipFile(b/'unsigned.apk','a') as z:
    for p in (b/'dex').glob('*.dex'):z.write(p,p.name)
PY
"$bt/zipalign" -f 4 "$build/unsigned.apk" "$build/aligned.apk"
"$bt/apksigner" sign --ks .runtime/signing/orbit.p12 --ks-pass file:.runtime/signing/password --out "$build/ui-check.apk" "$build/aligned.apk"
