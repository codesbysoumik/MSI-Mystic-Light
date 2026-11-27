"""mystic.py - own Mystic Light controller for the MSI Vector (MS-1603, 24 zones).

python mystic.py list            show presets
python mystic.py "rainbow wave"  apply a preset (software ones keep running, Ctrl+C to stop)
python mystic.py keys            print which zone each key you press maps to
python mystic.py tray            tray icon with a preset menu (pip install pystray pillow keyboard)
"""
import colorsys, json, math, sys, threading, time
from pathlib import Path

import hid

VID, PID, N = 0x1462, 0x1603, 24
HERE = Path(__file__).parent
PRESETS_FILE, LAST_FILE = HERE / "presets.json", HERE / "last_preset.txt"
HOTKEY = "ctrl+alt+r"          # cycles presets in tray mode

# ---------------- protocol (decoded from MSI Center captures) ----------------
MODE = {"static": 1, "breathing": 2, "wave": 4, "dance": 5, "wheel": 6, "bounce": 7}
# mode: (speed, b7, direction). speed = 16-bit little-endian period, bigger = slower.
# values are what MSI Center sent; b7 meaning is only known for bounce (size)
DEFAULTS = {"static": (350, 8, 1), "breathing": (400, 8, 1), "wave": (200, 8, 1),
            "dance": (100, 8, 1), "wheel": (200, 5, 1), "bounce": (100, 2, 0)}
RAINBOW = [(255, 0, 0), (255, 255, 0), (0, 255, 0), (0, 255, 255),
           (0, 0, 255), (255, 0, 255), (255, 0, 0)]


def pad(b):
    return bytes(b) + bytes(64 - len(b))


ALL = pad([0x02, 0x01] + [0xFF] * 32)


def select(mask):
    return pad([0x02, 0x01, mask & 0xFF, (mask >> 8) & 0xFF, (mask >> 16) & 0xFF])


def make_stops(colors, mode):
    if colors in (None, "rainbow"):
        colors = RAINBOW
    colors = [tuple(c) for c in colors]
    if len(colors) == 1:
        colors = colors * 2
    if mode == "breathing" and len(colors) == 2:
        colors = colors + [colors[0]]          # A -> B -> A, like MSI Center
    n = len(colors)
    return [(round(100 * k / (n - 1)), c) for k, c in enumerate(colors)]


def effect_packet(mode, speed, stops, b7, direction):
    b = [0x02, 0x02, mode, speed & 0xFF, speed >> 8, 0x00, 0x32, b7, 0x01, direction]
    for pos, (r, g, bl) in stops:
        b += [pos, r, g, bl]
    return pad(b)


# ---------------- device ----------------
class Keyboard:
    def __init__(self, group_masks=True):
        self.group_masks = group_masks         # False = one packet pair per zone (safer)
        self.lock = threading.Lock()
        self.dev = None
        self.open()

    def open(self):
        self.dev = hid.device()
        self.dev.open(VID, PID)

    def close(self):
        if self.dev:
            self.dev.close()
            self.dev = None

    def send(self, pkt):
        with self.lock:
            self.dev.send_feature_report(pkt)

    def hardware(self, p):
        mode = p["mode"]
        speed, b7, direction = DEFAULTS[mode]
        pkt = effect_packet(MODE[mode], p.get("speed", speed),
                            make_stops(p.get("colors"), mode),
                            p.get("b7", b7), p.get("direction", direction))
        self.send(ALL)
        self.send(pkt)

    def set_zones(self, colors):
        """colors: 24 (r, g, b). Static color per zone."""
        if self.group_masks:
            groups = {}
            for i, c in enumerate(colors):
                groups[c] = groups.get(c, 0) | (1 << i)
            items = [(mask, c) for c, mask in groups.items()]
        else:
            items = [(1 << i, c) for i, c in enumerate(colors)]
        for mask, c in items:
            self.send(select(mask))
            self.send(effect_packet(1, 350, make_stops([c], "static"), 8, 1))


