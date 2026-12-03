#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
sdk="${ANDROID_SDK_ROOT:-${ANDROID_HOME:-$HOME/Android/Sdk}}"
bt="$sdk/build-tools/36.0.0"
platform="$sdk/platforms/android-35/android.jar"
build="$PWD/android/build"
mkdir -p "$build/classes" "$build/dex" "$build/generated" artifacts .runtime/signing
chmod 700 .runtime/signing
"$bt/aapt2" compile --dir android/res -o "$build/resources.zip"
"$bt/aapt2" link -o "$build/base.apk" -I "$platform" --manifest android/AndroidManifest.xml --java "$build/generated" "$build/resources.zip"
find android/src "$build/generated" -name '*.java' > "$build/sources.txt"
javac --release 8 -classpath "$platform" -d "$build/classes" @"$build/sources.txt"
jar cf "$build/classes.jar" -C "$build/classes" .
"$bt/d8" --lib "$platform" --min-api 28 --output "$build/dex" "$build/classes.jar"
cp "$build/base.apk" "$build/unsigned.apk"
python3 - "$build" <<'PY'
import sys,zipfile
from pathlib import Path
b=Path(sys.argv[1])
with zipfile.ZipFile(b/'unsigned.apk','a') as z:
    for p in (b/'dex').glob('*.dex'): z.write(p,p.name)
PY
"$bt/zipalign" -f 4 "$build/unsigned.apk" "$build/aligned.apk"
if [ ! -f .runtime/signing/orbit.p12 ]; then
    python3 - <<'PY'
import secrets,os
p='.runtime/signing/password'
fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
with os.fdopen(fd,'w') as f:f.write(secrets.token_urlsafe(32))
PY
    keytool -genkeypair -keystore .runtime/signing/orbit.p12 -storetype PKCS12 -storepass:file .runtime/signing/password -alias orbit -keyalg RSA -keysize 3072 -validity 3650 -dname 'CN=Orbit Personal App' >/dev/null
    chmod 600 .runtime/signing/orbit.p12
fi
"$bt/apksigner" sign --ks .runtime/signing/orbit.p12 --ks-pass file:.runtime/signing/password --out artifacts/orbit.apk "$build/aligned.apk"
"$bt/apksigner" verify --verbose artifacts/orbit.apk
sha256sum artifacts/orbit.apk > artifacts/orbit.apk.sha256
printf 'APK ready: %s/artifacts/orbit.apk\n' "$PWD"
