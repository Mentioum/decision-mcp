"""Exercise the release installer against this runner's real archive before publishing."""

import os
import shutil
import subprocess
import tempfile
import threading
import tomllib
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERSION = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
WINDOWS = os.name == "nt"


def check_install():
    script = ROOT / "scripts" / ("install.ps1" if WINDOWS else "install.sh")
    command = ["powershell.exe", "-NoProfile", "-NonInteractive", "-File"] if WINDOWS else ["sh"]
    with tempfile.TemporaryDirectory(prefix="install test ") as temp:
        work = Path(temp)
        public = work / "download"
        public.mkdir()
        manifest = (ROOT / "dist/SHA256SUMS").read_text()
        digest, filename = manifest.strip().split()
        shutil.copyfile(ROOT / "dist" / filename, public / filename)
        handler = partial(SimpleHTTPRequestHandler, directory=str(public))
        with ThreadingHTTPServer(("127.0.0.1", 0), handler) as httpd:
            threading.Thread(target=httpd.serve_forever, daemon=True).start()
            try:
                # Replace only the URL in a temporary copy. No mirror switch in the installer.
                origin = "https://github.com/Mentioum/decision-mcp/releases/download/v$version"
                text = script.read_text()
                assert text.count(origin) == 1
                local = work / script.name
                local.write_text(text.replace(origin, f"http://127.0.0.1:{httpd.server_port}"))

                def install():
                    return subprocess.run([*command, local], check=False, cwd=work, timeout=90)

                dest = work / f"decision-mcp-{VERSION}"
                sums = public / "SHA256SUMS"
                sums.write_text(manifest.replace(digest, "0" * 64))
                assert install().returncode != 0 and not dest.exists()
                assert not list(work.glob(".decision-mcp.*"))

                sums.write_text("0" * 64 + "  another-platform.zip\n" + manifest)
                assert install().returncode == 0
                for asset in (
                    "README.md",
                    "INSTALL.md",
                    "CHANGELOG.md",
                    "LICENSE",
                    "docs/banner.png",
                    "docs/rubric-to-tool.png",
                    "docs/reference.md",
                    "examples/support-v1.json",
                    "examples/decision-mcp.service",
                ):
                    assert (dest / asset).read_bytes() == (ROOT / asset).read_bytes(), asset
                binary = dest / ("decision-mcp.exe" if WINDOWS else "decision-mcp")
                assert subprocess.check_output([binary, "--version"], text=True).strip() == VERSION

                (dest / "README.md").write_text("keep local changes")
                assert install().returncode != 0
                assert (dest / "README.md").read_text() == "keep local changes"
                assert not list(work.glob(".decision-mcp.*"))
            finally:
                httpd.shutdown()


if __name__ == "__main__":
    check_install()
    print("Installer verified the archive and protected the existing installation")
