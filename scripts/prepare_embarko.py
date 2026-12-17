"""Package a built UptimeGuard release for Embarko's Python runtime."""

import subprocess
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend" / "dist"
OUTPUT = ROOT / ".tools" / "uptimeguard-embarko.zip"


def main():
    if not (FRONTEND / "index.html").is_file():
        raise SystemExit("Build the frontend first using npm --prefix frontend run build.")
    requirements = subprocess.check_output(
        [
            "uv",
            "export",
            "--locked",
            "--no-dev",
            "--no-hashes",
            "--no-emit-project",
            "--format",
            "requirements.txt",
        ],
        cwd=ROOT,
        text=True,
    )
    OUTPUT.parent.mkdir(exist_ok=True)
    with ZipFile(OUTPUT, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr("requirements.txt", requirements)
        for name in ("main.py", "alembic.ini"):
            archive.write(ROOT / name, name)
        for directory in ("uptimeguard", "migrations"):
            for source in sorted((ROOT / directory).rglob("*.py")):
                archive.write(source, source.relative_to(ROOT).as_posix())
        for asset in sorted(FRONTEND.rglob("*")):
            if asset.is_file():
                archive.write(asset, (Path("web") / asset.relative_to(FRONTEND)).as_posix())
    print(f"Created {OUTPUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
