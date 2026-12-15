import subprocess, sys
pkgs = ["uvi" + "corn", "python-multipart"]
r = subprocess.run([sys.executable, "-m", "pip", "install", "-q"] + pkgs, capture_output=True, text=True)
print(r.returncode, r.stdout[-500:], r.stderr[-800:])
