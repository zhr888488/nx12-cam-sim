"""Prevent simultaneous CAM builders in the same interactive Windows session."""
import ctypes
from ctypes import wintypes
from contextlib import contextmanager


@contextmanager
def exclusive_cam():
    # Kernel object lifetime follows the handle; crashes leave no stale lock file.
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    create = kernel.CreateMutexW
    create.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
    create.restype = wintypes.HANDLE
    close = kernel.CloseHandle
    close.argtypes = [wintypes.HANDLE]
    close.restype = wintypes.BOOL
    ctypes.set_last_error(0)
    handle = create(None, False, r'Local\Nx12CamSimJournal')
    error = ctypes.get_last_error()
    if not handle:
        raise ctypes.WinError(error)
    try:
        if error == 183:  # ERROR_ALREADY_EXISTS
            raise RuntimeError('An offline CAM job is already running. Retry when it finishes.')
        yield
    finally:
        close(handle)
