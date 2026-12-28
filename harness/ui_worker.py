"""Run inside the pinned UI image. The module is mounted read-only at /app."""
from pathlib import Path
import subprocess
import sys
import time


def run():
    entry = "/app/service.pyz" if "--artifact" in sys.argv else "/app"
    with subprocess.Popen([sys.executable, "-I", "-B", entry], cwd="/tmp",
                          stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL) as service:
        try:
            for _ in range(160):
                if service.poll() is not None:
                    raise RuntimeError("Service exited")
                try:
                    port = int(Path("/tmp/port").read_text(encoding="ascii"))
                    break
                except FileNotFoundError:
                    time.sleep(0.05)
            else:
                raise TimeoutError("Service startup")
            args = ["node", "/app/registration.cjs", str(port)]
            args.extend(sys.argv[1:])
            subprocess.run(args, check=True, timeout=85)
        finally:
            service.kill()


if __name__ == "__main__":
    run()