# ---------------- layout + software effects ----------------
TOP = [0.04, 0.11, 0.21, 0.33, 0.45, 0.565, 0.69, 0.80, 0.877, 0.927, 0.975]            # zones 0-10
BOT = [0.04, 0.10, 0.16, 0.22, 0.29, 0.39, 0.51, 0.63, 0.735, 0.82, 0.877, 0.924, 0.975]  # zones 11-23
X = TOP + BOT
Y = [0.0] * 11 + [1.0] * 13


def hsv(h, s=1.0, v=1.0):
    return tuple(int(x * 255) for x in colorsys.hsv_to_rgb(h % 1, s, v))


def lerp(a, b, k):
    return tuple(int(a[j] + (b[j] - a[j]) * k) for j in range(3))


def fx_sweep(i, t, p):
    return hsv(X[i] - t * p.get("speed", 0.3))


def fx_ripple(i, t, p):
    d = math.hypot(X[i] * 4, Y[i] * 1.5)
    return hsv(d / 6 - t * p.get("speed", 0.3), 1, 0.5 + 0.5 * math.sin(d * 2 - t * 4))


def fx_aurora(i, t, p):
    a, b = (tuple(c) for c in p.get("colors", [[255, 0, 80], [0, 120, 255]]))
    k = 0.5 + 0.5 * math.sin(2 * math.pi * (X[i] - t * p.get("speed", 0.2)))
    return lerp(a, b, k)


def fx_pulse(i, t, p):
    c = tuple(p.get("colors", [[255, 0, 80]])[0])
    k = 0.5 + 0.5 * math.sin(t * p.get("speed", 2.0))
    return tuple(int(v * k) for v in c)


EFFECTS = {"sweep": fx_sweep, "ripple": fx_ripple, "aurora": fx_aurora, "pulse": fx_pulse}


