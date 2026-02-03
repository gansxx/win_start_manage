# Windows Startup Manager (win-startup-manager)

A simple CLI tool to manage Windows startup programs (HKCU).  
Works on **native Windows** and **WSL (Windows Subsystem for Linux)**.

## Prerequisites

- Python 3.9+
- [uv](https://github.com/astral-sh/uv) (Recommended package manager)
- (If on WSL) Access to `reg.exe` (standard in WSL)

## Installation

```bash
# Clone or download this project
uv sync
```

## Usage

Run the script using `uv run`.

### List all startup entries
```bash
uv run startup_manager.py list
```

### Add a new startup program
```bash
uv run startup_manager.py add "MyProgram" "C:\Path\To\Program.exe"
```
*Note: Use double quotes around paths with spaces.*

### Delete a startup program
```bash
uv run startup_manager.py delete "MyProgram"
```

### Update an existing program
```bash
uv run startup_manager.py update "MyProgram" "C:\New\Path\Program.exe"
```

## Features

### 🚀 Automatic Path Resolution
The tool automatically handles path conversion to ensure your startup entries are robust:

- **Executable Lookup**: If you use a command like `python`, it automatically finds the full path (e.g., `C:\Python312\python.exe`).
- **Absolute Paths**: If you reference a local file like `myscript.py`, it automatically converts it to a full absolute path.
- **PowerShell Support**: You can register `.ps1` scripts, and they will be resolved correctly.

**Example:**
Instead of typing:
`uv run startup_manager.py add "MyTask" "C:\Users\Name\AppData\Local\Microsoft\WindowsApps\python.exe G:\Projects\script.py"`

You can simply type:
`uv run startup_manager.py add "MyTask" "python script.py"`

The tool will resolve the paths and register the full-path version in the Registry for you.


