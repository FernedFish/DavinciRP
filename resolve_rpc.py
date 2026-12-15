import errno
import importlib
import logging
import os
import sys
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path

import psutil
from pypresence import Presence


DEFAULT_CLIENT_ID = "1565356399775580230"
DEFAULT_UPDATE_INTERVAL_SECONDS = 15
DEFAULT_SCRIPT_RETRY_SECONDS = 30
PRESENCE_REFRESH_SECONDS = 60
DISCORD_TEXT_LIMIT = 128

LOG_FORMAT = "%(asctime)s [%(levelname)s] %(message)s"
logger = logging.getLogger(__name__)


def state_directory():
    """Keep logs and the instance lock outside the installation directory."""
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local"
    else:
        base = os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state"
    return Path(base) / "DavinciRP"


def acquire_instance_lock(directory):
    """Return an open, locked file or None if another copy holds the lock."""
    directory.mkdir(parents=True, exist_ok=True)
    lock = (directory / "instance.lock").open("a+b")
    try:
        if os.name == "nt":
            import msvcrt

            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as error:
        lock.close()
        if error.errno in (errno.EACCES, errno.EAGAIN):
            return None
        raise
    return lock


def configure_logging(directory):
    logger.setLevel(logging.INFO)
    formatter = logging.Formatter(LOG_FORMAT)
    if sys.stderr is not None:
        console = logging.StreamHandler()
        console.setFormatter(formatter)
        logger.addHandler(console)
    try:
        log = RotatingFileHandler(
            directory / "DavinciRP.log", maxBytes=1024 * 1024, backupCount=3,
            encoding="utf-8",
        )
    except OSError as error:
        logger.warning("Could not open the log file: %s", error)
    else:
        log.setFormatter(formatter)
        logger.addHandler(log)


def hide_project_name():
    value = os.environ.get("DAVINCI_RPC_HIDE_PROJECT_NAME", "0").strip().lower()
    if value in ("0", "false", "no", "off"):
        return False
    if value not in ("1", "true", "yes", "on"):
        logger.warning("Unrecognized DAVINCI_RPC_HIDE_PROJECT_NAME. Hiding project names.")
    return True


def discord_text(value, fallback="Unknown"):
    """Normalize a value for safe use in a Discord Rich Presence field."""
    text = str(value).strip() if value is not None else ""
    text = "".join(
        character
        for character in text
        if character.isprintable() or character.isspace()
    )
    text = " ".join(text.split())
    if not text:
        text = fallback

    if len(text) <= DISCORD_TEXT_LIMIT:
        return text
    return text[: DISCORD_TEXT_LIMIT - 3].rstrip() + "..."


def get_positive_int_setting(name, default):
    """Return a positive integer environment setting or its default value."""
    raw_value = os.environ.get(name)
    if raw_value is None:
        return default

    try:
        value = int(raw_value)
        if value > 0:
            return value
    except ValueError:
        pass

    logger.warning(
        "Ignoring invalid %s=%r; using default value %s.",
        name,
        raw_value,
        default,
    )
    return default


def get_client_id():
    client_id = os.environ.get("DAVINCI_RPC_CLIENT_ID", DEFAULT_CLIENT_ID).strip()
    if not client_id:
        logger.warning("DAVINCI_RPC_CLIENT_ID is empty. Using the default client ID.")
        return DEFAULT_CLIENT_ID
    return client_id


def first_existing_file(candidates):
    """Return the first existing file from an ordered list of paths."""
    for candidate in candidates:
        if candidate:
            path = Path(candidate).expanduser()
            if path.is_file():
                return path.resolve()
    return None


def resolve_processes():
    """Yield matching Resolve processes, even if their path is inaccessible."""
    expected = "resolve.exe" if sys.platform.startswith("win") else "resolve"
    try:
        for proc in psutil.process_iter(["exe", "name"]):
            try:
                name = (proc.info.get("name") or "").lower()
                executable = proc.info.get("exe")
                if name == expected and (
                    not executable or Path(executable).name.lower() == expected
                ):
                    yield proc
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                continue
    except psutil.Error as error:
        logger.debug("Unable to inspect process list: %s", error)


def running_resolve_executables():
    return [Path(proc.info["exe"]) for proc in resolve_processes() if proc.info.get("exe")]


