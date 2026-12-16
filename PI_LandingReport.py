"""
Landing Report for X-Plane 12 (requires XPPython3)

Install: put this file in  X-Plane 12/Resources/plugins/PythonPlugins/
Log:     every landing is appended to  X-Plane 12/Output/landing_log.csv

How grades work
  The F line is the descent rate the landing gear is certified to take:
    Airliners, regional, business  10 ft/s = 600 fpm   14 CFR 25.473
    Light aircraft   4.4 * (W/S)^0.25 ft/s, 7 to 10    14 CFR 23.473 (pre-2017)
    Helicopters      13 inch drop = 8.35 ft/s          14 CFR 27.725
    Gliders          1.77 m/s = 348 fpm                CS 22.473
  The A line is the average touchdown measured by FAA runway camera surveys
  where one is known, otherwise 20% of the F line (120 fpm for an airliner,
  which matches the surveys' overall average of about 2 ft/s).
  B and C end at 40% and 60% of the F line. On an airliner that is 240 fpm,
  where 737 crews tend to report a hard landing, and 360 fpm, the certified
  limit at maximum takeoff weight.
  Peak G only affects the grade where a real limit for the type is known.
"""
import csv
import os
from datetime import datetime

import imgui
from XPPython3 import xp, xp_imgui

__version__ = "0.1.1"

# ---------------------------------------------------------------- settings --
UI_SCALE = 1.0          # 1.25 or 1.5 makes the whole card bigger
SHOW_SECONDS = 20       # popup time (it stays while the mouse is over it)
ARM_SECONDS = 4.0       # must be airborne this long before a touchdown counts
SETTLE_SECONDS = 2.0    # must stay on the ground this long to finish a report
BOUNCE_SECONDS = 0.25   # airborne at least this long between touches = a bounce

# ----------------------------------------------------------- aircraft data --
FPS = 60                # 1 ft/s in fpm
KG_TO_LB = 2.20462

# Average real touchdown in fpm, from FAA video landing surveys
A320_FAMILY = ("A318", "A319", "A320", "A321", "A19N", "A20N", "A21N")
B737_CLASSIC = ("B733", "B734", "B735")
B737_NG = ("B736", "B737", "B738", "B739")
B737_MAX = ("B37M", "B38M", "B39M")
MEASURED_AVERAGE = {
    **dict.fromkeys(A320_FAMILY, 171),
    **dict.fromkeys(B737_CLASSIC + B737_NG + B737_MAX, 163),
}

# Peak G that calls for a hard landing inspection
G_LIMIT = {
    **dict.fromkeys(A320_FAMILY, 2.6),
    **dict.fromkeys(B737_CLASSIC, 2.1),
    **dict.fromkeys(B737_NG, 2.2),
    "B744": 1.7,
}
LIGHT_G_LIMIT = 2.67    # minimum design load factor, 14 CFR 23.473(g)
GLIDER_G_LIMIT = 3.0    # minimum design load factor, CS 22.473

# Wing area in square feet, for the light aircraft formula. A light aircraft
# not listed here gets the rule's minimum, 7 ft/s (420 fpm).
WING_AREA = {
    "C150": 160, "C152": 160, "C172": 174, "C72R": 174, "C182": 174,
    "C82R": 174, "C206": 174, "C210": 175, "C208": 279, "C310": 179,
    "PA18": 178.5, "P28A": 170, "P28R": 170, "PA32": 174.5, "PA34": 208.7,
    "PA44": 183.8, "PA46": 175, "P46T": 183, "BE33": 181, "BE35": 181,
    "BE36": 181, "BE58": 199.2, "BE9L": 294, "SR20": 144.9, "SR22": 144.9,
    "S22T": 144.9, "SF50": 195.7, "DA40": 145.7, "DA42": 175.3,
    "RV10": 148, "PC12": 277.8, "TBM9": 193.7, "M20P": 174.8, "M20T": 174.8,
}

# Carrier jets have far stronger gear: lowest published US Navy design figure
CARRIER_JETS = ("F14", "F18", "F18H", "F18S", "F4", "A4", "T45", "E2", "S3")
CARRIER_LIMIT = 1473

