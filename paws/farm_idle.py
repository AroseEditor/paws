"""idle one game for a while: the process steam counts as "playing".

card drops come while a game runs. this helper loads steam's own libsteam_api with
SteamAppId=<appid> and stays alive - the same thing the ticket grabber does, kept open instead
of asking for a ticket. no game files, no window, nothing written.

run as `python -m paws.farm_idle <appid> <minutes>` by farm.idle(); never imported into the
long-lived app (SteamAPI_Init ties the process to that one appid).
"""

from __future__ import annotations

import ctypes
import sys
import time


def _main(appid: str, minutes: float) -> int:
    from .sls.grabber import api_lib

    lib_path = api_lib(appid)
    if lib_path is None:
        print("couldn't find libsteam_api.so (steam has none here). put one at ~/.config/paws/libsteam_api.so")
        return 2
    lib = ctypes.CDLL(str(lib_path))
    lib.SteamAPI_InitFlat.argtypes = [ctypes.c_char_p]
    lib.SteamAPI_InitFlat.restype = ctypes.c_int
    error = ctypes.create_string_buffer(1024)
    if lib.SteamAPI_InitFlat(error) != 0:
        why = error.value.decode(errors="replace") or "is steam running and logged in?"
        print(f"steam wouldn't let {appid} connect: {why}")
        return 3
    try:
        print(f"idling {appid}", flush=True)
        end = time.time() + max(0.0, minutes) * 60
        while time.time() < end:
            lib.SteamAPI_RunCallbacks()
            time.sleep(15)
    except KeyboardInterrupt:
        pass
    finally:
        lib.SteamAPI_Shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(_main(sys.argv[1], float(sys.argv[2])))
