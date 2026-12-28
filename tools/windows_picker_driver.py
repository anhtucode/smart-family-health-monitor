"""Drive only the native file dialogs of a project QA process on its own desktop."""
from contextlib import contextmanager
import ctypes as ct
from ctypes import wintypes as w
import os
from pathlib import Path
import time
import uuid

from windows_picker_build import build
import windows_release as win


class Startup(ct.Structure):
    _fields_ = [
        ("cb", w.DWORD), ("reserved", w.LPWSTR), ("desktop", w.LPWSTR), ("title", w.LPWSTR),
        *[(name, w.DWORD) for name in ("x", "y", "width", "height", "cols", "rows", "fill", "flags")],
        ("show", w.WORD), ("reserved_size", w.WORD), ("reserved_ptr", ct.c_void_p),
        ("stdin", w.HANDLE), ("stdout", w.HANDLE), ("stderr", w.HANDLE),
    ]


class Child(ct.Structure):
    _fields_ = [("process", w.HANDLE), ("thread", w.HANDLE), ("pid", w.DWORD), ("tid", w.DWORD)]


def signature(function, result, *args):
    function.restype = result
    function.argtypes = list(args)
    return function


ui = ct.WinDLL("user32", use_last_error=True)
kernel = ct.WinDLL("kernel32", use_last_error=True)
ptr = ct.c_void_p
callback = ct.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
create_desktop = signature(ui.CreateDesktopW, w.HANDLE, w.LPCWSTR, ptr, ptr, w.DWORD, w.DWORD, ptr)
close_desktop = signature(ui.CloseDesktop, w.BOOL, w.HANDLE)
enum_desktop = signature(ui.EnumDesktopWindows, w.BOOL, w.HANDLE, callback, w.LPARAM)
enum_child = signature(ui.EnumChildWindows, w.BOOL, w.HWND, callback, w.LPARAM)
get_pid = signature(ui.GetWindowThreadProcessId, w.DWORD, w.HWND, ct.POINTER(w.DWORD))
get_parent = signature(ui.GetParent, w.HWND, w.HWND)
get_class = signature(ui.GetClassNameW, ct.c_int, w.HWND, w.LPWSTR, ct.c_int)
get_id = signature(ui.GetDlgCtrlID, ct.c_int, w.HWND)
visible = signature(ui.IsWindowVisible, w.BOOL, w.HWND)
enabled = signature(ui.IsWindowEnabled, w.BOOL, w.HWND)
send = signature(ui.SendMessageTimeoutW, w.LPARAM, w.HWND, w.UINT, w.WPARAM, w.LPARAM, w.UINT,
                 w.UINT, ct.POINTER(ct.c_size_t))