FPM_STEPS = (0.1, 0.2, 0.4, 0.6, 1.0)      # grade limits as a share of F line
G_STEPS = (0.15, 0.3, 0.5, 0.7, 1.0)       # same, measured from 1 G

GRADES = [   # grade, headline, note
    ("A+", "Butter!", "Barely felt that one"),
    ("A", "Smooth landing", "Nicely done"),
    ("B", "Good landing", "Solid and normal"),
    ("C", "Firm landing", "Hold the flare a touch longer"),
    ("D", "Hard landing", "Start the flare earlier"),
    ("F", "Very hard landing", "Beyond the gear's design limit"),
]
# -----------------------------------------------------------------------------

MPS_TO_FPM = 196.8504
MPS_TO_KT = 1.943844

DATAREFS = {
    "on_ground": "sim/flightmodel/failures/onground_any",
    "paused": "sim/time/paused",
    "replay": "sim/time/is_in_replay",
    "vy": "sim/flightmodel/position/local_vy",             # m/s, up is +
    "g": "sim/flightmodel/forces/g_nrml",
    "ias": "sim/flightmodel/position/indicated_airspeed",  # knots
    "gs": "sim/flightmodel/position/groundspeed",          # m/s
    "pitch": "sim/flightmodel/position/theta",
    "bank": "sim/flightmodel/position/phi",
    "heading": "sim/flightmodel/position/psi",             # degrees true
    "track": "sim/flightmodel/position/hpath",             # degrees true
}
INT_REFS = ("on_ground", "paused", "replay")

# Used to identify the aircraft; a missing one is simply skipped
AIRCRAFT_REFS = {
    "icao": "sim/aircraft/view/acf_ICAO",
    "max_kg": "sim/aircraft/weight/acf_m_max",
    "helicopter": "sim/aircraft2/metadata/is_helicopter",
    "glider": "sim/aircraft2/metadata/is_glider",
    "military": "sim/aircraft2/metadata/is_military",
}


def aircraft_profile(icao, max_kg, flags):
    """Work out real-world limits for the aircraft being flown."""
    g_limit = G_LIMIT.get(icao)
    if icao in CARRIER_JETS:
        name, limit, rule = "Carrier jet", CARRIER_LIMIT, "US Navy design figure"
    elif "helicopter" in flags:
        # speed after a 13 inch free fall
        limit = (2 * 32.174 * 13 / 12) ** 0.5 * FPS
        name, rule = "Helicopter", "14 CFR 27.725"
    elif "glider" in flags:
        name, limit, rule = "Glider", 1.77 * MPS_TO_FPM, "CS 22.473"
        g_limit = GLIDER_G_LIMIT
    elif max_kg <= 5670:        # 12,500 lb
        area = WING_AREA.get(icao)
        fps = 4.4 * (max_kg * KG_TO_LB / area) ** 0.25 if area else 7
        limit = min(max(fps, 7), 10) * FPS
        name, rule = "Light aircraft", "14 CFR 23.473"
        g_limit = LIGHT_G_LIMIT
    elif "military" in flags:
        name, limit, rule = "Military", 10 * FPS, "10 ft/s, land-based"
    else:
        limit, rule = 10 * FPS, "14 CFR 25.473"
        name = ("Regional / business" if max_kg <= 45000 else
                "Airliner" if max_kg <= 136000 else "Heavy")

    fpm_limits = [limit * step for step in FPM_STEPS]
    if icao in MEASURED_AVERAGE:
        fpm_limits[1] = MEASURED_AVERAGE[icao]
        fpm_limits[0] = fpm_limits[1] / 2
    return {
        "icao": icao, "name": name, "rule": rule,
        "fpm_limits": [round(x) for x in fpm_limits],
        "g_limits": [round(1 + (g_limit - 1) * step, 2)
                     for step in G_STEPS] if g_limit else None,
    }


def grade_landing(fpm, peak_g, bounces, profile):
    """Index into GRADES, from descent rate and G; a bounce costs one letter."""
    level = sum(fpm > x for x in profile["fpm_limits"])
    if profile["g_limits"]:
        level = max(level, sum(peak_g > x for x in profile["g_limits"]))
    return min(level + (1 if bounces else 0), len(GRADES) - 1)


