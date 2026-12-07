#!/bin/bash
# macOS 向け .app / .pkg を組み立てる。このスクリプトは macOS 上で実行する。
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
VERSION="$(tr -d '[:space:]' < "$ROOT/VERSION")"
TARGET="${1:-darwin-arm64}"
DIST="$ROOT/dist"
APP="$DIST/VideoTool.app"
PAYLOAD="$ROOT/installer/payload"
SCRIPTS="$ROOT/installer/macos/scripts"

if [[ "$(uname -s)" != "Darwin" ]]; then
  echo "このスクリプトは macOS で実行してください。" >&2
  exit 1
fi

python3 "$ROOT/installer/prepare_payload.py" --target "$TARGET" --out "$PAYLOAD"

rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
cp "$ROOT/installer/macos/VideoTool" "$APP/Contents/MacOS/VideoTool"
chmod +x "$APP/Contents/MacOS/VideoTool"
sed "s/@VERSION@/${VERSION}/g" "$ROOT/installer/macos/Info.plist" > "$APP/Contents/Info.plist"
if grep -q "@VERSION@" "$APP/Contents/Info.plist"; then
  echo "Info.plist still contains @VERSION@" >&2
  exit 1
fi

# ペイロードを Resources へ。runtime はシンボリックリンクではなく実体。
rsync -a --delete "$PAYLOAD/" "$APP/Contents/Resources/"
chmod +x "$APP/Contents/Resources/runtime/bin/python3" || true

if [[ -n "${CODESIGN_IDENTITY:-}" ]]; then
  codesign --force --deep --sign "$CODESIGN_IDENTITY" "$APP"
fi

mkdir -p "$DIST"
PKG="$DIST/VideoTool-${VERSION}.pkg"
STAGE="$(mktemp -d)"
cp -R "$APP" "$STAGE/VideoTool.app"
chmod +x "$SCRIPTS/postinstall"
pkgbuild \
  --root "$STAGE" \
  --identifier local.videotool.app \
  --version "$VERSION" \
  --install-location /Applications \
  --scripts "$SCRIPTS" \
  "$PKG"
rm -rf "$STAGE"

if [[ -n "${PKG_SIGN_IDENTITY:-}" ]]; then
  productsign --sign "$PKG_SIGN_IDENTITY" "$PKG" "$PKG.signed"
  mv "$PKG.signed" "$PKG"
fi

if [[ -n "${NOTARYTOOL_PROFILE:-}" ]]; then
  xcrun notarytool submit "$PKG" --keychain-profile "$NOTARYTOOL_PROFILE" --wait
  xcrun stapler staple "$PKG"
fi

echo "完了: $PKG"
echo "未署名の場合、利用者は Gatekeeper で拒否されます。CODESIGN_IDENTITY / PKG_SIGN_IDENTITY / NOTARYTOOL_PROFILE を設定してください。"
