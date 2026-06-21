#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$repo_root"

python_bin="${PYTHON:-python3.12}"
version="${APP_VERSION:-$("$python_bin" -c 'from app_config import APP_VERSION; print(APP_VERSION)')}"
package="invoice-ai-ubl"
arch="${DEB_ARCH:-amd64}"
work_dir="build/deb/${package}_${version}_${arch}"

"$python_bin" -m pip install --upgrade pip
"$python_bin" -m pip install -r requirements.txt -r requirements-build.txt
"$python_bin" -m PyInstaller packaging/invoice_ai.spec --clean --noconfirm

rm -rf "$work_dir"
mkdir -p "$work_dir/DEBIAN"
mkdir -p "$work_dir/opt/invoice-ai-ubl"
mkdir -p "$work_dir/usr/bin"
mkdir -p "$work_dir/usr/share/applications"
mkdir -p "$work_dir/usr/share/doc/$package"

install -m 0755 dist/InvoiceAI "$work_dir/opt/invoice-ai-ubl/InvoiceAI"
install -m 0644 RELEASE_NOTES.md "$work_dir/usr/share/doc/$package/RELEASE_NOTES.md"
install -m 0644 LICENSE.md "$work_dir/usr/share/doc/$package/LICENSE.md"

cat > "$work_dir/usr/bin/invoice-ai-ubl" <<'EOF'
#!/usr/bin/env bash
exec /opt/invoice-ai-ubl/InvoiceAI "$@"
EOF
chmod 0755 "$work_dir/usr/bin/invoice-ai-ubl"

cat > "$work_dir/usr/share/applications/invoice-ai-ubl.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=Invoice AI UBL
Comment=Convert PDF invoices to UBL XML
Exec=invoice-ai-ubl
Terminal=false
Categories=Office;Finance;
EOF

installed_size="$(du -sk "$work_dir" | awk '{print $1}')"
cat > "$work_dir/DEBIAN/control" <<EOF
Package: $package
Version: $version
Section: utils
Priority: optional
Architecture: $arch
Maintainer: IceBlackz <noreply@example.com>
Installed-Size: $installed_size
Depends: libc6, libgl1, libegl1, libxkbcommon-x11-0, libxcb-cursor0, libxcb-xinerama0
Homepage: https://github.com/IceBlackz/PDFInvoiceToUBL
Description: Offline PDF invoice extraction to UBL XML
 Invoice AI UBL converts PDF invoices into UBL-style XML with a local
 review workflow and local/server LLM correction support.
EOF

mkdir -p release
dpkg-deb --build --root-owner-group "$work_dir" "release/${package}_${version}_${arch}.deb"
echo "Built release/${package}_${version}_${arch}.deb"
