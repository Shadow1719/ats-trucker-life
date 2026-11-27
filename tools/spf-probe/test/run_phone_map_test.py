"""Run the Windows phone texture test with isolated PNG fixtures (no installed app data)."""
import subprocess
import sys
import tempfile
from pathlib import Path
from PIL import Image

with tempfile.TemporaryDirectory() as root:
    folder = Path(root)/'ATSDriverExpenses'/'phone-map'
    folder.mkdir(parents=True)
    Image.new('RGB', (288, 528), 'green').save(folder/'frame-1.png')
    Image.new('RGB', (512, 400), 'red').save(folder/'frame-0.png')
    subprocess.run([sys.argv[1], root], check=True)