class LandingDetector:
    """Feed it one sample per frame; returns a report when a landing is done."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.air_time = 0.0
        self.ground_time = 0.0
        self.armed = False
        self.last_air = None    # most recent airborne sample
        self.landing = None     # landing currently being measured

    def update(self, s, dt):
        return self._ground(s, dt) if s["on_ground"] else self._air(s, dt)

    def _air(self, s, dt):
        self.ground_time = 0.0
        self.air_time += dt
        self.last_air = s
        if self.air_time >= ARM_SECONDS:
            self.armed = True
            if self.landing:            # climbed away: touch-and-go
                return self._finish()
        return None

    def _ground(self, s, dt):
        # Use the last airborne frame: once the wheels touch, the gear has
        # already started absorbing the descent rate.
        if self.armed and self.last_air:
            a = self.last_air
            self.landing = {
                "fpm": max(0.0, -a["vy"] * MPS_TO_FPM),
                "g": s["g"],
                "bounces": 0,
                "ias": a["ias"],
                "gs": a["gs"] * MPS_TO_KT,
                "pitch": a["pitch"],
                "bank": a["bank"],
                "crab": (a["heading"] - a["track"] + 180) % 360 - 180,
            }
            self.armed = False
        elif self.landing and self.air_time >= BOUNCE_SECONDS:
            self.landing["bounces"] += 1
            self.landing["fpm"] = max(self.landing["fpm"],
                                      -self.last_air["vy"] * MPS_TO_FPM)

        self.air_time = 0.0
        self.ground_time += dt
        if self.landing:
            self.landing["g"] = max(self.landing["g"], s["g"])
            if self.ground_time >= SETTLE_SECONDS:
                return self._finish()
        return None

    def _finish(self):
        report, self.landing = self.landing, None
        return report


# ------------------------------------------------------------------ the card --
def rgb(hex_color, alpha=1.0):
    return tuple(int(hex_color[i:i + 2], 16) / 255 for i in (0, 2, 4)) + (alpha,)


BG, TILE, TRACK = rgb("12161D", 0.96), rgb("1E2530"), rgb("2A3340")
TEXT, MUTED, DARK = rgb("F4F7FA"), rgb("A3B0C0"), rgb("10141A")
# one color per grade, A+ to F
COLORS = [rgb(c) for c in
          ("2EE6A6", "4ADE80", "B5E04A", "FFD043", "FF9A3C", "FF5A5A")]

WIDTH, HEIGHT, PAD = 440, 496, 24


def find_font(bold):
    """A clean font from X-Plane itself, else from the operating system."""
    xp_fonts = os.path.join(xp.getSystemPath(), "Resources", "fonts")
    if bold:
        names = [os.path.join(xp_fonts, "Roboto-Bold.ttf"),
                 os.path.join(xp_fonts, "Roboto-Medium.ttf"),
                 "C:/Windows/Fonts/segoeuib.ttf",
                 "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
                 "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]
    else:
        names = [os.path.join(xp_fonts, "Roboto-Regular.ttf"),
                 "C:/Windows/Fonts/segoeui.ttf",
                 "/System/Library/Fonts/Supplemental/Arial.ttf",
                 "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]
    return next((n for n in names if os.path.isfile(n)), None)


class Card:
    """The popup: a borderless window drawn with imgui."""

    def __init__(self):
        self.report = None
        self.time_left = 0.0
        self.drag = None
        left, top, _, _ = xp.getScreenBoundsGlobal()
        left, top = left + 60, top - 90
        self.window = xp_imgui.Window(
            left=left, top=top,
            right=left + int(WIDTH * UI_SCALE),
            bottom=top - int(HEIGHT * UI_SCALE),
            visible=0, draw=self.draw,
            decoration=xp.WindowDecorationSelfDecorated)
        self.window.setTitle("Landing Report")

        # The new window's imgui context is current here, so style it
        style = imgui.get_style()
        style.window_rounding = 16 * UI_SCALE
        style.window_border_size = 0
        style.colors[imgui.COLOR_WINDOW_BACKGROUND] = BG
        self.fonts = {}
        for name, size, bold in (("small", 15, False), ("body", 17, False),
                                 ("value", 20, True), ("title", 26, True),
                                 ("grade", 50, True)):
            path = find_font(bold)
            self.fonts[name] = imgui.get_io().fonts.add_font_from_file_ttf(
                path, size * UI_SCALE) if path else None
        self.window.renderer.refresh_font_texture()

    def show(self, report=None):
        self.report = report or self.report
        self.time_left = SHOW_SECONDS
        xp.setWindowIsVisible(self.window.windowID, 1)

    def hide(self):
        self.time_left = 0.0
        xp.setWindowIsVisible(self.window.windowID, 0)

    def tick(self, dt):
        """Count down to hiding; hovering keeps the card open."""
        if self.time_left > 0 and self.mouse() is None:
            self.time_left -= dt
            if self.time_left <= 0:
                self.hide()

    def delete(self):
        self.window.delete()

    def mouse(self):
        """Mouse position in card units, or None when outside the card."""
        left, top, _, _ = xp.getWindowGeometry(self.window.windowID)
        mx, my = xp.getMouseLocationGlobal()
        x, y = (mx - left) / UI_SCALE, (top - my) / UI_SCALE
        return (x, y) if 0 <= x <= WIDTH and 0 <= y <= HEIGHT else None

    # ------------------------------------------------------ drawing helpers --
    def text(self, x, y, string, font, color, align=0.0):
        """align: 0 = x is the left edge, 0.5 = center, 1 = right edge"""
        if self.fonts[font]:
            imgui.push_font(self.fonts[font])
        width = imgui.calc_text_size(string)[0]
        imgui.get_window_draw_list().add_text(
            round(x * UI_SCALE - width * align), round(y * UI_SCALE),
            imgui.get_color_u32_rgba(*color), string)
        if self.fonts[font]:
            imgui.pop_font()

    def box(self, x, y, w, h, color, radius=0):
        s = UI_SCALE
        imgui.get_window_draw_list().add_rect_filled(
            x * s, y * s, (x + w) * s, (y + h) * s,
            imgui.get_color_u32_rgba(*color), radius * s)

    def gauge(self, y, label, value, shown, limits, start, limit_format):
        """Bar split into grade-colored zones, with a marker at the value."""
        x, width = PAD, WIDTH - 2 * PAD
        end = limits[-1] + (limits[-1] - start) * 0.2

        def pos(v):
            return x + width * (min(max(v, start), end) - start) / (end - start)

        self.text(x, y + 4, label, "body", MUTED)
        self.text(x + width, y, shown, "value", TEXT, 1)
        edges = [start, *limits, end]
        for i, color in enumerate(COLORS):
            a, b = pos(edges[i]), pos(edges[i + 1])
            self.box(a, y + 32, b - a - 2, 10, color, 2)
        for limit in limits[1:]:
            self.text(pos(limit) - 1, y + 48, limit_format.format(limit),
                      "small", MUTED, 0.5)
        marker = min(max(pos(value), x + 3), x + width - 3)
        self.box(marker - 5, y + 26, 10, 22, DARK, 5)
        self.box(marker - 3, y + 28, 6, 18, TEXT, 3)

    def tile(self, col, row, label, value, color=TEXT):
        width = (WIDTH - 2 * PAD - 20) / 3
        x, y = PAD + col * (width + 10), 324 + row * 68
        self.box(x, y, width, 58, TILE, 10)
        self.text(x + 12, y + 8, label, "small", MUTED)
        self.text(x + 12, y + 28, value, "value", color)

    # ------------------------------------------------------------- the card --
    def draw(self, window_id, ref_con):
        self.handle_mouse(window_id)
        r = self.report
        if not r:
            self.text(PAD, 18, "Landing report", "body", MUTED)
            self.text(WIDTH / 2, 206, "No landing yet", "title", TEXT, 0.5)
            self.text(WIDTH / 2, 242, "Go fly one!", "body", MUTED, 0.5)
            return

        profile = r["profile"]
        grade, headline, note = GRADES[r["level"]]
        color = COLORS[r["level"]]
        if r["bounces"]:
            times = "once" if r["bounces"] == 1 else f"{r['bounces']} times"
            note = f"Bounced {times}: one grade lower"

        self.text(PAD, 18, "  |  ".join(
            filter(None, (profile["icao"], profile["name"]))), "body", MUTED)

        self.box(PAD, 54, 88, 88, color, 18)
        self.text(PAD + 44, 68, grade, "grade", DARK, 0.5)
        self.text(PAD + 108, 66, headline, "title", TEXT)
        self.text(PAD + 108, 102, note, "body", MUTED)

        self.gauge(162, "Landing rate", r["fpm"], f"{r['fpm']:.0f} fpm down",
                   profile["fpm_limits"], 0, "{:.0f}")
        if profile["g_limits"]:
            self.gauge(242, "Peak G", r["g"], f"{r['g']:.2f} G",
                       profile["g_limits"], 1.0, "{:.1f}")
        else:
            self.text(PAD, 246, "Peak G", "body", MUTED)
            self.text(WIDTH - PAD, 242, f"{r['g']:.2f} G", "value", TEXT, 1)
            self.box(PAD, 274, WIDTH - 2 * PAD, 10, TRACK, 2)
            self.text(PAD, 290, "Not graded: no G limit on file for this type",
                      "small", MUTED)

        def side(v, positive, negative):
            word = positive if v > 0 else negative
            return f"{abs(v):.1f}\u00b0" + (f" {word}" if abs(v) >= 0.05 else "")

        self.tile(0, 0, "Airspeed", f"{r['ias']:.0f} kt")
        self.tile(1, 0, "Ground speed", f"{r['gs']:.0f} kt")
        self.tile(2, 0, "Bounces", str(r["bounces"]),
                  COLORS[4] if r["bounces"] else TEXT)
        self.tile(0, 1, "Pitch", side(r["pitch"], "up", "down"))
        self.tile(1, 1, "Bank", side(r["bank"], "right", "left"))
        self.tile(2, 1, "Crab", side(r["crab"], "right", "left"))

        self.text(PAD, 459, f"Gear design limit {profile['fpm_limits'][-1]} fpm"
                            f"  ({profile['rule']})", "small", MUTED)

        # time left before the card hides itself
        full = WIDTH - 2 * PAD
        left = full * max(0.0, min(1.0, self.time_left / SHOW_SECONDS))
        self.box(PAD, 484, full, 3, TRACK, 1.5)
        if left >= 3:
            self.box(PAD, 484, left, 3, MUTED, 1.5)

    def handle_mouse(self, window_id):
        """Close button, and drag anywhere else to move the card."""
        mouse = self.mouse()
        on_close = bool(mouse and mouse[0] >= WIDTH - 50 and mouse[1] <= 46)
        if on_close:
            self.box(WIDTH - 46, 12, 30, 30, TRACK, 8)
        draw_list = imgui.get_window_draw_list()
        ink = imgui.get_color_u32_rgba(*(TEXT if on_close else MUTED))
        s, cx, cy = UI_SCALE, WIDTH - 31, 27
        draw_list.add_line((cx - 5) * s, (cy - 5) * s,
                           (cx + 5) * s, (cy + 5) * s, ink, 2 * s)
        draw_list.add_line((cx - 5) * s, (cy + 5) * s,
                           (cx + 5) * s, (cy - 5) * s, ink, 2 * s)

        left, top, right, bottom = xp.getWindowGeometry(window_id)
        mx, my = xp.getMouseLocationGlobal()
        if imgui.is_mouse_clicked(0):
            if on_close:
                self.hide()
            else:
                self.drag = (mx - left, my - top)
        elif not imgui.is_mouse_down(0):
            self.drag = None
        elif self.drag:
            dx, dy = mx - self.drag[0] - left, my - self.drag[1] - top
            if dx or dy:
                xp.setWindowGeometry(window_id, left + dx, top + dy,
                                     right + dx, bottom + dy)


class PythonInterface:      # XPPython3 looks for exactly this name
    def XPluginStart(self):
        self.refs = {}
        self.aircraft_refs = {}
        self.detector = LandingDetector()
        self.card = None
        self.loop = None

        self.cmd = xp.createCommand("landing_report/show_last",
                                    "Show last landing report")
        xp.registerCommandHandler(self.cmd, self.on_command, 1, None)
        self.menu_item = xp.appendMenuItemWithCommand(
            xp.findPluginsMenu(), "Show Last Landing Report", self.cmd)
        return (f"Landing Report {__version__}", "kendrick.landingreport",
                "Grades your landing after touchdown")

    def XPluginEnable(self):
        for key, name in DATAREFS.items():
            self.refs[key] = xp.findDataRef(name)
            if not self.refs[key]:
                xp.log(f"dataref not found: {name}")
                return 0
        self.aircraft_refs = {k: xp.findDataRef(n)
                              for k, n in AIRCRAFT_REFS.items()}
        self.detector.reset()
        self.loop = xp.createFlightLoop(self.on_frame, 1, None)
        xp.scheduleFlightLoop(self.loop, -1, 1)      # -1 = every frame
        return 1

    def XPluginDisable(self):
        if self.loop:
            xp.destroyFlightLoop(self.loop)
            self.loop = None
        if self.card:
            self.card.delete()
            self.card = None

    def XPluginStop(self):
        xp.unregisterCommandHandler(self.cmd, self.on_command, 1, None)
        xp.removeMenuItem(xp.findPluginsMenu(), self.menu_item)

    def XPluginReceiveMessage(self, who, message, param):
        # New flight, new aircraft or a crash: forget the approach in progress
        if message in (xp.MSG_PLANE_LOADED, xp.MSG_AIRPORT_LOADED,
                       xp.MSG_PLANE_CRASHED):
            self.detector.reset()

    # ------------------------------------------------------------ callbacks --
    def on_frame(self, since_last, elapsed, counter, ref_con):
        if self.card:
            self.card.tick(since_last)
        s = {k: xp.getDatai(r) if k in INT_REFS else xp.getDataf(r)
             for k, r in self.refs.items()}
        if not s["paused"] and not s["replay"]:
            report = self.detector.update(s, since_last)
            if report:
                self.publish(report)
        return -1

    def on_command(self, cmd, phase, ref_con):
        if phase == xp.CommandBegin:
            self.show()
        return 1

    # --------------------------------------------------------------- output --
    def current_profile(self):
        refs = self.aircraft_refs
        icao = (xp.getDatas(refs["icao"]) or "") if refs["icao"] else ""
        icao = icao.split("\0")[0].strip().upper()
        max_kg = xp.getDataf(refs["max_kg"]) if refs["max_kg"] else 0
        flags = [k for k in ("helicopter", "glider", "military")
                 if refs[k] and xp.getDatai(refs[k])]
        return aircraft_profile(icao, max_kg, flags)

    def publish(self, r):
        r["profile"] = self.current_profile()
        r["level"] = grade_landing(r["fpm"], r["g"], r["bounces"], r["profile"])
        self.save(r)
        self.show(r)

    def show(self, report=None):
        if not self.card:
            self.card = Card()
        self.card.show(report)

    def save(self, r):
        path = os.path.join(xp.getSystemPath(), "Output", "landing_log.csv")
        try:
            is_new = not os.path.exists(path)
            with open(path, "a", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                if is_new:
                    w.writerow(["time", "aircraft", "class", "grade", "fpm",
                                "limit_fpm", "peak_g", "bounces", "kias",
                                "gs_kt", "pitch", "bank", "crab"])
                p = r["profile"]
                w.writerow([datetime.now().isoformat(" ", "seconds"),
                            p["icao"], p["name"], GRADES[r["level"]][0],
                            round(-r["fpm"]), p["fpm_limits"][-1],
                            round(r["g"], 2), r["bounces"], round(r["ias"]),
                            round(r["gs"]), round(r["pitch"], 1),
                            round(r["bank"], 1), round(r["crab"], 1)])
        except OSError as e:     # e.g. the CSV is open in Excel
            xp.log(f"could not write landing log: {e}")
