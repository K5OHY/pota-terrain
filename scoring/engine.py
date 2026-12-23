"""Call the OpenHFTA core (https://github.com/RioDXGroup/openhfta, 0BSD) for one terrain profile."""
import ctypes, os
import numpy as np

ANGLES = np.arange(0.25, 35.25, 0.25)
LIB = os.environ.get("OPENHFTA_LIB", os.path.join(os.path.dirname(os.path.abspath(__file__)), "openhfta", "libopenytwcore.so"))
_f = None


def _core():
    global _f
    if _f is None:
        r, i = ctypes.POINTER(ctypes.c_float), ctypes.POINTER(ctypes.c_int16)
        _f = ctypes.CDLL(LIB).ytwcore1_
        _f.argtypes = [r, r, r, r, r, r, i, i, i, r, r, i]
        _f.restype = None
    return _f


def dipole(dist_ft, height_ft, ant_ft, mhz, epsr=13.0, sigma=0.005):
    """Gain (dB) of a horizontal dipole at 140 elevation angles over this profile. Not thread-safe: use processes."""
    n = len(dist_ft)
    if n > 148:
        raise ValueError("the core takes at most 148 profile points")
    d, h = np.zeros(151, np.float32), np.zeros(151, np.float32)
    d[1:n + 1], h[1:n + 1] = dist_ft, height_ft
    ant, phase, out = np.zeros(4, np.float32), np.ones(4, np.int16), np.zeros(140, np.float32)
    ant[0] = ant_ft
    fp = lambda a: a.ctypes.data_as(ctypes.POINTER(ctypes.c_float))
    f, s = (lambda v: ctypes.byref(ctypes.c_float(v))), (lambda v: ctypes.byref(ctypes.c_int16(v)))
    _core()(fp(d), fp(h), fp(ant), f(mhz), f(epsr), f(sigma), s(1), s(0), s(0), f(0.0), fp(out),
            phase.ctypes.data_as(ctypes.POINTER(ctypes.c_int16)))
    g = out.astype(float)
    bad = ~np.isfinite(g)            # the core can return NaN at an angle that lines up exactly with an edge
    if bad.all():
        raise RuntimeError("no usable angle in the engine's answer")
    if bad.any():
        g[bad] = np.interp(ANGLES[bad], ANGLES[~bad], g[~bad])
    return g
