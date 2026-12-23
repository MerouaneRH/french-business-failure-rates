#!/bin/sh
# Install a pinned, checksum-verified gitleaks inside the repository (.tools/, not versioned).
set -eu
version=8.30.1
case "$(uname -s)-$(uname -m)" in
  Darwin-arm64) asset=darwin_arm64; sum=b40ab0ae55c505963e365f271a8d3846efbc170aa17f2607f13df610a9aeb6a5 ;;
  Linux-x86_64) asset=linux_x64; sum=551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb ;;
  *) echo "unsupported platform" >&2; exit 1 ;;
esac
cd "$(git rev-parse --show-toplevel)"
mkdir -p .tools
archive=.tools/gitleaks.tar.gz
curl -fsSL -o "$archive" \
  "https://github.com/gitleaks/gitleaks/releases/download/v${version}/gitleaks_${version}_${asset}.tar.gz"
echo "${sum}  ${archive}" | shasum -a 256 -c -
tar -xzf "$archive" -C .tools gitleaks
rm "$archive"
.tools/gitleaks version
