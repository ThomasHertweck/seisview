"""
Mouse selection of traces/windows and the amplitude spectrum popup.

Author & Copyright: Dr. Thomas Hertweck, geophysics@email.de

License: GNU General Public License, Version 3
         https://www.gnu.org/licenses/gpl-3.0.html
"""
import numpy as np
import tkinter as tk

from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
from matplotlib.figure import Figure
from matplotlib.patches import Rectangle
from tkinter import ttk

from .processing import amplitude_spectrum

CLICK_PIXELS = 5      # smaller mouse movements count as a click
MIN_SAMPLES = 8


class SpectrumTool:
    """Spectrum mouse mode: click on a trace or drag a window."""

    def __init__(self, viewer):
        self.viewer = viewer
        self.active = tk.BooleanVar(value=False)
        self.db = tk.BooleanVar(value=False)
        self.common = tk.BooleanVar(value=False)
        self.raw = tk.BooleanVar(value=False)
        self.keep = tk.BooleanVar(value=False)    # keep selections on a new ensemble
        self.gather = None                        # lookup keys the selections belong to
        self.selections = []
        self.highlights = []
        self.popup = None
        self.press = None
        self.rubber = None
        self.background = None
        self.counter = 0
        canvas = viewer.canvas
        canvas.mpl_connect("button_press_event", self._on_press)
        canvas.mpl_connect("motion_notify_event", self._on_motion)
        canvas.mpl_connect("button_release_event", self._on_release)

    # ------------------------------------------------------------- mouse
    def toggle(self):
        """Switch the mode on or off; pan and zoom are released."""
        if self.active.get():
            toolbar = self.viewer.toolbar
            mode = str(toolbar.mode).lower()
            if "pan" in mode:
                toolbar.pan()
                self.active.set(True)
            elif "zoom" in mode:
                toolbar.zoom()
                self.active.set(True)
            self.viewer.canvas.get_tk_widget().configure(cursor="crosshair")
        else:
            self.viewer.canvas.get_tk_widget().configure(cursor="")

    def _on_press(self, event):
        if (not self.active.get() or event.button != 1 or event.inaxes is not self.viewer.ax
                or self.viewer.loaded_key is None):
            return
        self.press = (event.x, event.y, event.xdata, event.ydata)
        self.rubber = Rectangle((event.xdata, event.ydata), 0, 0, fill=False, lw=2,
                                ec=self._next_color(), animated=True, zorder=6)
        self.viewer.ax.add_patch(self.rubber)
        self.background = self.viewer.canvas.copy_from_bbox(self.viewer.ax.bbox)

    def _on_motion(self, event):
        if self.press is None or event.inaxes is not self.viewer.ax:
            return
        x0, y0 = self.press[2:]
        self.rubber.set_bounds(x0, y0, event.xdata-x0, event.ydata-y0)
        canvas = self.viewer.canvas
        canvas.restore_region(self.background)
        self.viewer.ax.draw_artist(self.rubber)
        canvas.blit(self.viewer.ax.bbox)

    def _on_release(self, event):
        if self.press is None:
            return
        px, py, x0, y0 = self.press
        self.press = None
        self.rubber.remove()
        # a release outside the axes is moved onto its edge
        box = self.viewer.ax.bbox
        ex, ey = np.clip(event.x, box.x0, box.x1), np.clip(event.y, box.y0, box.y1)
        x1, y1 = self.viewer.ax.transData.inverted().transform((ex, ey))
        if abs(ex-px) < CLICK_PIXELS and abs(ey-py) < CLICK_PIXELS:
            self.add_trace(x0)
        else:
            self.add_window(x0, x1, y0, y1)
        self.viewer.canvas.draw_idle()

    # ------------------------------------------------------------- selections
    def _next_color(self):
        return f"C{self.counter % 10}"

    def new_ensemble(self, gather):
        """
        Called when another ensemble is loaded, before it is plotted.

        Selections are kept if requested, but never for other lookup keys, as
        the horizontal positions would then have a different meaning.
        """
        if not self.keep.get() or gather != self.gather:
            self.clear()
        self.gather = gather

    def _add(self, **selection):
        selection["color"] = self._next_color()
        self.counter += 1
        selection["number"] = self.counter
        self.selections.append(selection)
        self.draw_highlights()
        self.show()

    def add_trace(self, x):
        """Select the whole trace nearest to position x."""
        v = self.viewer
        if v._in_gap(x):
            return
        pos = float(v.h[np.argmin(np.abs(v.h - x))])
        self._add(kind="trace", x=(pos, pos), t=None)

    def add_window(self, x0, x1, t0, t1):
        """Select a window in position and time."""
        v = self.viewer
        x, t = tuple(sorted((float(x0), float(x1)))), tuple(sorted((float(t0), float(t1))))
        if np.count_nonzero((v.t >= t[0]) & (v.t <= t[1])) < MIN_SAMPLES:
            v.status_lbl.configure(text=f"Window too short: at least {MIN_SAMPLES} samples are needed",
                                   style="RedText.TLabel")
            return
        self._add(kind="window", x=x, t=t)

    def _extract(self, sel):
        """Data of one selection as (traces, samples), or None."""
        v = self.viewer
        data = v.ensemble["data"] if self.raw.get() else v.data
        # a kept selection may lie outside the data of the current ensemble
        half = 0.5*v._trace_spacing(v.h)
        if sel["x"][1] < v.h.min()-half or sel["x"][0] > v.h.max()+half:
            return None
        if sel["kind"] == "trace":
            if v._in_gap(sel["x"][0]):
                return None
            return data[[np.argmin(np.abs(v.h - sel["x"][0]))], :]
        traces = self._window_traces(sel)
        if traces.size == 0:
            return None
        samples = np.nonzero((v.t >= sel["t"][0]) & (v.t <= sel["t"][1]))[0]
        if samples.size < MIN_SAMPLES:
            return None
        return data[np.ix_(traces, samples)]

    def _window_traces(self, sel):
        """Indices of the traces in a window (the nearest one if it lies between two)."""
        v = self.viewer
        traces = np.nonzero((v.h >= sel["x"][0]) & (v.h <= sel["x"][1]))[0]
        if traces.size:
            return traces
        centre = 0.5*sum(sel["x"])
        half = 0.5*v._trace_spacing(v.h)
        if v._in_gap(centre) or centre < v.h.min()-half or centre > v.h.max()+half:
            return traces
        return np.array([np.argmin(np.abs(v.h - centre))])

    def _label(self, sel):
        if sel["kind"] == "trace":
            return f"{sel['number']}: trace at {sel['x'][0]:.10g}"
        # header values of the outermost traces used; without any, the window itself
        traces = self._window_traces(sel)
        if traces.size:
            first, last = self.viewer.h[traces].min(), self.viewer.h[traces].max()
            positions = f"{first:.10g} to {last:.10g}"
        else:
            positions = f"{sel['x'][0]:.6g} to {sel['x'][1]:.6g}"
        return f"{sel['number']}: {positions}, {sel['t'][0]:.3f}-{sel['t'][1]:.3f} s"

    def draw_highlights(self):
        """Mark all selections on the seismic display."""
        ax = self.viewer.ax
        xlim, ylim = ax.get_xlim(), ax.get_ylim()
        for artist in self.highlights:
            if artist.axes is not None:
                artist.remove()
        self.highlights = []
        for sel in self.selections:
            if sel["kind"] == "trace":
                artist = ax.axvline(sel["x"][0], color=sel["color"], lw=2, zorder=5)
            else:
                (x0, x1), (t0, t1) = sel["x"], sel["t"]
                artist = ax.add_patch(Rectangle((x0, t0), x1-x0, t1-t0, fill=False,
                                                ec=sel["color"], lw=2.5, zorder=5))
            self.highlights.append(artist)
        # selections reaching beyond the data must not change the view
        ax.set_xlim(xlim)
        ax.set_ylim(ylim)

    def remove_last(self):
        if self.selections:
            self.selections.pop()
            self.counter -= 1
            self._changed()

    def clear(self):
        self.selections = []
        self.counter = 0
        self._changed()

    def _changed(self):
        self.draw_highlights()
        self.update_plot()
        self.viewer.canvas.draw_idle()

    # ------------------------------------------------------------- popup
    def show(self):
        """Open the popup if needed and plot all spectra."""
        if self.popup is None:
            self.popup = tk.Toplevel(self.viewer.root)
            self.popup.title("Amplitude spectrum")
            self.popup.geometry("800x550")
            self.popup.protocol("WM_DELETE_WINDOW", self.close)

            bar = ttk.Frame(self.popup)
            bar.pack(side=tk.TOP, fill=tk.X, padx=5, pady=5)
            ttk.Radiobutton(bar, text="Linear", variable=self.db, value=False, command=self.update_plot).pack(side=tk.LEFT)
            ttk.Radiobutton(bar, text="dB", variable=self.db, value=True, command=self.update_plot).pack(side=tk.LEFT, padx=(5, 15))
            ttk.Checkbutton(bar, text="Common 0 dB", variable=self.common, command=self.update_plot).pack(side=tk.LEFT)
            ttk.Checkbutton(bar, text="Raw data", variable=self.raw, command=self.update_plot).pack(side=tk.LEFT, padx=10)
            ttk.Checkbutton(bar, text="Keep windows", variable=self.keep).pack(side=tk.LEFT)
            ttk.Button(bar, text="Clear all", command=self.clear).pack(side=tk.RIGHT)
            ttk.Button(bar, text="Remove last", command=self.remove_last).pack(side=tk.RIGHT, padx=5)

            self.figure = Figure(layout="constrained")
            self.spec_ax = self.figure.add_subplot()
            self.spec_canvas = FigureCanvasTkAgg(self.figure, master=self.popup)
            NavigationToolbar2Tk(self.spec_canvas, self.popup).update()
            self.spec_canvas.get_tk_widget().pack(side=tk.TOP, fill=tk.BOTH, expand=True)
        self.update_plot()

    def update_plot(self):
        if self.popup is None:
            return
        ax = self.spec_ax
        ax.clear()
        curves = []
        for sel in self.selections:
            data = self._extract(sel)
            if data is None:
                ax.plot([], [], color=sel["color"], label=self._label(sel) + " (no data)")
            else:
                curves.append((sel, *amplitude_spectrum(data, float(self.viewer.dt))))
        top = max((amp.max() for _, _, amp in curves), default=0)
        for sel, f, amp in curves:
            if self.db.get():
                ref = (top if self.common.get() else amp.max()) or 1.0
                amp = 20*np.log10(np.maximum(amp/ref, 1e-6))
            ax.plot(f, amp, color=sel["color"], label=self._label(sel))
        ax.set_xlabel("frequency (Hz)")
        ax.set_ylabel("amplitude (dB)" if self.db.get() else "amplitude")
        if self.db.get():
            ax.set_ylim(-60, 3)
        else:
            ax.set_ylim(bottom=0)
        ax.set_xlim(left=0)
        ax.grid(True, color="0.8")
        if self.selections:
            ax.legend(fontsize="small")
            if len(self.viewer.headers) > 1:
                ax.set_title(f"ensemble {self.viewer.loaded_key}", fontsize="medium")
        self.spec_canvas.draw_idle()

    def close(self):
        """Close the popup and remove all selections."""
        if self.popup is not None:
            self.popup.destroy()
            self.popup = None
        self.clear()
