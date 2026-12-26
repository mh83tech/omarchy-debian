#!/bin/sh
set -eu

MESA_COMMIT="${MESA_COMMIT:-73b2de939592cc5ed0b6a051616df2cec567cb20}"
MESA_SHA256="${MESA_SHA256:-e005fd1da36e436ebd825e704815b0eadf7d03fc1a2f745eef6fd5287bc59c87}"
MESA_URL="https://github.com/OrchardLinux/mesa/archive/${MESA_COMMIT}.tar.gz"
OUTPUT="${1:?usage: build-inside.sh OUTPUT_TAR_GZ}"

WORK=/tmp/mesa-work
SRC="${WORK}/mesa-${MESA_COMMIT}"
BUILD="${WORK}/build"
STAGE="${WORK}/stage"
CACHE=/cache

mkdir -p "$WORK" "$STAGE" "$CACHE"
TARBALL="${CACHE}/mesa-${MESA_COMMIT}.tar.gz"

if [ ! -f "$TARBALL" ]; then
    echo "Downloading OrchardLinux/mesa ${MESA_COMMIT}..." >&2
    curl -fsSL --retry 3 -o "${TARBALL}.part" "$MESA_URL"
    mv "${TARBALL}.part" "$TARBALL"
fi
echo "${MESA_SHA256}  ${TARBALL}" | sha256sum -c - >&2

rm -rf "$SRC" "$BUILD" "$STAGE"
mkdir -p "$STAGE"
tar -xf "$TARBALL" -C "$WORK"

grep -q "'sgx'" "${SRC}/meson.options" || {
    echo "Error: 'sgx' gallium driver option not found in meson.options" >&2
    exit 1
}

export PKG_CONFIG_PATH="/usr/lib/arm-linux-gnueabihf/pkgconfig:/usr/share/pkgconfig"
export PKG_CONFIG_LIBDIR="/usr/lib/arm-linux-gnueabihf/pkgconfig:/usr/share/pkgconfig"
ln -sf /usr/bin/arm-linux-gnueabihf-nm /usr/local/bin/nm

if [ -n "${WP_VERSION:-}" ] && [ -f "/cache/wayland-protocols-${WP_VERSION}.tar.gz" ]; then
    echo "${WP_SHA256}  /cache/wayland-protocols-${WP_VERSION}.tar.gz" | sha256sum -c - >&2
    rm -rf "${WORK}/wayland-protocols-${WP_VERSION}"
    tar -xf "/cache/wayland-protocols-${WP_VERSION}.tar.gz" -C "$WORK"
    rm -rf /usr/share/wayland-protocols
    mkdir -p /usr/share/wayland-protocols /usr/share/pkgconfig
    cp -a "${WORK}/wayland-protocols-${WP_VERSION}/stable" \
          "${WORK}/wayland-protocols-${WP_VERSION}/unstable" \
          "${WORK}/wayland-protocols-${WP_VERSION}/staging" \
          "${WORK}/wayland-protocols-${WP_VERSION}/experimental" \
          /usr/share/wayland-protocols/
    cat > /usr/share/pkgconfig/wayland-protocols.pc <<EOF
prefix=/usr
datarootdir=\${prefix}/share
pkgdatadir=\${pc_sysrootdir}\${datarootdir}/wayland-protocols

Name: Wayland Protocols
Description: Wayland protocol files
Version: ${WP_VERSION}
EOF
fi

meson setup "$SRC" "$BUILD" \
    --cross-file /recipe/armhf-cross.ini \
    --prefix=/opt/orchard-mesa \
    --libdir=lib/arm-linux-gnueabihf \
    --buildtype=release \
    -Db_ndebug=true \
    -Db_lto=false \
    -Dwrap_mode=nodownload \
    -Dllvm=disabled \
    -Dvulkan-drivers= \
    -Dgallium-drivers=sgx,softpipe \
    -Dplatforms=wayland \
    -Dglx=disabled \
    -Dgles1=disabled \
    -Dgles2=enabled \
    -Degl=enabled \
    -Dgbm=enabled \
    -Dglvnd=enabled \
    -Dopengl=true \
    -Dzstd=disabled \
    -Dshader-cache=disabled \
    -Dgallium-va=disabled \
    -Dgallium-rusticl=false \
    -Dgallium-extra-hud=false \
    -Dvideo-codecs= \
    -Dtools= \
    -Dvulkan-layers= \
    -Dbuild-tests=false \
    -Dvalgrind=disabled \
    -Dlibunwind=disabled \
    -Dteflon=false \
    -Dlmsensors=disabled \
    -Dmicrosoft-clc=disabled \
    -Dspirv-tools=disabled

