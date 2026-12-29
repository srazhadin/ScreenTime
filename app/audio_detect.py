"""
Windows WASAPI audio peak detector for Smart AFK.
Uses comtypes directly (no pycaw dependency) with thread-local COM initialization
so watching videos or attending voice calls keeps screen time active without mouse/keyboard input.
"""

import ctypes
import threading
from ctypes import POINTER, byref, c_float

_tls = threading.local()
_ole32 = ctypes.windll.ole32

_CLSID_MMDeviceEnumerator = "{BCDE0395-E52F-467C-8E3D-C4579291692E}"


def _build_interfaces():
    import comtypes
    from comtypes import GUID, IUnknown, COMMETHOD, HRESULT
    from ctypes.wintypes import DWORD

    class IAudioMeterInformation(IUnknown):
        _iid_ = GUID("{C02216F6-8C67-4B5B-9D00-D008E73E0064}")
        _methods_ = [
            COMMETHOD([], HRESULT, "GetPeakValue", (["out"], POINTER(c_float), "pfPeak")),
        ]

    class IMMDevice(IUnknown):
        _iid_ = GUID("{D666063F-1587-4E43-81F1-B948E807363F}")
        _methods_ = [
            COMMETHOD(
                [],
                HRESULT,
                "Activate",
                (["in"], POINTER(GUID), "iid"),
                (["in"], DWORD, "dwClsCtx"),
                (["in"], ctypes.c_void_p, "pActivationParams"),
                (["out"], POINTER(POINTER(IUnknown)), "ppInterface"),
            ),
        ]

    class IMMDeviceEnumerator(IUnknown):
        _iid_ = GUID("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
        _methods_ = [
            COMMETHOD([], HRESULT, "EnumAudioEndpoints"),
            COMMETHOD(
                [],
                HRESULT,
                "GetDefaultAudioEndpoint",
                (["in"], ctypes.c_int, "dataFlow"),
                (["in"], ctypes.c_int, "role"),
                (["out"], POINTER(POINTER(IMMDevice)), "ppEndpoint"),
            ),
        ]

    return comtypes, GUID, IAudioMeterInformation, IMMDeviceEnumerator


def _acquire_meter():
    comtypes, GUID, IAudioMeterInformation, IMMDeviceEnumerator = _build_interfaces()
    if not getattr(_tls, "com_inited", False):
        _ole32.CoInitialize(None)
        _tls.com_inited = True

    enumerator = comtypes.CoCreateInstance(
        GUID(_CLSID_MMDeviceEnumerator),
        IMMDeviceEnumerator,
        comtypes.CLSCTX_INPROC_SERVER,
    )
    # eRender=0, eMultimedia=1
    device = enumerator.GetDefaultAudioEndpoint(0, 1)
    unk = device.Activate(byref(IAudioMeterInformation._iid_), comtypes.CLSCTX_ALL, None)
    return unk.QueryInterface(IAudioMeterInformation)


def get_audio_peak() -> float:
    """Return current Windows default playback peak level (0.0..1.0), or 0.0 on error."""
    for attempt in range(2):
        try:
            meter = getattr(_tls, "meter", None)
            if meter is None:
                meter = _acquire_meter()
                _tls.meter = meter
            peak = float(meter.GetPeakValue())
            return max(0.0, min(1.0, peak))
        except Exception:
            _tls.meter = None
            if attempt == 1:
                return 0.0
    return 0.0


def is_audio_playing(threshold: float = 0.002) -> bool:
    """Return True if Windows default audio output currently has active sound above threshold."""
    return get_audio_peak() > threshold
