#!/bin/bash
# Sign (and notarize) macOS apps, plugins and disk images.
#   packaging/macos/sign.sh Thing.app Thing.clap Thing.vst3 Thing.dmg ...
#
# With no certificate set, everything gets an ad-hoc signature, as before.
# These GitHub secrets switch on real signing (same names in every app's repo):
#   APPLE_CERT_P12        base64 of the "Developer ID Application" certificate (.p12)
#   APPLE_CERT_PASSWORD   the .p12's export password
#   APPLE_SIGN_IDENTITY   "Developer ID Application: Your Name (TEAMID)"
#   APPLE_ID, APPLE_TEAM_ID, APPLE_APP_PASSWORD   for Apple's notary service
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"

if [ -z "${APPLE_CERT_P12:-}" ]; then
    echo "No Apple certificate: ad-hoc signatures (Apple Silicon won't run unsigned code at all)"
    for f in "$@"; do codesign --force --deep -s - "$f"; done
    exit 0
fi
for v in APPLE_CERT_PASSWORD APPLE_SIGN_IDENTITY APPLE_ID APPLE_TEAM_ID APPLE_APP_PASSWORD; do
    [ -n "${!v:-}" ] || { echo "::error::APPLE_CERT_P12 is set but $v is missing"; exit 1; }
done

# the certificate goes in a throwaway keychain
tmp="$(mktemp -d)"
kc="$tmp/sign.keychain-db"
kcp="$(uuidgen)"
trap 'security delete-keychain "$kc" 2>/dev/null || true; rm -rf "$tmp"' EXIT
echo "$APPLE_CERT_P12" | base64 --decode > "$tmp/cert.p12"
security create-keychain -p "$kcp" "$kc"
security set-keychain-settings -lut 21600 "$kc"
security unlock-keychain -p "$kcp" "$kc"
security import "$tmp/cert.p12" -P "$APPLE_CERT_PASSWORD" -T /usr/bin/codesign -f pkcs12 -k "$kc"
security set-key-partition-list -S apple-tool:,apple: -s -k "$kcp" "$kc" >/dev/null
security list-keychains -d user -s "$kc" $(security list-keychains -d user | tr -d '"')

mkdir "$tmp/upload"
for f in "$@"; do
    opts=(--force --timestamp --options runtime --sign "$APPLE_SIGN_IDENTITY")
    case "$f" in
        *.app)
            # everything inside is signed first: libraries and programs, then Qt's
            # frameworks (deepest first), then the app around them
            find "$f/Contents" -type f -print0 | while IFS= read -r -d '' x; do
                if file -b "$x" | grep -q "Mach-O"; then
                    codesign --force --timestamp --options runtime --sign "$APPLE_SIGN_IDENTITY" "$x"
                fi
            done
            find "$f/Contents" -depth -type d -name "*.framework" -print0 | while IFS= read -r -d '' x; do
                codesign --force --timestamp --options runtime --sign "$APPLE_SIGN_IDENTITY" "$x"
            done
            opts+=(--entitlements "$here/entitlements.plist") ;;
        *.dmg) opts=(--force --timestamp --sign "$APPLE_SIGN_IDENTITY") ;;
    esac
    codesign "${opts[@]}" "$f"
    codesign --verify --strict --verbose=2 "$f"
    cp -R "$f" "$tmp/upload/"
done

echo "Notarizing (usually a few minutes)..."
ditto -c -k "$tmp/upload" "$tmp/upload.zip"
auth=(--apple-id "$APPLE_ID" --team-id "$APPLE_TEAM_ID" --password "$APPLE_APP_PASSWORD")
xcrun notarytool submit "$tmp/upload.zip" "${auth[@]}" --wait | tee "$tmp/result.txt"
if ! grep -q "status: Accepted" "$tmp/result.txt"; then
    id="$(sed -n 's/^ *id: //p' "$tmp/result.txt" | head -1)"
    [ -z "$id" ] || xcrun notarytool log "$id" "${auth[@]}" || true
    echo "::error::Apple didn't accept the upload; the reasons are above"
    exit 1
fi
# attach Apple's approval, so it opens offline too (a bare program can't hold one)
for f in "$@"; do
    case "$f" in *.app|*.clap|*.vst3|*.dmg) xcrun stapler staple "$f" ;; esac
done