def discover_resolve_paths():
    """Discover the Resolve library and Python scripting modules paths."""
    running_executables = running_resolve_executables()
    candidates = []

    if sys.platform.startswith("win"):
        library_name = "fusionscript.dll"
        for executable in running_executables:
            candidates.append(executable.parent / library_name)
        candidates.extend([
            Path(os.environ["PROGRAMFILES"]) / "Blackmagic Design" / "DaVinci Resolve" / library_name
            if os.environ.get("PROGRAMFILES") else None,
            Path(os.environ["PROGRAMFILES(X86)"]) / "Blackmagic Design" / "DaVinci Resolve" / library_name
            if os.environ.get("PROGRAMFILES(X86)") else None,
        ])
        try:
            for base in (
                Path(os.environ["PROGRAMFILES"]) / "Blackmagic Design"
                if os.environ.get("PROGRAMFILES") else None,
                Path("C:/Program Files/Blackmagic Design"),
            ):
                if base and base.is_dir():
                    candidates.extend(base.glob("DaVinci Resolve*/" + library_name))
        except (OSError, KeyError):
            pass

        module_candidates = [
            Path(os.environ["PROGRAMDATA"]) / "Blackmagic Design" / "DaVinci Resolve"
            / "Support" / "Developer" / "Scripting" / "Modules"
            if os.environ.get("PROGRAMDATA") else None,
            Path("C:/ProgramData/Blackmagic Design/DaVinci Resolve/Support/Developer/Scripting/Modules"),
        ]
        for executable in running_executables:
            module_candidates.append(
                executable.parent.parent / "Support" / "Developer" / "Scripting" / "Modules"
            )
    else:
        library_name = "fusionscript.so"
        candidates.extend([
            Path("/opt/resolve/libs/Fusion") / library_name,
            Path("/opt/resolve/Developer/Shared/Libraries/fusionscript.so"),
        ])
        module_candidates = [
            Path("/opt/resolve/Developer/Scripting/Modules"),
        ]

    environment_library = os.environ.get("RESOLVE_SCRIPT_LIB")
    environment_modules = os.environ.get("RESOLVE_SCRIPT_MODULES")
    if environment_library:
        candidates.insert(0, Path(environment_library).expanduser())
    if environment_modules:
        module_candidates.insert(0, Path(environment_modules).expanduser())

    library = first_existing_file(candidates)
    modules = first_existing_file([
        candidate / "DaVinciResolveScript.py"
        if candidate else None
        for candidate in module_candidates
    ])

    if modules:
        modules = modules.parent

    return library, modules


dvr_script = None
dvr_script_error = None
dvr_script_retry_at = 0


def load_resolve_script(force=False):
    """Load or retry DaVinciResolveScript with discovered and overridden paths."""
    global dvr_script, dvr_script_error, dvr_script_retry_at

    now = time.monotonic()
    if dvr_script is not None:
        return dvr_script, None
    if not force and now < dvr_script_retry_at:
        return None, dvr_script_error
    dvr_script_retry_at = now + get_positive_int_setting(
        "DAVINCI_RPC_SCRIPT_RETRY_SECONDS", DEFAULT_SCRIPT_RETRY_SECONDS
    )

    library, modules = discover_resolve_paths()

    if modules is None:
        dvr_script_error = (
            "DaVinci Resolve scripting modules were not found. "
            "Install or repair the Resolve scripting support files."
        )
        return None, dvr_script_error

    if library is None:
        dvr_script_error = (
            "The Resolve fusionscript library was not found. "
            "Set RESOLVE_SCRIPT_LIB to its full DLL/SO path."
        )
        return None, dvr_script_error

    os.environ["RESOLVE_SCRIPT_LIB"] = str(library)
    module_dir = str(modules)
    if module_dir not in sys.path:
        sys.path.insert(0, module_dir)

    try:
        importlib.invalidate_caches()
        if "DaVinciResolveScript" in sys.modules:
            del sys.modules["DaVinciResolveScript"]
        loaded_module = importlib.import_module("DaVinciResolveScript")
        scriptapp = getattr(loaded_module, "scriptapp", None)
        if not callable(scriptapp):
            raise AttributeError("The scripting module has no scriptapp() function")
        dvr_script = loaded_module
        dvr_script_error = None
        logger.info("Loaded Resolve scripting from %s", modules)
        return dvr_script, None
    except Exception as error:
        dvr_script_error = (
            f"Could not load DaVinciResolveScript from {modules}: "
            f"{type(error).__name__}: {error}"
        )
        return None, dvr_script_error


