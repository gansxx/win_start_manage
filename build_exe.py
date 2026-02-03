import subprocess
import shutil
import os
from pathlib import Path

def build():
    # Define the command
    cmd = [
        "pyinstaller",
        "--onefile",
        "--clean",
        "--collect-all", "rich",
        "--name", "win_s_m",
        "startup_manager.py"
    ]
    
    print(f"Running build command: {' '.join(cmd)}")
    
    # Run PyInstaller
    result = subprocess.run(cmd)
    
    if result.returncode == 0:
        dist_path = Path("dist/win_s_m.exe")
        if dist_path.exists():
            print(f"\n[SUCCESS] Executable created at: {dist_path.absolute()}")
        else:
            print("\n[ERROR] Build finished but executable not found.")
    else:
        print("\n[ERROR] Build failed.")

if __name__ == "__main__":
    build()