def lift(c, floor):
    """Raise the black level so the zone 0/11 light bleed stays invisible."""
    return tuple(floor + (255 - floor) * v // 255 for v in c)


# ---------------- reactive (key press effects) ----------------
# physical rows 0-5 (F-row .. ctrl row); x = fraction across the main block (0.82 wide), y = row / 5
ROWS = [
    (0, ["esc", "f1", "f2", "f3", "f4", "f5", "f6", "f7", "f8", "f9", "f10", "f11", "f12", "print screen", "insert", "delete"]),
    (1, ["`", "1", "2", "3", "4", "5", "6", "7", "8", "9", "0", "-", "=", "backspace"]),
    (2, ["tab", "q", "w", "e", "r", "t", "y", "u", "i", "o", "p", "[", "]", "\\"]),
    (3, ["caps lock", "a", "s", "d", "f", "g", "h", "j", "k", "l", ";", "'", "enter"]),
    (4, ["shift", "z", "x", "c", "v", "b", "n", "m", ",", ".", "/", "right shift"]),
    (5, ["ctrl", "windows", "alt", "space", "right alt", "fn", "right ctrl"]),
]
POS_FIX = {"space": (0.40, 1.0), "left": (0.77, 1.0), "down": (0.80, 1.0), "right": (0.83, 1.0),
           "up": (0.80, 0.88), "right shift": (0.72, 0.8)}
NUMPAD = {"num lock": (.975, .1), "/": (.927, .1), "*": (.877, .1), "-": (.927, .3),
          "7": (.877, .3), "8": (.927, .3), "9": (.975, .3), "+": (.877, .2),
          "4": (.877, .5), "5": (.927, .5), "6": (.975, .5), "1": (.877, .7), "2": (.927, .7),
          "3": (.975, .7), "0": (.90, .9), ".": (.975, .9), "enter": (.975, .8)}
NAME_FIX = {"left windows": "windows", "right windows": "windows", "alt gr": "right alt", "left shift": "shift",
            "left ctrl": "ctrl", "left alt": "alt", "caps": "caps lock"}
ZY = [0.2] * 11 + [0.8] * 13            # zone centre heights in the same 0-1 units
KEY_OVERRIDES = {}                      # key name -> zone number, optional keymap.json
if (HERE / "keymap.json").exists():
    KEY_OVERRIDES.update(json.loads((HERE / "keymap.json").read_text(encoding="utf-8")))


def key_pos(name, keypad=False):
    """(x, y) of a key, 0-1 across the keyboard, or None. Continuous, not snapped to a zone."""
    name = NAME_FIX.get(name.lower(), name.lower())
    if name in KEY_OVERRIDES:
        z = KEY_OVERRIDES[name]
        return X[z], ZY[z]
    if keypad and name in NUMPAD:
        return NUMPAD[name]
    if name in POS_FIX:
        return POS_FIX[name]
    for r, row in ROWS:
        if name in row:
            return (row.index(name) + 0.5) / len(row) * 0.82, r / 5
    return None


def key_zone(name, keypad=False):
    pos = key_pos(name, keypad)
    if pos is None:
        return None
    return min(range(N), key=lambda z: math.hypot(X[z] - pos[0], ZY[z] - pos[1]))


class Reactive:
    """Global key hook. style: glow | shockwave | bigbang | heat.
    Uses the key's real position, so neighbouring keys in one zone still look different."""

    def __init__(self, p):
        self.p, self.hits, self.lock, self.n = p, [], threading.Lock(), 0
        self.style = p.get("style", "glow")

    def start(self):
        import keyboard
        self.kbd = keyboard
        self.handle = keyboard.hook(self.on_key)

    def stop(self):
        self.kbd.unhook(self.handle)

    def on_key(self, ev):
        if ev.event_type != "down" or not ev.name:
            return
        pos = key_pos(ev.name, getattr(ev, "is_keypad", False))
        if pos is None:
            return
        c = self.p.get("colors", "rainbow")
        if c == "rainbow":
            spec = ("h", (self.n * 0.07) % 1)
            self.n += 1
        else:
            spec = ("c", tuple(c[0]))
        with self.lock:
            self.hits.append((pos[0], pos[1], time.time(), spec))

    def frame(self):
        p, st = self.p, self.style
        base = tuple(p.get("base", [0, 0, 0]))
        decay, radius = p.get("decay", 3.0 if st == "heat" else 0.7), p.get("radius", 0.22)
        speed, width, life = p.get("speed", 1.6), p.get("width", 0.3), p.get("life", 1.1)
        spread, flash = p.get("spread", 0.8), p.get("flash", 0.3 if st == "bigbang" else 0.0)
        horizon = life + 0.1 if st in ("shockwave", "bigbang") else decay * 5
        now = time.time()
        with self.lock:
            self.hits = [h for h in self.hits if now - h[2] < horizon]
            hits = list(self.hits)
        out = []
        for i in range(N):
            c = base
            for hx, hy, th, (kind, v) in hits:
                age = now - th
                d = math.hypot(X[i] - hx, (ZY[i] - hy) * 0.6)
                col = v if kind == "c" else hsv(v + (d * spread if st in ("shockwave", "bigbang") else 0))
                if st in ("shockwave", "bigbang"):
                    ring = max(0.0, 1 - abs(d - age * speed) / width) * max(0.0, 1 - age / life)
                    core = max(0.0, 1 - d / 0.18) * math.exp(-age * 10)
                    parts = [(ring, col), (min(1.0, core + flash * math.exp(-age * 8)), (255, 255, 255))]
                elif st == "heat":
                    parts = [(0.45 * max(0.0, 1 - d / radius) * math.exp(-age / decay), col)]
                else:
                    parts = [(max(0.0, 1 - d / radius) * math.exp(-age / decay), col)]
                for k, cc in parts:
                    if k < 0.004:
                        continue
                    k = min(1.0, k)
                    v2 = tuple(int(base[j] + (cc[j] - base[j]) * k) for j in range(3))
                    if st == "heat":
                        c = tuple(min(255, c[j] + v2[j] - base[j]) for j in range(3))
                    else:
                        c = tuple(max(c[j], v2[j]) for j in range(3))
            out.append(c)
        return out


# ---------------- engine ----------------
class Engine:
    def __init__(self, kb):
        self.kb, self.stop, self.thread = kb, threading.Event(), None

    def halt(self):
        self.stop.set()
        if self.thread:
            self.thread.join(timeout=2)
        self.thread = None

    def apply(self, preset):
        self.halt()
        if preset["type"] == "hardware":
            self.kb.hardware(preset)
        else:
            self.stop = threading.Event()
            self.thread = threading.Thread(target=self._run, args=(preset, self.stop), daemon=True)
            self.thread.start()

    def _run(self, p, stop):
        dt, floor = 1 / p.get("fps", 25), p.get("floor", 0)
        t0, last, rx = time.time(), None, None
        if p["effect"] == "reactive":
            rx = Reactive(p)
            rx.start()
            frame = rx.frame
        else:
            fn = EFFECTS[p["effect"]]
            frame = lambda: [fn(i, time.time() - t0, p) for i in range(N)]
        try:
            while not stop.is_set():
                tf = time.time()
                try:
                    colors = [lift(c, floor) for c in frame()]
                    if colors != last:                # idle = no USB traffic
                        self.kb.set_zones(colors)
                        last = colors
                except OSError:                       # sleep/wake or device reset: reopen
                    last = None
                    stop.wait(1)
                    try:
                        self.kb.close()
                        self.kb.open()
                    except OSError:
                        pass
                stop.wait(max(0.0, dt - (time.time() - tf)))
        finally:
            if rx:
                rx.stop()


# ---------------- app ----------------
def load_presets():
    return json.loads(PRESETS_FILE.read_text(encoding="utf-8"))


def remember(name):
    LAST_FILE.write_text(name, encoding="utf-8")


def tray(eng, presets):
    import pystray
    from PIL import Image, ImageDraw

    names = list(presets)
    state = {"i": 0}

    def use(name):
        state["i"] = names.index(name)
        eng.apply(presets[name])
        remember(name)

    def cycle():
        use(names[(state["i"] + 1) % len(names)])

    try:
        import keyboard
        keyboard.add_hotkey(HOTKEY, cycle)
    except Exception:
        print("hotkey not available (pip install keyboard, may need admin)")

    img = Image.new("RGB", (64, 64), (18, 18, 24))
    ImageDraw.Draw(img).rectangle((10, 10, 54, 54), fill=(255, 0, 80))

    def item(n):
        return pystray.MenuItem(n, lambda icon, it: use(n))

    def quit_(icon, it):
        eng.halt()
        icon.stop()

    icon = pystray.Icon("mystic", img, "Mystic",
                        pystray.Menu(*[item(n) for n in names], pystray.MenuItem("Quit", quit_)))
    if LAST_FILE.exists() and LAST_FILE.read_text(encoding="utf-8") in presets:
        use(LAST_FILE.read_text(encoding="utf-8"))
    icon.run()


def main():
    presets = load_presets()
    arg = sys.argv[1] if len(sys.argv) > 1 else "tray"
    if arg == "list":
        print("\n".join(presets))
        return
    if arg == "keys":
        import keyboard
        print("press keys (Ctrl+C to quit): key -> zone")
        keyboard.hook(lambda e: e.event_type == "down" and print(e.name, "->", key_zone(e.name, getattr(e, "is_keypad", False))))
        try:
            keyboard.wait()
        except KeyboardInterrupt:
            pass
        return
    kb = Keyboard()
    eng = Engine(kb)
    try:
        if arg == "tray":
            tray(eng, presets)
        else:
            eng.apply(presets[arg])
            remember(arg)
            while eng.thread:
                time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        eng.halt()
        kb.close()


if __name__ == "__main__":
    main()
