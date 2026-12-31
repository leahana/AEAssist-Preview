"""Run AE's off-screen UI suites locally against an already trusted, verified preview."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from common import require
from packages import extract, HOST_ZIP
from verify import validate


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("packages", type=Path)
    cli.add_argument("--simulator", type=Path, required=True,
                     help="Output/Release/Simulator built from the same source revision")
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--suite", choices=("host", "combat", "all"), default="host")
    args = cli.parse_args()
    info = validate(args.packages)
    require(info["plan"]["mode"] == "host", "Supply a full host package")
    report = args.out.resolve()
    report.mkdir(exist_ok=False, parents=True)
    with tempfile.TemporaryDirectory(prefix="ae-ui-") as tmp:
        release = Path(tmp) / "Output/Release"
        sim = release / "Simulator"
        extract(args.packages / HOST_ZIP, release)
        sim.mkdir()
        for folder in ("runtimes/win-x64", "images"):
            shutil.copytree(args.simulator / folder, sim / folder)
        for f in args.simulator.iterdir():
            if f.is_file() and (f.suffix == ".dll" or f.match("AEAssist4.Simulator.*.json")):
                shutil.copyfile(f, sim / f.name)
        for dll in release.glob("AEAssist4*.dll"):
            shutil.copyfile(dll, sim / dll.name)
        shutil.copyfile(release / "AEAssist4.json", sim / "AEAssist4.json")
        subprocess.run(["dotnet", "AEAssist4.Simulator.dll", "--ui-test", f"--suite={args.suite}",
                        "--lang=zh-CN", "--viewport=1440x900", f"--out={report}", f"--acr={release / 'ACR'}"],
                       cwd=sim, env={**os.environ, "TEMP": tmp, "TMP": tmp}, timeout=300, check=True)
    require((report / "report.html").is_file(), "No UI report")


if __name__ == "__main__":
    main()
