"""Create a Windows desktop shortcut (.lnk) for Olay Ani."""
import subprocess, pathlib, os

PROJE = pathlib.Path(r"C:\Users\ck\Downloads\PROJELER\PROJELER\Olay-Ani-otomasyon")
target = str(PROJE / ".venv" / "Scripts" / "pythonw.exe")
arguments = f'"{PROJE / "uygulama.py"}"'
desktop = pathlib.Path(os.environ["USERPROFILE"]) / "Desktop"
shortcut = str(desktop / "Olay Anı.lnk")
workdir = str(PROJE)

# Use PowerShell COM to create .lnk
ps_script = f"""
$ws = New-Object -ComObject WScript.Shell
$sc = $ws.CreateShortcut("{shortcut}")
$sc.TargetPath = "{target}"
$sc.Arguments = '{arguments}'
$sc.WorkingDirectory = "{workdir}"
$sc.Description = "Olay Ani Otomasyon"
$sc.Save()
Write-Host "Shortcut created: {shortcut}"
"""

result = subprocess.run(
    ["powershell", "-NoProfile", "-Command", ps_script],
    capture_output=True, text=True
)
print(result.stdout)
if result.stderr:
    print("STDERR:", result.stderr)
print("Done!" if result.returncode == 0 else f"Failed with code {result.returncode}")