post = signature(ui.PostMessageW, w.BOOL, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
launch = signature(kernel.CreateProcessW, w.BOOL, w.LPCWSTR, w.LPWSTR, ptr, ptr, w.BOOL,
                   w.DWORD, ptr, w.LPCWSTR, ct.POINTER(Startup), ct.POINTER(Child))
wait = signature(kernel.WaitForSingleObject, w.DWORD, w.HANDLE, w.DWORD)
exit_code = signature(kernel.GetExitCodeProcess, w.BOOL, w.HANDLE, ct.POINTER(w.DWORD))
stop = signature(kernel.TerminateProcess, w.BOOL, w.HANDLE, w.UINT)
close = signature(kernel.CloseHandle, w.BOOL, w.HANDLE)

DIALOG_STEPS = {
    "cancel-image": None,
    "cancel-document": None,
    "select-text": "Tín hiệu thử.txt",
    "select-qr": "Nhận thiết bị.png",
    "select-pdf": "Tài liệu thử.pdf",
}
TEXT = "Kiểm thử chọn tệp UTF-8 trên Windows."


def pid_of(hwnd):
    pid = w.DWORD()
    get_pid(hwnd, ct.byref(pid))
    return pid.value


def name_of(hwnd):
    value = ct.create_unicode_buffer(128)
    get_class(hwnd, value, len(value))
    return value.value


@contextmanager
def isolated_child(app, options):
    # No SwitchDesktop, clipboard, simulated input, or handles to other processes.
    desktop_name = "FH-Picker-" + uuid.uuid4().hex
    desk = create_desktop(desktop_name, None, None, 0, 0x0001 | 0x0002 | 0x0040 | 0x0080, None)
    if not desk:
        raise ct.WinError(ct.get_last_error())
    child = Child()
    try:
        startup = Startup()
        startup.cb = ct.sizeof(startup)
        startup.desktop = desktop_name
        startup.flags = 1
        startup.show = 0
        executable = app / win.EXE
        env = dict(os.environ, **options)
        env_block = ct.create_unicode_buffer("\0".join(k + "=" + env[k] for k in sorted(env, key=str.upper)) + "\0")
        cmd = ct.create_unicode_buffer('"' + str(executable) + '"')
        if not launch(str(executable), cmd, None, None, False, 0x08000400, env_block, str(app),
                      ct.byref(startup), ct.byref(child)):
            raise ct.WinError(ct.get_last_error())
        close(child.thread)
        yield desk, child
    finally:
        if child.process:
            if wait(child.process, 0) == 258:
                stop(child.process, 3)
                wait(child.process, 5000)
            close(child.process)
        close_desktop(desk)


def windows(parent, pid, desktop=False):
    found = []

    @callback
    def visit(hwnd, unused):
        if pid_of(hwnd) == pid and visible(hwnd):
            found.append(hwnd)
        return True

    (enum_desktop if desktop else enum_child)(parent, visit, 0)
    return found


def controls(dialog, pid):
    handles = windows(dialog, pid)
    buttons = {get_id(h): h for h in handles if name_of(h) == "Button" and get_id(h) in (1, 2)}
    edits = []
    for h in handles:
        if name_of(h) != "Edit" or not enabled(h):
            continue
        ancestor = get_parent(h)
        if get_id(h) == 1152 or name_of(ancestor) in ("ComboBox", "ComboBoxEx32"):
            edits.append(h)
    return buttons, edits


def operate(dialog, pid, path):
    buttons, edits = controls(dialog, pid)
    if len(buttons) != 2 or len(edits) != 1:
        return False
    target = buttons[1 if path else 2]
    if not enabled(target) or not all(pid_of(h) == pid for h in (dialog, target, edits[0])):
        return False
    if path:
        value = ct.create_unicode_buffer(str(path))
        answer = ct.c_size_t()
        # WM_SETTEXT goes only to the filename edit belonging to this exact dialog.
        if not send(edits[0], 0x000C, 0, ct.addressof(value), 2, 3000, ct.byref(answer)) or not answer.value:
            raise RuntimeError("File name control rejected the synthetic path")
        time.sleep(.25)
    if pid_of(target) != pid or not post(target, 0x00F5, 0, 0):  # BM_CLICK
        raise RuntimeError("Unable to activate the test dialog button")
    return True


def drive(app, options):
    trace = app / "progress.txt"
    actions = []
    expected = list(DIALOG_STEPS)[:3 if options["FH_PICKER_RUN"] == "probe" else 5]
    start = time.monotonic()
    last = start
    progress = []
    top = []
    with isolated_child(app, options) as (desk, child):
        while wait(child.process, 120) == 258:
            if trace.exists():
                lines = trace.read_text(encoding="utf-8").splitlines()
                if progress != lines:
                    progress = lines
                    last = time.monotonic()
                    print("QA", progress[-1] if progress else "starting", flush=True)
            phase = progress[-1] if progress else ""
            top = windows(desk, child.pid, desktop=True)
            dialogs = [h for h in top if name_of(h) == "#32770"]
            if time.monotonic() - last > 45 or time.monotonic() - start > 210:
                # Do not record text, input values, titles, account or health data.
                kinds = [(name_of(h), get_id(h), name_of(get_parent(h)))
                         for dialog in dialogs for h in windows(dialog, child.pid)
                         if name_of(h) in ("Button", "Edit", "ComboBox", "ComboBoxEx32")]
                raise RuntimeError(f"Dialog deadline, step {phase}, actions {actions}, controls {kinds}")
            if len(actions) >= len(expected) or phase != expected[len(actions)] or len(dialogs) != 1:
                continue
            file = DIALOG_STEPS[phase]
            path = app / file if file else None
            if path and (not path.is_file() or path.is_symlink() or path.resolve().parent != app.resolve()):
                raise RuntimeError("Missing test fixture")
            if operate(dialogs[0], child.pid, path):
                actions.append(phase)
        code = w.DWORD()
        if not exit_code(child.process, ct.byref(code)):
            raise ct.WinError(ct.get_last_error())
        progress = trace.read_text(encoding="utf-8").splitlines() if trace.exists() else []
        if code.value or actions != expected:
            raise RuntimeError(f"Test exited with {code.value}, steps={progress}, actions={actions}")
    return progress, actions


def prepare():
    import shutil
    import tempfile
    root, release, snapshot = build()
    folder = Path(tempfile.mkdtemp(prefix="run-", dir=root))
    app = folder / "app"
    shutil.copytree(release, app)
    shutil.copy2(snapshot, app / "data/app.so")
    (app / DIALOG_STEPS["select-text"]).write_text(TEXT, encoding="utf-8")
    return app


if __name__ == "__main__":
    app = prepare()
    print(drive(app, {"FH_PICKER_RUN": "probe"}))
