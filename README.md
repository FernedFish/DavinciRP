<div align = "center">

# DavinciRP

A custom Discord Rich Presence plugin using **python**

</div>

# Initial steps

1. Create a Discord application from the [Discord Developer Portal](https://discord.com/developers/applications)

    - Adjust to your liking how it's displayed on Discord

2. Set up your development enviroment

    ```
    python -m pip install .
    ```

    This installs the pinned dependency ranges for `pypresence` and `psutil`.
    `pypresence` is an independent lightweight library that communicates with the
    local Discord client.

    Start the program with either:

    ```
    davinci-rp
    ```

    or:

    ```
    python resolve_rpc.py
    ```

3. Configure Davinci Resolve Scripting Environment

    a. Open DaVinci Resolve.

    b. Go to Preferences > General > External scripting using.

    c. Set it to Local (or Local Network if running scripts remotely).

    d. Ensure your system environment variables point correctly to the Resolve scripting libraries so Python can import DaVinciResolveScript


4. Enjoy your Davinci Resolve Rich Presence!

## Configuration

You can override the built-in settings with environment variables. This lets you
use your own Discord application without editing `resolve_rpc.py`.

PowerShell example:

```powershell
$env:DAVINCI_RPC_CLIENT_ID = "your Discord application ID"
$env:DAVINCI_RPC_UPDATE_INTERVAL_SECONDS = "15"
$env:DAVINCI_RPC_SCRIPT_RETRY_SECONDS = "30"
python resolve_rpc.py
```
Default ID: `1565356399775580230`

`DAVINCI_RPC_CLIENT_ID` selects the Discord application. The two interval values
must be positive integers and default to 15 and 30 seconds respectively when
they are not set or are invalid.

### Hide project names

By default, Discord shows the current project name. To keep it private, close
any running copy of DavinciRP and start it from PowerShell with the following
setting enabled.

```powershell
$env:DAVINCI_RPC_HIDE_PROJECT_NAME = "1"
.\dist\DavinciRP.exe
```

For the Python version, use `python resolve_rpc.py` in the same PowerShell
session. To enable privacy for double-click launches, add
`DAVINCI_RPC_HIDE_PROJECT_NAME` with value `1` to your Windows user environment
variables and restart DavinciRP from a session that has the new setting.

Private mode skips the project lookup. Discord shows **Using DaVinci Resolve**
along with the workspace and elapsed time. Set the variable to `0` or remove it
and restart to show names again. Unrecognized values keep names hidden.


## How heavy is it?

15 - 45 MB of RAM Usage

---

Note: if you want the script to be standalone without needing to keep a CMD or Terminal open, bundle it into an exe with PyInstaller

```
pip install -e ".[build]"
```

then 

```
pyinstaller davinci-rp.spec
```

---

The Windows executable is created in `dist\DavinciRP.exe`. The build is
configured for a single windowless executable and includes Windows file/version
metadata.

## Author

Rafael Victoriano