ninja -C "$BUILD"
DESTDIR="$STAGE" meson install -C "$BUILD" --no-rebuild

# Strip installed shared libraries to minimize flash footprint on 16 GB A1432.
find "$STAGE/opt/orchard-mesa" -type f -name '*.so*' -exec arm-linux-gnueabihf-strip --strip-unneeded {} +

# Ensure vendor JSON resolves directly to /opt/orchard-mesa so apt upgrades never hijack GLVND.
VENDOR_JSON="$STAGE/opt/orchard-mesa/share/glvnd/egl_vendor.d/50_mesa.json"
test -f "$VENDOR_JSON"
python3 - "$VENDOR_JSON" <<'PY'
import json, sys
from pathlib import Path
p = Path(sys.argv[1])
data = json.loads(p.read_text())
data['ICD']['library_path'] = '/opt/orchard-mesa/lib/arm-linux-gnueabihf/libEGL_mesa.so.0'
p.write_text(json.dumps(data, indent=2) + '\n')
PY

# Verify expected SGX543 and softpipe artifacts exist (pure-Wayland Mesa 27 links directly to libgallium).
GALLIUM=$(ls "$STAGE"/opt/orchard-mesa/lib/arm-linux-gnueabihf/libgallium-*.so)
echo "Built gallium library: $GALLIUM" >&2
grep -q "apple_sgx" "$GALLIUM"
grep -q "softpipe" "$GALLIUM"
for f in \
    lib/arm-linux-gnueabihf/libEGL_mesa.so.0 \
    lib/arm-linux-gnueabihf/libgbm.so.1 \
    lib/arm-linux-gnueabihf/gbm/dri_gbm.so \
    share/glvnd/egl_vendor.d/50_mesa.json; do
    test -e "$STAGE/opt/orchard-mesa/$f" || { echo "Missing artifact: $f" >&2; exit 1; }
done
printf 'gallium=sgx,softpipe\n' > "$STAGE/opt/orchard-mesa/share/orchard-mesa-sgx.txt"

# Cross-compile Orchard's gpu-probe against our /opt/orchard-mesa GBM + armhf EGL/GLESv2/libdrm.
mkdir -p "$STAGE/usr/lib/omarchy-debian"
arm-linux-gnueabihf-gcc -O2 -Wall -Wextra \
    -march=armv7-a -mfpu=vfpv3-d16 -mfloat-abi=hard \
    -I"${SRC}/src/gbm/main" \
    /recipe/gpu-probe.c \
    -o "$STAGE/usr/lib/omarchy-debian/gpu-probe" \
    -Wl,-rpath,/opt/orchard-mesa/lib/arm-linux-gnueabihf \
    -L"${BUILD}/src/gbm" -lgbm \
    $(PKG_CONFIG_LIBDIR=/usr/lib/arm-linux-gnueabihf/pkgconfig:/usr/share/pkgconfig pkg-config --cflags --libs egl glesv2 libdrm)
arm-linux-gnueabihf-strip --strip-unneeded "$STAGE/usr/lib/omarchy-debian/gpu-probe"

# Include Mesa license file.
mkdir -p "$STAGE/opt/orchard-mesa/share/licenses/mesa"
cp "${SRC}/docs/license.rst" "$STAGE/opt/orchard-mesa/share/licenses/mesa/license.rst"

# Ensure deterministic ownership (root:root) and pack into output tarball.
tar --numeric-owner --owner=0 --group=0 --sort=name --mtime='UTC 2026-01-01' \
    -C "$STAGE" -cf - . | gzip -n -6 > "$OUTPUT"
echo "Packaged Mesa SGX543 armhf tarball: $OUTPUT" >&2
