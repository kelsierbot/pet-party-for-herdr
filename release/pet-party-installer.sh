#!/bin/sh
set -eu

version=${1:-latest}
destination=${PET_PARTY_INSTALL_DIR:-"$HOME/.local/bin"}
case "$version" in
  latest) base=https://github.com/kelsierbot/pet-party-for-herdr/releases/latest/download ;;
  v[0-9]*)
    case "$version" in *[!v0-9.]*) echo "Invalid release version." >&2; exit 1 ;; esac
    base="https://github.com/kelsierbot/pet-party-for-herdr/releases/download/$version" ;;
  *) echo "Use latest or a release tag such as v0.1.0." >&2; exit 1 ;;
esac

case "$(uname -s)" in Linux) os=linux ;; Darwin) os=macos ;; *)
    echo "Use the Windows installer on native Windows." >&2; exit 1 ;;
esac
case "$(uname -m)" in x86_64|amd64) arch=x64 ;; arm64|aarch64) arch=arm64 ;; *)
    echo "This CPU is unsupported." >&2; exit 1 ;;
esac

archive="pet-party-$os-$arch.tar.gz"
scratch=$(mktemp -d)
staged=
trap 'rm -rf "$scratch"; if [ -n "$staged" ]; then rm -f "$staged"; fi' EXIT
trap 'exit 1' HUP INT TERM
curl -fsSL "$base/$archive" -o "$scratch/$archive"
curl -fsSL "$base/$archive.sha256" -o "$scratch/checksum"
read -r expected label < "$scratch/checksum"
if [ "$label" != "$archive" ]; then
    echo "Unexpected checksum entry." >&2
    exit 1
fi
if command -v sha256sum >/dev/null 2>&1; then
    actual=$(sha256sum "$scratch/$archive")
else
    actual=$(shasum -a 256 "$scratch/$archive")
fi
if [ "${actual%% *}" != "$expected" ]; then
    echo "The release archive did not pass its SHA-256 check." >&2
    exit 1
fi

umask 077
mkdir -p "$destination"
staged=$(mktemp "$destination/.pet-party.XXXXXX")
tar -xOzf "$scratch/$archive" pet-party > "$staged"
chmod 755 "$staged"
"$staged" --version >/dev/null
mv -f "$staged" "$destination/pet-party"
staged=
printf 'Installed %s\nRun pet-party setup from a terminal with this directory on PATH.\n' "$destination/pet-party"
