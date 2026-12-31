$ErrorActionPreference = "Stop"
$py = if (Get-Command py -ErrorAction SilentlyContinue) { "py" } else { "python" }
& $py -3 -m venv .venv
& .\.venv\Scripts\python.exe -m pip install --upgrade pip
& .\.venv\Scripts\python.exe -m pip install -e ".[telegram,mount,dev]"
& .\.venv\Scripts\python.exe scripts\install.py
Write-Host "T-Drive installed. Double-click the T-Drive shortcut on your Desktop to start."
