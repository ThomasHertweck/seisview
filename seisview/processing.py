"""
Display-only processing and amplitude spectra.

Author & Copyright: Dr. Thomas Hertweck, geophysics@email.de

License: GNU General Public License, Version 3
         https://www.gnu.org/licenses/gpl-3.0.html
"""
import numpy as np


def _nfft(n):
    """Next power of two, at least 1024."""
    return max(1024, 1 << int(np.ceil(np.log2(n))))


def bandpass(data, dt, corners):
    """Zero-phase Ormsby-type filter f1-f2-f3-f4 (Hz) with cosine-squared ramps."""
    f1, f2, f3, f4 = corners
    ns = data.shape[1]
    nfft = _nfft(2*ns)                      # padding against wrap-around
    f = np.fft.rfftfreq(nfft, dt)
    h = ((f >= f2) & (f <= f3)).astype(float)
    low = (f > f1) & (f < f2)
    high = (f > f3) & (f < f4)
    h[low] = np.sin(0.5*np.pi*(f[low]-f1)/(f2-f1))**2 if f2 > f1 else 0
    h[high] = np.cos(0.5*np.pi*(f[high]-f3)/(f4-f3))**2 if f4 > f3 else 0
    return np.fft.irfft(np.fft.rfft(data, nfft, axis=1)*h, nfft, axis=1)[:, :ns]


def tpower(data, t, power):
    """Multiply by t**power; samples at t <= 0 are set to zero."""
    if power == 0:
        return data
    gain = np.zeros(len(t))
    positive = t > 0
    gain[positive] = t[positive]**power
    return data*gain


def agc(data, dt, window):
    """RMS automatic gain control; zero samples (mutes, gaps) are not counted."""
    ns = data.shape[1]
    half = max(1, int(round(0.5*window/dt)))
    i0 = np.clip(np.arange(ns)-half, 0, ns)
    i1 = np.clip(np.arange(ns)+half+1, 0, ns)

    def moving_sum(a):
        c = np.concatenate((np.zeros((a.shape[0], 1)), np.cumsum(a, axis=1)), axis=1)
        return c[:, i1] - c[:, i0]

    energy = np.maximum(moving_sum(data**2), 0)
    count = moving_sum((data != 0).astype(float))
    rms = np.sqrt(energy/np.maximum(count, 1))
    return np.divide(data, rms, out=np.zeros_like(data), where=(rms > 0) & (data != 0))


def process(data, t, dt, settings):
    """Apply filter and then gain. Returns the input itself if nothing is set."""
    gain, band = settings.get("gain"), settings.get("bandpass")
    if not gain and not band:
        return data
    out = np.asarray(data, dtype=np.float64)
    if band:
        out = bandpass(out, dt, band)
    if gain == "tpow":
        out = tpower(out, np.asarray(t, dtype=np.float64), settings["power"])
    elif gain == "agc":
        out = agc(out, dt, settings["window"])
    return out.astype(np.float32)


def describe(settings):
    """Short text naming the active processing."""
    parts = []
    if settings.get("bandpass"):
        parts.append("BP " + "-".join(f"{f:g}" for f in settings["bandpass"]) + " Hz")
    if settings.get("gain") == "tpow":
        parts.append(f"gain t^{settings['power']:g}")
    elif settings.get("gain") == "agc":
        parts.append(f"AGC {settings['window']:g} s")
    return ", ".join(parts)


def amplitude_spectrum(data, dt):
    """Mean amplitude spectrum of all traces, with 5% cosine tapers at both ends."""
    data = np.asarray(data, dtype=np.float64)
    ns = data.shape[1]
    ntap = max(1, ns//20)
    taper = np.ones(ns)
    ramp = np.sin(0.5*np.pi*(np.arange(ntap)+0.5)/ntap)**2
    taper[:ntap] = ramp
    taper[-ntap:] = ramp[::-1]
    nfft = _nfft(ns)
    amp = np.abs(np.fft.rfft(data*taper, nfft, axis=1)).mean(axis=0)
    return np.fft.rfftfreq(nfft, dt), amp
