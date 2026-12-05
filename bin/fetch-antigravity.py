#!/usr/bin/env python3
"""Download Google Antigravity's Linux tarballs into downloads/: the 2.0 app,
the IDE and the agy CLI, each only if it is not there yet. Run on the host, in
the sandbox copy you start the sandbox from; bin/rebuild.sh runs it before
building.

  downloads/antigravity-<platform>.tar.gz        Antigravity 2.0 app
  downloads/antigravity-ide-<platform>.tar.gz    Antigravity IDE
  downloads/antigravity-cli-<platform>.tar.gz    agy CLI
  (each with a .version file next to it)

To update one, delete its .tar.gz and run this again: it then fetches the
version Google offers now. downloads/ is not committed; Antigravity is
Google's software and is not redistributed through this repo.

The app and IDE have no fixed "latest" address and no published checksum, so
their links are read from antigravity.google/download, as community installers
do. The CLI has a version manifest with a SHA-512, which is checked.
Standard library only, Python 3.10+.
"""
import hashlib
import json
import platform
import re
import sys
import tarfile
import urllib.parse
import urllib.request
from pathlib import Path

from sandbox_env import ROOT

DOWNLOAD_PAGE = "https://antigravity.google/download"
CLI_MANIFEST = ("https://antigravity-cli-auto-updater-974169037036.us-central1.run.app"
                "/manifests/{arch}.json")
DOWNLOADS = ROOT / "downloads"
ALLOWED_HOSTS = {"storage.googleapis.com", "edgedl.me.gvt1.com", "dl.google.com"}
# Tarball names on the download page, per product.
PAGE_PRODUCTS = {"antigravity": "Antigravity.tar.gz", "antigravity-ide": "Antigravity%20IDE.tar.gz"}


class FetchError(Exception):
    pass


def platforms() -> tuple[str, str]:
    """(download-page platform, CLI manifest name) for this machine."""
    names = {"x86_64": ("linux-x64", "linux_amd64"), "amd64": ("linux-x64", "linux_amd64"),
             "aarch64": ("linux-arm", "linux_arm64"), "arm64": ("linux-arm", "linux_arm64")}
    found = names.get(platform.machine().lower())
    if not found:
        raise FetchError(f"Antigravity has no Linux build for {platform.machine()}")
    return found


def fetch_text(url: str) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": "agent-sandbox"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read().decode(errors="replace")


def checked_url(url: str) -> str:
    if urllib.parse.urlparse(url).scheme != "https" or urllib.parse.urlparse(url).hostname not in ALLOWED_HOSTS:
        raise FetchError(f"refusing to download from an unexpected address: {url}")
    return url


def find_url(page: str, plat: str, archive: str) -> str:
    pattern = rf"https://[^\s\"'<>]+/{re.escape(plat)}/{re.escape(archive)}"
    urls = sorted(u for u in set(re.findall(pattern, page))
                  if urllib.parse.urlparse(u).hostname in ALLOWED_HOSTS)
    if len(urls) != 1:
        raise FetchError(f"expected one {plat}/{archive} link on {DOWNLOAD_PAGE}, found "
                         f"{len(urls)}: {urls or 'none'}. The page layout may have changed.")
    return urls[0]


def version_of(url: str) -> str:
    match = re.search(r"/(\d+\.\d+\.\d+)-\d+/", url)
    return match.group(1) if match else "unknown"


def download(url: str, target: Path, version: str, sha512: str | None = None) -> None:
    print(f"Downloading {target.name} ({version}): {url}", flush=True)
    DOWNLOADS.mkdir(exist_ok=True)
    partial = target.with_name(target.name + ".part")
    try:
        urllib.request.urlretrieve(checked_url(url), partial)
        if sha512 and hashlib.sha512(partial.read_bytes()).hexdigest() != sha512.lower():
            raise FetchError(f"{url}: SHA-512 does not match the manifest")
        if not tarfile.is_tarfile(partial):
            raise FetchError(f"{url} did not return a tar archive")
    except BaseException:
        partial.unlink(missing_ok=True)
        raise
    partial.rename(target)
    target.with_name(target.name.removesuffix(".tar.gz") + ".version").write_text(version + "\n")


def main() -> int:
    if len(sys.argv) > 1:
        print(__doc__, file=sys.stderr)
        return 2
    failed = False
    try:
        plat, cli_arch = platforms()
    except FetchError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1

    page = None
    for stem, archive in PAGE_PRODUCTS.items():
        target = DOWNLOADS / f"{stem}-{plat}.tar.gz"
        if target.is_file():
            print(f"{target.relative_to(ROOT)}: present (delete it to fetch a newer version)")
            continue
        try:
            page = page or fetch_text(DOWNLOAD_PAGE)
            url = find_url(page, plat, archive)
            download(url, target, version_of(url))
        except (OSError, FetchError) as e:
            print(f"error: {stem}: {e}", file=sys.stderr)
            failed = True

    target = DOWNLOADS / f"antigravity-cli-{plat}.tar.gz"
    if target.is_file():
        print(f"{target.relative_to(ROOT)}: present (delete it to fetch a newer version)")
    else:
        try:
            manifest = json.loads(fetch_text(CLI_MANIFEST.format(arch=cli_arch)))
            if not {"version", "url", "sha512"} <= manifest.keys():
                raise FetchError(f"CLI manifest lacks version/url/sha512: {sorted(manifest)}")
            download(manifest["url"], target, manifest["version"], manifest["sha512"])
        except (OSError, ValueError, FetchError) as e:
            print(f"error: antigravity-cli: {e}", file=sys.stderr)
            failed = True

    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