def get_resolve_activity(hide_name=False):
    """Return the current project name and Resolve page, if available."""
    script_module, module_error = load_resolve_script()
    if script_module is None:
        return (
            "No Project Open",
            "Editing",
            module_error or "Resolve scripting module unavailable",
        )

    try:
        resolve = script_module.scriptapp("Resolve")
        if not resolve:
            return "No Project Open", "Editing", (
                "Resolve scripting is not accessible. Enable External scripting in "
                "Preferences > System > General."
            )

        project_name = "No Project Open"
        project_manager = None if hide_name else resolve.GetProjectManager()
        if project_manager:
            current_project = project_manager.GetCurrentProject()
            if current_project:
                project_name = current_project.GetName() or "No Project Open"

        page = resolve.GetCurrentPage()
        if not isinstance(page, str) or not page:
            page = "Editing"

        return project_name, page, None
    except Exception as error:
        return "No Project Open", "Editing", (
            f"Unable to retrieve DaVinci Resolve state: {error}"
        )


def is_resolve_running():
    """Return whether a DaVinci Resolve process is active."""
    return next(resolve_processes(), None) is not None


class DaVinciPresence:
    def __init__(self):
        self.rpc = None
        self.client_id = get_client_id()
        self.hide_name = hide_project_name()
        self.resolve_was_running = False
        self.session_start = None
        self.last_payload = None
        self.last_sent_at = 0.0
        self.last_activity_error = None

    def connect(self):
        if self.rpc is not None:
            return True

        try:
            rpc = Presence(self.client_id)
            rpc.connect()
            self.rpc = rpc
            logger.info("Connected to Discord.")
            return True
        except Exception as error:
            logger.warning("Discord is unavailable; will retry: %s", error)
            return False

    def disconnect(self, reason=""):
        if self.rpc is None:
            return

        try:
            self.rpc.close()
        except Exception as error:
            logger.debug("Error while closing Discord RPC: %s", error)
        finally:
            self.rpc = None
            self.last_payload = None
            logger.info("Disconnected from Discord.%s", f" {reason}" if reason else "")

    def update(self):
        """Publish changes and periodically refresh the Discord connection."""
        resolve_running = is_resolve_running()

        if not resolve_running:
            if self.resolve_was_running:
                self.disconnect("DaVinci Resolve closed.")
            self.resolve_was_running = False
            self.session_start = None
            self.last_payload = None
            self.last_activity_error = None
            return

        if not self.resolve_was_running:
            self.session_start = int(time.time())
            self.last_payload = None

        self.resolve_was_running = True

        if not self.connect():
            return

        project_name, page, activity_error = get_resolve_activity(self.hide_name)
        if activity_error and activity_error != self.last_activity_error:
            logger.warning(activity_error)
        elif not activity_error:
            if self.last_activity_error:
                logger.info("DaVinci Resolve scripting is accessible again.")
        self.last_activity_error = activity_error
        details = "Using DaVinci Resolve"
        if not self.hide_name:
            project_text = discord_text(project_name, "No Project Open")
            details = discord_text(f"Project: {project_text}")
        page_text = discord_text(page, "Editing")
        payload = {
            "details": details,
            "state": discord_text(f"{page_text} workspace", "Editing workspace"),
            "large_image": "resolve_logo",
            "large_text": discord_text("DaVinci Resolve Studio"),
            "start": self.session_start,
        }

        # A restarted Discord client can drop the connection without notifying us.
        if (
            payload == self.last_payload
            and time.monotonic() - self.last_sent_at < PRESENCE_REFRESH_SECONDS
        ):
            return

        try:
            self.rpc.update(**payload)
            self.last_payload = payload
            self.last_sent_at = time.monotonic()
        except Exception as error:
            logger.error("Discord presence update failed: %s", error)
            self.disconnect("Presence connection reset.")

    def close(self):
        self.disconnect("Application stopped.")


def run():
    logger.info("Starting DaVinci Resolve Discord Rich Presence.")
    interval = get_positive_int_setting(
        "DAVINCI_RPC_UPDATE_INTERVAL_SECONDS", DEFAULT_UPDATE_INTERVAL_SECONDS
    )
    _, script_error = load_resolve_script(force=True)
    if script_error:
        logger.warning(script_error)
    presence = DaVinciPresence()

    try:
        while True:
            presence.update()
            time.sleep(interval)
    except KeyboardInterrupt:
        logger.info("Stopping Rich Presence.")
    finally:
        presence.close()


def main():
    directory = state_directory()
    lock = acquire_instance_lock(directory)
    if lock is None:
        return
    # The OS releases the lock on close, including after an unexpected exit.
    with lock:
        configure_logging(directory)
        try:
            run()
        except Exception:
            logger.exception("DavinciRP stopped unexpectedly.")
            raise


if __name__ == "__main__":
    main()
