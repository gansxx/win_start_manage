import sys
import os
import shutil
import subprocess
import re
from typing import Optional, List, Tuple
import typer
import shlex
from rich.console import Console
from rich.table import Table
from rich import print as rprint

app = typer.Typer(help="Manage Windows Startup (HKCU\\...\\Run)")
console = Console()

REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
REG_ROOT_NAME = "HKCU"  # HKEY_CURRENT_USER

def resolve_command_path(command_str: str) -> str:
    """
    Attempts to resolve the full path of the executable and arguments.
    1. Resolves executables (e.g., 'python') to full path using shutil.which.
    2. Resolves relative file paths (e.g., 'script.py') to absolute paths if they exist locally.
    """
    try:
        # posix=False preserves backslashes on Windows
        parts = shlex.split(command_str, posix=False)
    except ValueError:
        return command_str  # Parsing failed, return as-is
    
    if not parts:
        return command_str

    resolved_parts = []
    
    # 1. Handle Executable (First token)
    exe = parts[0]
    
    # Auto-wrap .ps1 files with PowerShell
    if exe.lower().endswith(".ps1"):
        full_ps1 = os.path.abspath(exe) if not os.path.isabs(exe) else exe
        if os.path.exists(full_ps1):
            # Transform to: powershell.exe -ExecutionPolicy Bypass -File "path\to\script.ps1"
            # We re-parse this to let the rest of the logic handle it, or just return immediately.
            new_cmd = f'powershell.exe -ExecutionPolicy Bypass -File "{full_ps1}"'
            # Add remaining arguments if any
            if len(parts) > 1:
                new_cmd += " " + " ".join(parts[1:])
            # Re-run resolution in case powershell.exe path needs finding
            return resolve_command_path(new_cmd)

    full_exe = shutil.which(exe)
    if full_exe:
        resolved_parts.append(full_exe)
    else:
        # If not found in PATH, check if it's a local file
        if os.path.exists(exe) and not os.path.isabs(exe):
            resolved_parts.append(os.path.abspath(exe))
        else:
            resolved_parts.append(exe)

    # 2. Handle Arguments
    for arg in parts[1:]:
        # If argument looks like a local file, make it absolute
        # (check exists first to avoid messing up flags/strings)
        if os.path.exists(arg) and not os.path.isabs(arg):
            resolved_parts.append(os.path.abspath(arg))
        else:
            resolved_parts.append(arg)

    # Reconstruct command line safely for Windows
    return subprocess.list2cmdline(resolved_parts)

