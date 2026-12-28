"""Password authentication through libpam (no python-pam dependency).

The lock screen asks PAM with the ``login`` service, the same stack ``login``
and ``su`` use, so the user's account password and account policies apply.
libpam is loaded lazily with ctypes; when it is missing the lock screen still
works but refuses to unlock instead of failing to start.
"""

from __future__ import annotations

import ctypes
import ctypes.util
import logging

log = logging.getLogger(__name__)

PAM_SUCCESS = 0
PAM_PROMPT_ECHO_OFF = 1
PAM_PROMPT_ECHO_ON = 2
PAM_ERROR_MSG = 3
PAM_TEXT_INFO = 4
PAM_CONV_ERR = 19

DEFAULT_SERVICE = "login"


class _PamMessage(ctypes.Structure):
    _fields_ = [
        ("msg_style", ctypes.c_int),
        ("msg", ctypes.c_char_p),
    ]


class _PamResponse(ctypes.Structure):
    _fields_ = [
        ("resp", ctypes.c_void_p),
        ("resp_retcode", ctypes.c_int),
    ]


_PAM_CONV_FUNC = ctypes.CFUNCTYPE(
    ctypes.c_int,
    ctypes.c_int,
    ctypes.POINTER(ctypes.POINTER(_PamMessage)),
    ctypes.POINTER(ctypes.POINTER(_PamResponse)),
    ctypes.c_void_p,
)


class _PamConv(ctypes.Structure):
    _fields_ = [
        ("conv", _PAM_CONV_FUNC),
        ("appdata_ptr", ctypes.c_void_p),
    ]


def _load_pam():
    name = ctypes.util.find_library("pam") or "libpam.so.0"
    try:
        lib = ctypes.CDLL(name)
    except OSError:
        log.debug("libpam not found (%s)", name)
        return None
    lib.pam_start.argtypes = [
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.POINTER(_PamConv),
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.pam_start.restype = ctypes.c_int
    lib.pam_authenticate.argtypes = [ctypes.c_void_p, ctypes.c_int]
    lib.pam_authenticate.restype = ctypes.c_int
    lib.pam_acct_mgmt.argtypes = [ctypes.c_void_p, ctypes.c_int]
    lib.pam_acct_mgmt.restype = ctypes.c_int
    lib.pam_end.argtypes = [ctypes.c_void_p, ctypes.c_int]
    lib.pam_end.restype = ctypes.c_int
    lib.pam_strerror.argtypes = [ctypes.c_void_p, ctypes.c_int]
    lib.pam_strerror.restype = ctypes.c_char_p
    return lib


def available() -> bool:
    return _load_pam() is not None


def _strerror(lib, handle, code: int) -> str:
    try:
        text = lib.pam_strerror(handle, code)
        return text.decode("utf-8", "replace") if text else f"error {code}"
    except Exception:
        return f"error {code}"


def authenticate(
    username: str, password: str, service: str = DEFAULT_SERVICE
) -> bool:
    """Return True when PAM accepts ``password`` for ``username``."""
    lib = _load_pam()
    if lib is None:
        log.error("libpam is not available; cannot verify the password")
        return False
    try:
        libc = ctypes.CDLL(ctypes.util.find_library("c") or "libc.so.6")
    except OSError:
        log.error("libc not found; cannot verify the password")
        return False
    libc.strdup.argtypes = [ctypes.c_char_p]
    libc.strdup.restype = ctypes.c_void_p
    libc.calloc.argtypes = [ctypes.c_size_t, ctypes.c_size_t]
    libc.calloc.restype = ctypes.c_void_p

    secret = password.encode("utf-8", "replace")

    def converse(num_msg, msg, resp, _appdata):
        try:
            if num_msg <= 0 or not msg or not resp:
                return PAM_CONV_ERR
            raw = libc.calloc(int(num_msg), ctypes.sizeof(_PamResponse))
            if not raw:
                return PAM_CONV_ERR
            responses = ctypes.cast(raw, ctypes.POINTER(_PamResponse))
            for index in range(int(num_msg)):
                message = msg[index]
                style = message.contents.msg_style if message else PAM_ERROR_MSG
                if style in (PAM_PROMPT_ECHO_OFF, PAM_PROMPT_ECHO_ON):
                    responses[index].resp = libc.strdup(secret)
                else:
                    responses[index].resp = None
                responses[index].resp_retcode = 0
            resp[0] = responses
            return PAM_SUCCESS
        except Exception:
            log.exception("PAM conversation failed")
            return PAM_CONV_ERR

    callback = _PAM_CONV_FUNC(converse)
    conv = _PamConv(callback, None)
    handle = ctypes.c_void_p()
    status = lib.pam_start(
        service.encode("utf-8"),
        username.encode("utf-8"),
        ctypes.byref(conv),
        ctypes.byref(handle),
    )
    if status != PAM_SUCCESS:
        log.warning("pam_start failed: %s", _strerror(lib, handle, status))
        return False

    ok = False
    try:
        status = lib.pam_authenticate(handle, 0)
        if status != PAM_SUCCESS:
            log.info(
                "authentication failed for %s: %s",
                username,
                _strerror(lib, handle, status),
            )
            return False
        status = lib.pam_acct_mgmt(handle, 0)
        if status != PAM_SUCCESS:
            log.info(
                "account check failed for %s: %s",
                username,
                _strerror(lib, handle, status),
            )
            return False
        ok = True
        return True
    finally:
        try:
            lib.pam_end(handle, PAM_SUCCESS if ok else status)
        except Exception:
            log.debug("pam_end failed", exc_info=True)
