## Background behavior and logs

- Only one copy runs per user. Additional launches exit without changing the
  running copy. The operating system releases the lock when the process exits.
- Both activity detection and scripting library discovery check for an exact
  process name (`Resolve.exe` on Windows, `Resolve` elsewhere), ignoring case.
  When the executable path is available, its filename must also match.
- DavinciRP refreshes unchanged activity on the first poll after 60 seconds.
  If Discord restarted and the update fails, DavinciRP reconnects on the next
  poll and keeps the original Resolve session timer.
- On Windows, open `%LOCALAPPDATA%\DavinciRP\DavinciRP.log` for startup and
  connection diagnostics. Other platforms use `$XDG_STATE_HOME/DavinciRP`
  or `~/.local/state/DavinciRP`. The log rotates at 1 MiB and keeps up to
  three backups.