class RegistryManager:
    """
    Abstracts Windows Registry access.
    Supports native Windows (winreg) and WSL (reg.exe).
    """
    def __init__(self):
        self.is_wsl = "microsoft" in os.uname().release.lower() if hasattr(os, "uname") else False
        self.is_windows = sys.platform == "win32"
        
        if not self.is_windows and not self.is_wsl:
            rprint("[bold red]Error:[/bold red] This script must be run on Windows or WSL.")
            sys.exit(1)

    def _run_reg_cmd(self, args: List[str]) -> subprocess.CompletedProcess:
        """Run reg.exe command for WSL interop."""
        cmd = ["reg.exe"] + args
        # Run without text=True to get raw bytes, then manually decode
        result = subprocess.run(cmd, capture_output=True)
        
        stdout_decoded = ""
        stderr_decoded = ""
        
        # Try decoding stdout
        # Priority: GBK (likely for this env), UTF-8, CP1252. 
        # UTF-16LE is dangerous as it consumes ASCII as garbage Chinese, so only try it if others fail 
        # or if we detect BOM (not handled here, but unlikely if GBK works).
        for encoding in ["gbk", "utf-8", "cp1252", "utf-16le"]:
            try:
                decoded = result.stdout.decode(encoding)
                # Sanity check: If we decoded as UTF-16LE but it was actually ASCII, we get distinct Chinese/Korean chars.
                # If it looks like valid Registry output (contains "HKEY" or "REG_SZ"), it's good.
                # However, raw decode is safer if we just trust the order.
                stdout_decoded = decoded
                break
            except UnicodeDecodeError:
                continue
        else:
             stdout_decoded = result.stdout.decode("utf-8", errors="replace")

        # Try decoding stderr
        for encoding in ["gbk", "utf-8", "cp1252", "utf-16le"]:
            try:
                stderr_decoded = result.stderr.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
        else:
            stderr_decoded = result.stderr.decode("utf-8", errors="replace")
            
        # Patch the result object to have string attributes
        result.stdout = stdout_decoded
        result.stderr = stderr_decoded
        return result

    def list_entries(self) -> List[Tuple[str, str]]:
        entries = []
        if self.is_windows:
            import winreg
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_PATH, 0, winreg.KEY_READ) as key:
                    info = winreg.QueryInfoKey(key)
                    for i in range(info[1]):
                        name, value, _ = winreg.EnumValue(key, i)
                        entries.append((name, value))
            except FileNotFoundError:
                pass # Key might not exist yet
        else:
            # WSL Mode using reg.exe query
            full_path = f"{REG_ROOT_NAME}\\{REG_PATH}"
            result = self._run_reg_cmd(["query", full_path])
            if result.returncode == 0:
                lines = result.stdout.strip().splitlines()
                # Regex to match: Name   Type   Value
                # Matches start of line (after strip), capture name non-greedy, 
                # then whitespace, then REG type, then whitespace, then value.
                pattern = re.compile(r"^\s*(.*?)\s+(REG_[A-Z_]+)\s+(.*)$")
                
                for line in lines:
                    # DEBUG: Print line content to debug parsing
                    # rprint(f"[dim]Debug Line: {repr(line)}[/dim]")
                    match = pattern.match(line)
                    if match:
                        name = match.group(1).strip()
                        # val_type = match.group(2) # Not used currently
                        value = match.group(3).strip()
                        # Filter out the key itself if it appears in output (sometimes reg query shows the queried key path)
                        if name and value and name != full_path and "HKEY_" not in name:
                            entries.append((name, value))
        return entries

    def add_entry(self, name: str, path: str) -> bool:
        if self.is_windows:
            import winreg
            try:
                with winreg.CreateKey(winreg.HKEY_CURRENT_USER, REG_PATH) as key:
                    winreg.SetValueEx(key, name, 0, winreg.REG_SZ, path)
                return True
            except Exception as e:
                rprint(f"[bold red]Native Error:[/bold red] {e}")
                return False
        else:
            # WSL Mode
            full_path = f"{REG_ROOT_NAME}\\{REG_PATH}"
            # /v name /t REG_SZ /d path /f (force overwrite)
            result = self._run_reg_cmd(["add", full_path, "/v", name, "/t", "REG_SZ", "/d", path, "/f"])
            if result.returncode != 0:
                rprint(f"[bold red]Reg Error:[/bold red] {result.stderr}")
                return False
            return True

    def delete_entry(self, name: str) -> bool:
        if self.is_windows:
            import winreg
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_PATH, 0, winreg.KEY_SET_VALUE) as key:
                    winreg.DeleteValue(key, name)
                return True
            except FileNotFoundError:
                rprint(f"[yellow]Entry '{name}' not found.[/yellow]")
                return False
            except Exception as e:
                rprint(f"[bold red]Native Error:[/bold red] {e}")
                return False
        else:
            # WSL Mode
            full_path = f"{REG_ROOT_NAME}\\{REG_PATH}"
            # /v name /f (force delete)
            result = self._run_reg_cmd(["delete", full_path, "/v", name, "/f"])
            if result.returncode != 0:
                # Check if it was "not found" or actual error
                if "Find" in result.stderr or "ERROR" in result.stdout:
                     rprint(f"[yellow]Entry '{name}' not found or error occurred.[/yellow]")
                else:
                     rprint(f"[bold red]Reg Error:[/bold red] {result.stderr}")
                return False
            return True

    def entry_exists(self, name: str) -> bool:
        entries = self.list_entries()
        return any(entry[0] == name for entry in entries)

reg_manager = RegistryManager()

@app.command()
def list():
    """List all current startup entries."""
    entries = reg_manager.list_entries()
    
    if not entries:
        rprint("[yellow]No startup entries found.[/yellow]")
        return

    table = Table(title="Windows Startup Entries (Current User)")
    table.add_column("Name", style="cyan", no_wrap=True)
    table.add_column("Command / Path", style="green")

    for name, cmd in entries:
        table.add_row(name, cmd)

    console.print(table)

@app.command()
def add(name: str, command: str, force: bool = typer.Option(False, "--force", "-f", help="Overwrite if exists")):
    """Add a new startup command."""
    if reg_manager.entry_exists(name) and not force:
        rprint(f"[red]Error:[/red] Entry '{name}' already exists. Use --force to overwrite.")
        raise typer.Exit(code=1)
    
    real_command = resolve_command_path(command)
    if real_command != command:
        rprint(f"[dim]Resolved command:[/dim] {real_command}")

    if reg_manager.add_entry(name, real_command):
        rprint(f"[bold green]Success:[/bold green] Added '{name}' -> '{real_command}'")
    else:
        rprint("[bold red]Failed to add entry.[/bold red]")

@app.command()
def delete(name: str):
    """Delete a startup command."""
    if reg_manager.delete_entry(name):
        rprint(f"[bold green]Success:[/bold green] Deleted '{name}'")
    else:
        rprint(f"[red]Failed to delete '{name}'[/red]")

@app.command()
def update(name: str, new_command: str):
    """Update an existing startup command."""
    if not reg_manager.entry_exists(name):
        rprint(f"[red]Error:[/red] Entry '{name}' does not exist. Use 'add' to create it.")
        raise typer.Exit(code=1)
    
    real_command = resolve_command_path(new_command)
    if real_command != new_command:
        rprint(f"[dim]Resolved command:[/dim] {real_command}")

    if reg_manager.add_entry(name, real_command):
        rprint(f"[bold green]Success:[/bold green] Updated '{name}' -> '{real_command}'")
    else:
        rprint("[bold red]Failed to update entry.[/bold red]")

@app.command()
def help():
    """Show usage examples and help."""
    text = """
[bold cyan]Windows Startup Manager (win-startup-manager)[/bold cyan]

[bold yellow]Usage:[/bold yellow]
  Listing entries:
    [green]win_s_m list[/green]

  Adding a program:
    [green]win_s_m add "MyTask" "python script.py"[/green]
    [dim](Automatically resolves paths for python, etc.)[/dim]

  Deleting a program:
    [green]win_s_m delete "MyTask"[/green]

  Updating a program:
    [green]win_s_m update "MyTask" "python new_script.py"[/green]

[bold yellow]Tips:[/bold yellow]
  - Use [bold]double quotes[/bold] for arguments.
  - Commands are run from [white]System32[/white] by default, so use full paths or let this tool resolve them for you.
    """
    console.print(text)

@app.command()
def help():
    """Show usage examples and help."""
    message = """
[bold cyan]Windows Startup Manager (win-startup-manager)[/bold cyan]

[bold yellow]Usage:[/bold yellow]
  Listing entries:
    [green]win_s_m list[/green]

  Adding a program:
    [green]win_s_m add "MyTask" "python script.py"[/green]
    [dim](Automatically resolves paths for python, etc.)[/dim]

  Deleting a program:
    [green]win_s_m delete "MyTask"[/green]

  Updating a program:
    [green]win_s_m update "MyTask" "python new_script.py"[/green]

[bold yellow]Tips:[/bold yellow]
  - Use [bold]double quotes[/bold] for arguments.
  - Commands are run from [white]System32[/white] by default, so use full paths or let this tool resolve them for you.
    """
    console.print(message)

if __name__ == "__main__":
    app()
