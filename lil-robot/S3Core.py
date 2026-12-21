# Robot pet body for M5Stack CoreS3 (UIFlow 2)
# - Face on the touchscreen. Rub it to pet it (keep rubbing = love + purring).
#   Tap = boop (happy), poke an eye = grumpy wink.
# - Pick it up + turn it upside down = scared. Rub it soon, or it gets sad and its heart breaks.
# - Shake = dizzy (again soon = angry), spinning on the spot too long = dizzy, bumps = surprised.
# - No touching / driving / moving for 10 s = sleepy, 5 s later = asleep.
# - Food: drag the cookie (bottom-right) to its mouth, or press B on the remote.
#   It needs food every 2 minutes; hungry, sad or scared drains health faster.
#   At 0% health it dies (X eyes, flat line). Rub the screen for 5 s to bring it back.
# - Mini OLED on Port A (red): beating heart, bpm, health (H) and food (F) meters.
# - Wheels: two Servo Kit 360 on Port B (left wheel) and Port C (right wheel),
#   driven by the StickC remote (pet_remote_stickc.py) over ESP-NOW.
import M5
from M5 import *
from machine import Pin, SoftI2C, PWM
from array import array
import framebuf, time, random, math, struct, network, espnow

# ================= Tuning =================
PASSPHRASE = "secret"         # your encrypt_credentials.py passphrase (never commit it to GitHub!)
CREDENTIALS_PATH = "/flash/.credentials.sys"
WIFI_TIMEOUT_MS = 15000  # give up on the hotspot after this long
WHEEL_TEST = False       # True = at startup: left wheel forward 1 s, then right wheel forward 1 s
LEFT_PINS = (8, 9)       # Port B (black). Both pins get the signal, so either cable wire works
RIGHT_PINS = (17, 18)    # Port C (blue)
FLIP_LEFT = 1            # change to -1 if the left wheel spins backwards
FLIP_RIGHT = -1          # -1 because the right servo is mounted mirrored
MAX_SPEED = 0.8          # 0..1 top speed
TURN_SPEED = 0.6         # 0..1 how hard it turns
STOP_US = 1500           # servo "stop" pulse width
RANGE_US = 500           # pulse change for full speed

SLEEPY_AFTER_MS = 10000  # nothing happening this long -> sleepy
FALL_ASLEEP_MS = 5000    # sleepy this long -> asleep
RUB_LEVEL = 60           # lower = gentler rubbing counts as petting
LOVE_AFTER_MS = 3000     # keep rubbing this long = love (heart eyes + purring)
HAPPY_MS = 2500          # how long happy lasts after petting / a boop / a treat
PET_WINDOW_MS = 6000     # after a scare, rub it within this time or it turns sad
SHAKE_LEVEL = 4.0        # lower = easier to make it dizzy
TAP_LEVEL = 1.0          # bump strength (in g) that surprises it
MOVE_LEVEL = 0.08        # movement that counts as activity
SPIN_DIZZY_MS = 2500     # spinning on the spot this long = dizzy
VOLUME = 50              # speaker 0..255 (lower = quieter)
USE_MIC = True           # loud sounds (claps) wake it up / surprise it
MIC_LOUD = 10000         # loudness that counts as a clap; watch "mic peak" in the terminal
POKES_TO_ANGRY = 4       # eye pokes (within 10 s) before it gets angry
FEED_EVERY_MS = 120000   # needs food this often (2 min), then it gets hungry
HUNGRY_DRAIN_MS = 2000   # while hungry, health drops 1 point this often
GROWL_EVERY_MS = 15000   # tummy growl while hungry
SAD_DRAIN_MS = 4000      # while sad, health drops 1 extra point this often
SCARED_DRAIN_MS = 1000   # while scared, health drops 1 extra point this often
REVIVE_RUB_MS = 5000     # after it dies: rub the screen this long to bring it back
REVIVE_HEALTH = 30       # health it comes back with
BRIGHT = 120             # screen brightness 0..255 (dims while asleep)
LINK_TIMEOUT_MS = 400    # no message from the remote this long = wheels stop

# ================= Colors / per-emotion settings =================
BLACK = 0x000000
PINK = 0xFF5A9E
TEAR = 0x4FC3FF
EYE_COLOR = {"normal": 0xFFFFFF, "happy": 0xFFE066, "love": PINK, "angry": 0xFF3B3B,
             "sad": 0x5A8CFF, "scared": 0xFFFFFF, "surprised": 0xFFFFFF,
             "dizzy": 0xC080FF, "sleepy": 0xBBBBDD, "sleep": 0x8888AA,
             "hungry": 0xFFB347, "eating": 0xFFE066, "dead": 0x777777}
BPM = {"normal": 70, "happy": 90, "love": 100, "angry": 140, "sad": 55, "scared": 160,
       "surprised": 130, "dizzy": 120, "sleepy": 60, "sleep": 50, "hungry": 80, "eating": 95,
       "dead": 0}
ANIM_MS = {"dizzy": 60, "scared": 80, "sad": 60, "sleep": 120, "eating": 150}   # frame time of moving faces

SND = {
    "chirp":  [(1800, 40), (2400, 40), (3000, 60)],
    "pet":    [(1500, 70), (2000, 70), (2500, 70), (3000, 120)],
    "purr":   [(160, 60), (0, 30), (140, 60), (0, 30), (160, 60), (0, 250)],
    "boing":  [(300 + i * 220, 30) for i in range(8)] + [(1840 - i * 220, 30) for i in range(8)],
    "dizzy":  [(900, 70), (650, 70), (900, 70), (600, 70), (800, 70), (450, 150)],
    "angry":  [(220, 120), (0, 40), (200, 120), (0, 40), (180, 200)],
    "hey":    [(1600, 90), (0, 40), (1100, 200)],
    "scared": [(2600, 80), (0, 50), (2600, 80), (0, 50), (2600, 80), (0, 50), (3000, 120)],
    "sad":    [(700, 220), (620, 220), (540, 260), (440, 450)],
    "crack":  [(180, 40), (0, 30), (140, 80)],
    "yawn":   [(1100 - i * 40, 40) for i in range(20)],
    "wake":   [(600, 60), (900, 60), (1300, 90)],
    "heal":   [(1000, 60), (1300, 60), (1600, 60), (2000, 60), (2600, 150)],
    "wink":   [(2200, 40), (2800, 40)],
    "chomp":  [(700, 50), (0, 110), (700, 50), (0, 110), (900, 50), (0, 90), (1500, 60), (2000, 90)],
    "growl":  [(330, 120), (0, 40), (280, 120), (0, 40), (240, 220)],
    "die":    [(600, 250), (450, 250), (300, 500), (0, 400), (1000, 1500)],
}

# ================= Mini OLED driver =================
class MiniOLED:
    W, H = 72, 40
    X_OFF = 28

    def __init__(self, i2c, addr=0x3C):
        self.i2c, self.addr = i2c, addr
        self.buf = bytearray(self.W * self.H // 8)
        self.fb = framebuf.FrameBuffer(self.buf, self.W, self.H, framebuf.MONO_VLSB)
        for c in (0xAE, 0xD5, 0x80, 0xA8, 0x27, 0xD3, 0x00, 0x40, 0x8D, 0x14,
                  0x20, 0x00, 0xA1, 0xC8, 0xDA, 0x12, 0x81, 0xCF, 0xD9, 0xF1,
                  0xDB, 0x40, 0xAD, 0x30, 0xA4, 0xA6, 0xAF):
            self.cmd(c)

    def cmd(self, c):
        self.i2c.writeto(self.addr, bytes((0x00, c)))

    def show(self):
        for c in (0x21, self.X_OFF, self.X_OFF + self.W - 1, 0x22, 0, self.H // 8 - 1):
            self.cmd(c)
        self.i2c.writeto(self.addr, b'\x40' + self.buf)

# ================= Speaker (non-blocking note queue) =================
# The CoreS3 speaker and microphone share the same audio bus, so only one can be on.
# The mic listens whenever no sound is playing; playing a sound switches to the speaker.
class Sound:
    def __init__(self):
        self.q = []
        self.until = time.ticks_ms()
        self.spk_on = False
        self.mic_on = False
        self.speaker_on()

    def speaker_on(self):
        if self.mic_on:
            try:
                Mic.end()
            except Exception:
                pass
            self.mic_on = False
        if not self.spk_on:
            try:
                Speaker.begin()
                Speaker.setVolume(VOLUME)
            except Exception as e:
                print("Speaker:", e)
            self.spk_on = True

    def mic_start(self):
        """Switch to listening. Returns True if the mic is recording."""
        if self.spk_on:
            try:
                Speaker.end()
            except Exception:
                pass
            self.spk_on = False
        Mic.begin()
        Mic.record(mic_buf, 8000, False)
        self.mic_on = True
        return True

    def quiet(self, now):
        """True once nothing has played for a moment (so the mic doesn't hear us)."""
        return not self.q and time.ticks_diff(now, self.until) > 300

    def play(self, notes):
        was_off = not self.spk_on
        self.speaker_on()
        # right after switching from the mic, give the speaker a moment to start
        self.q = ([(0, 60)] if was_off else []) + list(notes)
        self.until = time.ticks_ms()

    def busy(self):
        return bool(self.q) or time.ticks_diff(self.until, time.ticks_ms()) > 0

    def update(self, now):
        if time.ticks_diff(now, self.until) < 0 or not self.q:
            return
        f, ms = self.q.pop(0)
        if f > 0:
            try:
                Speaker.tone(int(f), ms)
            except Exception:
                pass
        self.until = time.ticks_add(now, ms)

# ================= Wheels (continuous servos) =================
def servo_pwm(p):
    # Start a 50 Hz servo signal on pin p, already "stopped" (1500 us).
    # Tries a few ways, because PWM details differ between firmware versions.
    duty = int(STOP_US * 65535 // 20000)
    errs = []
    for make in (lambda: PWM(Pin(p, Pin.OUT), freq=50, duty_u16=duty),
                 lambda: PWM(Pin(p, Pin.OUT), freq=50),
                 lambda: PWM(Pin(p, Pin.OUT))):
        try:
            pw = make()
            pw.freq(50)
            pw.duty_u16(duty)
            return pw
        except Exception as e:
            errs.append(str(e))
    raise OSError(" / ".join(errs))

def servo_us(pw, us):
    # Send a pulse of `us` microseconds every 20 ms.
    pw.duty_u16(int(us * 65535 // 20000))

class Wheels:
    def __init__(self):
        self.pwms = ([], [])
        for side, pins in enumerate((LEFT_PINS, RIGHT_PINS)):
            for p in pins:
                try:
                    self.pwms[side].append(servo_pwm(p))
                except Exception as e:
                    print("Wheel pin", p, "failed:", e)
        self.cur = [0.0, 0.0]
        print("Wheels: left pins", LEFT_PINS, "right pins", RIGHT_PINS,
              "-", len(self.pwms[0]) + len(self.pwms[1]), "of 4 PWM outputs ready")

    def out(self, side, v):
        # v = -1..1 for one wheel; near 0 sends the 1500 us "stop" pulse
        us = STOP_US if abs(v) < 0.03 else STOP_US + v * RANGE_US
        for p in self.pwms[side]:
            servo_us(p, us)

    def drive(self, left, right):
        target = (left * FLIP_LEFT, right * FLIP_RIGHT)
        for i in (0, 1):
            self.cur[i] += (target[i] - self.cur[i]) * 0.35      # smooth start / stop
            if target[i] == 0 and abs(self.cur[i]) < 0.05:
                self.cur[i] = 0.0
            self.out(i, self.cur[i])

    def stop(self):
        self.cur = [0.0, 0.0]
        self.out(0, 0)
        self.out(1, 0)

# ================= Setup =================
M5.begin()
try:
    Power.setExtOutput(True)          # 5V on the Grove ports (servos + OLED)
except Exception as e:
    print("5V out:", e)
SW, SH = Display.width(), Display.height()   # 320 x 240
try:
    Display.setBrightness(BRIGHT)
except Exception:
    pass

def make_canvas():
    tries = (
        lambda: Display.newCanvas(SW, SH, 16, True),
        lambda: Display.newCanvas(w=SW, h=SH, bpp=16, psram=True),
        lambda: Display.newCanvas(SW, SH, 16, False),
        lambda: Display.newCanvas(SW, SH),
    )
    for i, make in enumerate(tries):
        try:
            c = make()
            if c is not None:
                print("Canvas OK (option %d)" % i)
                return c
        except Exception as e:
            print("Canvas option %d failed: %s" % (i, e))
    return None

g = make_canvas()                     # whole face drawn off-screen, then pushed = no flicker
USE_CANVAS = g is not None
if not USE_CANVAS:
    print("No canvas: drawing directly (will flicker)")
    g = Display

oled = None
try:
    oled = MiniOLED(SoftI2C(scl=Pin(1), sda=Pin(2), freq=400000))   # Port A
    fb = oled.fb
except Exception as e:
    print("Mini OLED not found on Port A:", e)

wheels = Wheels()
mic_buf = bytearray(512)
mic_ok = USE_MIC
sound = Sound()

def mic_level():
    """Peak-to-peak loudness of the last recording, or None if still recording."""
    if Mic.isRecording():
        return None
    lo, hi = 32767, -32768
    b = mic_buf
    for i in range(0, len(b) - 1, 8):
        v = b[i] | (b[i + 1] << 8)
        if v > 32767:
            v -= 65536
        if v < lo:
            lo = v
        if v > hi:
            hi = v
    Mic.record(mic_buf, 8000, False)
    return hi - lo

# ================= Wi-Fi (phone hotspot) =================
# Reads /flash/.credentials.sys made by encrypt_credentials.py (PRG455 lab8):
# SSID on line 1, password on line 2, XORed with the repeated passphrase.
def xor_cipher(data, passphrase):
    """Same as lab8: XOR every byte with the passphrase, repeated. Works both ways."""
    key = passphrase.encode("utf-8")
    if not key:
        raise ValueError("PASSPHRASE is empty - add it near the top of the code")
    n = len(key)
    out = bytearray(len(data))
    for i in range(len(data)):
        out[i] = data[i] ^ key[i % n]
    return bytes(out)

def read_credentials():
    with open(CREDENTIALS_PATH, "rb") as f:
        data = f.read()
    try:
        text = xor_cipher(data, PASSPHRASE).decode("utf-8")
    except UnicodeError:
        raise ValueError("wrong passphrase")
    for c in text:
        if c not in "\r\n\t" and (ord(c) < 32 or ord(c) == 127):
            raise ValueError("wrong passphrase")
    lines = text.replace("\r", "").split("\n")
    if len(lines) < 2 or not lines[0]:
        raise ValueError("needs the name on line 1 and password on line 2")
    return lines[0], lines[1]

def wifi_msg(text, color=0xFFFFFF):
    print(text)                       # never prints the network name or password
    Display.fillScreen(0x000000)
    Display.setTextColor(color, 0x000000)
    Display.setCursor(4, 110)
    Display.print(text)

def connect_wifi(sta):
    """Connect to the phone hotspot. Returns True when connected."""
    if sta.isconnected():
        return True
    try:
        ssid, pw = read_credentials()
    except OSError:
        wifi_msg("No Wi-Fi file, skipping", 0xFFAA00)
        time.sleep_ms(1500)
        return False
    except ValueError as e:
        wifi_msg("Wi-Fi file: %s" % e, 0xFF3B3B)
        time.sleep_ms(2500)
        return False
    wifi_msg("Connecting to Wi-Fi...")
    try:
        sta.disconnect()              # stop any old connection attempt first
    except Exception:
        pass
    sta.connect(ssid, pw)
    t0 = time.ticks_ms()
    while not sta.isconnected():
        if time.ticks_diff(time.ticks_ms(), t0) > WIFI_TIMEOUT_MS:
            wifi_msg("Wi-Fi failed. Hotspot on?", 0xFFAA00)
            time.sleep_ms(2000)
            return False
        time.sleep_ms(200)
    try:
        c = sta.config('channel')
    except Exception:
        c = 0
    wifi_msg("Wi-Fi OK, channel %d" % c, 0x00DD55)
    time.sleep_ms(1000)
    return True

# ESP-NOW (talks to the StickC remote; no router needed)
BCAST = b'\xff' * 6
sta = network.WLAN(network.STA_IF)
sta.active(True)
if not connect_wifi(sta):
    sta.disconnect()            # no hotspot: stop retries so the channel stays put
try:
    sta.config(pm=sta.PM_NONE)        # no Wi-Fi power saving, or it misses remote messages
except Exception:
    pass
en = espnow.ESPNow()
en.active(True)
try:
    en.add_peer(BCAST)
except OSError:
    pass

def get_channel():
    try:
        return sta.config('channel')
    except Exception:
        return 0

ch = get_channel()
print("ESP-NOW ready on channel", ch, "(Wi-Fi connected)" if sta.isconnected() else "")

def hop():
    """Not on Wi-Fi: try the next channel until the remote finds us."""
    global ch
    if sta.isconnected():
        return
    ch = ch % 13 + 1
    try:
        sta.config(channel=ch)
    except Exception as e:
        print("Channel change failed:", e)

# ================= OLED heart =================
HEART_CX = 21

def draw_heart(f, cx, cy, r):
    f.ellipse(cx - r, cy, r, r, 1, True)
    f.ellipse(cx + r, cy, r, r, 1, True)
    f.poly(0, 0, array('h', [cx - 2 * r, cy + 1, cx + 2 * r, cy + 1, cx, cy + 2 * r + 1]), 1, True)

def make_half(left):
    """One half of a broken heart, with a zigzag crack edge."""
    w, h = 48, 40
    buf = bytearray(w * h // 8)
    f = framebuf.FrameBuffer(buf, w, h, framebuf.MONO_VLSB)
    draw_heart(f, 24, 20 - 9 // 2 - 1, 9)
    for y in range(h):
        xb = 24 + (2 if (y // 3) % 2 else -1)
        if left:
            f.fill_rect(xb, y, w - xb, 1, 0)
        else:
            f.fill_rect(0, y, xb + 1, 1, 0)
    return f

HALF_L = make_half(True)
HALF_R = make_half(False)

def beat_scale(phase):
    """'lub-dub' heartbeat: big pulse, short rest, smaller pulse."""
    if phase < 90:
        return 1.25
    if phase < 160:
        return 1.0
    if phase < 230:
        return 1.12
    return 1.0

# ================= Face drawing =================
MX = SW // 2
EYE_DX = 72
EYE_X = (MX - EYE_DX, MX + EYE_DX)
EYE_Y = 92
MY = 192                              # mouth center (no nose)
RX0, RY0 = 44, 56
MOVE_X, MOVE_Y = 26, 18

def clamp(v, lo, hi):
    return lo if v < lo else hi if v > hi else v

def heart_shape(x, y, s, c):
    """Heart centered on (x, y), about 4*s wide."""
    y -= (3 * s) // 4
    g.fillCircle(x - s, y, s, c)
    g.fillCircle(x + s, y, s, c)
    g.fillTriangle(x - 2 * s, y + s // 3, x + 2 * s, y + s // 3, x, y + 2 * s + s // 2, c)

def drop(x, y, c):
    g.fillCircle(x, y, 6, c)
    g.fillTriangle(x - 6, y - 2, x + 6, y - 2, x, y - 15, c)

def draw_z(x, y, s, c):
    for d in (0, 1):
        g.drawLine(x, y + d, x + s, y + d, c)
        g.drawLine(x + s, y + d, x, y + s + d, c)
        g.drawLine(x, y + s + d, x + s, y + s + d, c)

def draw_zzz(now):
    t = (now % 2400) / 2400.0
    for i in range(3):
        k = (t + i / 3.0) % 1.0
        draw_z(EYE_X[1] + 40 + int(k * 30), 60 - int(k * 45), 8 + int(k * 12), 0x9999FF)

def draw_spiral(cx, cy, spin, c):
    px, py = cx, cy
    a = 0.0
    while a < 4 * math.pi:
        r = 3.3 * a
        x = cx + int(r * math.cos(a + spin))
        y = cy + int(r * math.sin(a + spin))
        for d in (0, 1, 2):
            g.drawLine(px + d, py, x + d, y, c)
        px, py = x, y
        a += 0.35

def draw_eyes(emo, now, ox, oy, blink, lid, beat):
    c = EYE_COLOR[emo]
    if emo == "dead":                      # X X eyes
        for ex in EYE_X:
            for d in range(-3, 4):
                g.drawLine(ex - 26 + d, EYE_Y - 26, ex + 26 + d, EYE_Y + 26, c)
                g.drawLine(ex + 26 + d, EYE_Y - 26, ex - 26 + d, EYE_Y + 26, c)
        return
    if emo == "dizzy":
        for ex in EYE_X:
            draw_spiral(ex, EYE_Y, now / 120.0, c)
        return
    if emo == "sleep":
        for ex in EYE_X:
            g.fillEllipse(ex, EYE_Y + 14, 40, 14, c)
            g.fillEllipse(ex, EYE_Y + 6, 46, 14, BLACK)
        draw_zzz(now)
        return
    if emo == "love":
        s = int(22 * beat)
        for side in (0, 1):
            if blink[side] > 0.3:
                heart_shape(EYE_X[side] + ox, EYE_Y + oy, s, c)
            else:
                g.fillRect(EYE_X[side] + ox - 40, EYE_Y + oy - 3, 80, 6, c)
        return

    flat = 1 - 0.2 * abs(oy) / MOVE_Y
    size, jx, jy = 1.0, 0, 0
    if emo == "surprised":
        size = 1.15
    elif emo == "scared":
        size = 0.75
        k = now // 80                     # trembling, a few steps per second
        jx, jy = (k * 7) % 5 - 2, (k * 3) % 5 - 2
    rx = max(4, int(RX0 * size))
    for side in (0, 1):
        ry = max(3, int(RY0 * size * flat * blink[side]))
        cx = EYE_X[side] + ox + jx
        cy = EYE_Y + oy + jy
        top = cy - ry - 1
        g.fillEllipse(cx, cy, rx, ry, c)
        if emo in ("happy", "eating"):
            g.fillEllipse(cx, cy + ry, rx + 6, ry, BLACK)
        elif emo in ("angry", "sad"):
            low_right = (side == 0) == (emo == "angry")
            lx = cx + rx + 3 if low_right else cx - rx - 3
            g.fillTriangle(cx - rx - 3, top, cx + rx + 3, top, lx, cy - ry // 3, BLACK)
        elif emo == "scared":
            g.fillCircle(cx, cy, max(3, rx // 3), BLACK)        # tiny pupils
        if lid > 0:
            g.fillRect(cx - rx - 3, top, 2 * rx + 6, int(2 * ry * lid) + 1, BLACK)

    if emo == "sad":                       # falling tear next to the left eye
        t = (now % 1500) / 1500.0
        drop(EYE_X[0] + ox - RX0 + 6, EYE_Y + oy + 20 + int(t * 40), TEAR)
    elif emo == "scared":                  # sweat drop
        drop(EYE_X[1] + RX0 + 8, EYE_Y - 40, TEAR)

def zigzag(cy, c):
    for i in range(6):
        x0 = MX - 36 + i * 12
        y0 = cy + (6 if i % 2 == 0 else -5)
        y1 = cy + (-5 if i % 2 == 0 else 6)
        for d in range(4):
            g.drawLine(x0, y0 + d, x0 + 12, y1 + d, c)

def draw_mouth(emo):
    c = EYE_COLOR[emo]
    y = MY
    if emo == "normal":
        g.fillEllipse(MX, y, 32, 16, c)
        g.fillEllipse(MX, y - 9, 38, 16, BLACK)
    elif emo in ("happy", "love"):
        g.fillEllipse(MX, y - 6, 38, 30, c)
        g.fillRect(MX - 44, y - 40, 88, 34, BLACK)
        g.fillEllipse(MX, y + 14, 14, 8, 0xFF8FB8 if emo == "happy" else 0xFFFFFF)
    elif emo == "sad":
        g.fillEllipse(MX, y + 8, 32, 16, c)
        g.fillEllipse(MX, y + 17, 38, 16, BLACK)
    elif emo == "angry":
        g.fillRect(MX - 32, y, 64, 9, c)
    elif emo == "surprised":
        g.fillEllipse(MX, y, 16, 20, c)
        g.fillEllipse(MX, y, 9, 13, BLACK)
    elif emo in ("scared", "dizzy"):
        zigzag(y, c)
    elif emo == "sleepy":                  # small yawning "o"
        g.fillEllipse(MX, y, 11, 14, c)
        g.fillEllipse(MX, y, 6, 9, BLACK)
    elif emo == "sleep":
        g.fillCircle(MX, y, 8, c)
        g.fillCircle(MX, y, 4, BLACK)
    elif emo == "dead":
        g.fillRect(MX - 30, y, 60, 6, c)
    elif emo == "hungry":                  # open mouth + drool
        g.fillEllipse(MX, y, 22, 16, c)
        g.fillEllipse(MX, y, 16, 10, 0x601818)
        drop(MX + 16, y + 26, TEAR)
    elif emo == "eating":                  # chomp chomp
        if (now_ms() // 150) % 2:
            g.fillEllipse(MX, y, 24, 18, c)
            g.fillEllipse(MX, y, 17, 11, 0x601818)
        else:
            g.fillRect(MX - 26, y - 3, 52, 7, c)

def now_ms():
    return time.ticks_ms()

FOOD_HOME = (SW - 34, SH - 34)            # where the cookie sits on the screen

def draw_food(x, y):
    g.fillCircle(x, y, 16, 0xC8873A)       # cookie
    g.drawCircle(x, y, 16, 0x8A5520)
    for dx, dy in ((-6, -5), (5, -7), (7, 4), (-4, 6), (0, 0)):
        g.fillCircle(x + dx, y + dy, 2, 0x4A2810)   # chocolate chips

label_ok = True

def draw_label(emo, linked):
    global label_ok
    g.fillCircle(SW - 12, 12, 5, 0x00DD55 if linked else 0x333333)   # remote connected?
    if label_ok:
        try:
            g.setTextColor(0x555555, BLACK)
            g.setCursor(6, SH - 14)
            g.print(emo)
        except Exception as e:
            label_ok = False
            print("No text on canvas:", e)

# ================= Calibrate =================
Display.fillScreen(BLACK)
Display.setTextColor(0xFFFFFF, BLACK)
Display.setCursor(110, 110)
Display.print("Hold still...")
time.sleep_ms(800)
sx = sy = sz = 0.0
for _ in range(10):
    a = Imu.getAccel()
    sx += a[0]
    sy += a[1]
    sz += a[2]
    time.sleep_ms(20)
bx, by, bz = sx / 10, sy / 10, sz / 10
bmag = math.sqrt(bx * bx + by * by + bz * bz) or 1.0
G = bmag                      # gravity as this IMU reports it (1.0 if in g, ~9.8 if in m/s^2)
print("Gravity reading:", G)

if WHEEL_TEST:
    for side, name in ((0, "LEFT (Port B)"), (1, "RIGHT (Port C)")):
        Display.fillScreen(BLACK)
        Display.setCursor(40, 110)
        Display.print("Forward: " + name)
        wheels.out(side, 0.5 * (FLIP_LEFT, FLIP_RIGHT)[side])
        time.sleep_ms(1000)
        wheels.stop()
        time.sleep_ms(500)
Display.fillScreen(BLACK)

# ================= State =================
now = time.ticks_ms()
last_loop = now
gx = gy = tx = ty = 0.0
next_look = now
health = 70.0                 # love meter on the OLED, 0..100
temp_emo = None
temp_until = now
last_dizzy = None
upside = False
scare_deadline = None
broken = False
heal_start = None
sleeping = False
drowsy_start = None
last_active = now
shake = 0.0
fx, fy, fz = bx, by, bz
refx, refy, refz = bx, by, bz
# touch / rubbing
rub = 0.0
petting = False
pet_start = now
touch_start = None
touch_moved = 0
lx = ly = 0
touch_xy = None
hearts = []
next_heart_spawn = now
# remote
last_rx = None
drive_f = drive_t = 0.0
last_drive = None
treat_seen = None
spin_ms = 0
next_hop = now
next_status = now
next_drive_log = now
sent_emo = None
# face / heart
blink_i = -1
blink_which = (True, True)
next_blink = time.ticks_add(now, 2000)
BLINK = [1.0, 0.6, 0.25, 0.05, 0.25, 0.6, 1.0]
bpm = 70.0
next_beat = now
beat_start = now
shown_emo = None
poke_count = 0
last_poke = None
mic_skip = 0                  # recordings to ignore right after switching (speaker pop)
mic_peak_log = 0
next_mic_log = now
last_key = None
last_okey = None
dimmed = False
# food / life
last_fed = now
dragging_food = False
food_xy = FOOD_HOME
next_growl = now
dead = False
revive_ms = 0

def due(t):
    return time.ticks_diff(time.ticks_ms(), t) >= 0

def set_temp(emo, ms, snd=None):
    global temp_emo, temp_until
    temp_emo = emo
    temp_until = time.ticks_add(time.ticks_ms(), ms)
    if snd:
        sound.play(SND[snd])

def wake():
    global sleeping, drowsy_start, last_active
    was_asleep = sleeping
    sleeping = False
    drowsy_start = None
    last_active = time.ticks_ms()
    if was_asleep:
        set_temp("surprised", 800, "wake")

def start_pet():
    global broken, heal_start, scare_deadline, temp_emo
    temp_emo = None                           # petting calms it down (ends angry / dizzy)
    if broken:
        heal_start = time.ticks_ms()          # heart halves come back together
        sound.play(SND["heal"])
    else:
        sound.play(SND["pet"])
    broken = False
    scare_deadline = None

def tapped(x, y):
    global blink_i, blink_which, poke_count, last_poke
    t = time.ticks_ms()
    for i in (0, 1):
        if abs(x - EYE_X[i]) < RX0 + 10 and abs(y - EYE_Y) < RY0 + 10:
            blink_i = 0
            blink_which = (i == 0, i == 1)    # wink the poked eye
            if last_poke is None or time.ticks_diff(t, last_poke) > 10000:
                poke_count = 0                # it forgets old pokes after 10 s
            poke_count += 1
            last_poke = t
            if poke_count >= POKES_TO_ANGRY:
                poke_count = 0
                set_temp("angry", 2500, "angry")
            elif poke_count == POKES_TO_ANGRY - 1:
                sound.play(SND["hey"])        # warning: "hey!"
            else:
                sound.play(SND["wink"])
            return
    if broken or scare_deadline is not None:
        sound.play(SND["wink"])
    else:
        set_temp("happy", HAPPY_MS, "chirp")  # boop!

def feed():
    global last_fed, health
    last_fed = time.ticks_ms()
    health = min(100.0, health + 10)
    set_temp("eating", 1500, "chomp")

def die():
    global dead, petting, broken, heal_start, scare_deadline, temp_emo
    global sleeping, drowsy_start, revive_ms, dragging_food, food_xy, upside
    dead = True
    upside = False
    petting = False
    broken = False
    heal_start = None
    scare_deadline = None
    temp_emo = None
    sleeping = False
    drowsy_start = None
    revive_ms = 0
    dragging_food = False
    food_xy = FOOD_HOME
    wheels.stop()
    sound.play(SND["die"])
    print("The pet died. Rub its screen for %d s to bring it back." % (REVIVE_RUB_MS // 1000))

def revive():
    global dead, health, last_fed, revive_ms, rub
    dead = False
    health = float(REVIVE_HEALTH)
    last_fed = time.ticks_ms()                # comes back not hungry
    revive_ms = 0
    rub = 0.0
    set_temp("surprised", 1500, "heal")
    print("The pet is alive again!")

# ================= Main loop =================
while True:
    M5.update()
    now = time.ticks_ms()
    dt = min(200, time.ticks_diff(now, last_loop))
    last_loop = now
    sound.update(now)

    # ---- Remote (ESP-NOW) ----
    got_treat = False
    for _ in range(20):
        try:
            host, msg = en.recv(0)
        except Exception:
            msg = None
        if not msg:
            break
        if len(msg) == 5 and msg[:2] == b"RP":
            f, t, tr = struct.unpack("bbB", msg[2:])
            last_rx = now
            drive_f, drive_t = f / 100.0, t / 100.0
            if treat_seen is not None and tr != treat_seen:
                got_treat = True
            treat_seen = tr
    linked = last_rx is not None and time.ticks_diff(now, last_rx) < 1500
    if dead or last_rx is None or time.ticks_diff(now, last_rx) > LINK_TIMEOUT_MS:
        drive_f = drive_t = 0.0               # lost the remote (or dead) -> stop
    if not linked and due(next_hop):
        hop()
        next_hop = time.ticks_add(now, 3500)
    driving = abs(drive_f) > 0.05 or abs(drive_t) > 0.05
    if driving and due(next_drive_log):       # shows the remote's commands arrive
        print("drive fwd %.2f turn %.2f -> wheels L %.2f R %.2f" %
              (drive_f, drive_t, wheels.cur[0], wheels.cur[1]))
        next_drive_log = time.ticks_add(now, 500)
    if driving:
        last_drive = now
        wake()
    recently_driving = last_drive is not None and time.ticks_diff(now, last_drive) < 600

    # ---- Motion ----
    ax, ay, az = Imu.getAccel()
    mag = math.sqrt(ax * ax + ay * ay + az * az)
    dev = abs(mag - G) / G                    # 0 when still, in g, whatever units the IMU uses
    touching = touch_start is not None
    if touching:
        dev = 0.0                             # rubbing wobbles it; that's not a shake
    shake = shake * 0.85 + dev
    fx += (ax - fx) * 0.2
    fy += (ay - fy) * 0.2
    fz += (az - fz) * 0.2
    if (abs(fx - refx) + abs(fy - refy) + abs(fz - refz)) / G > MOVE_LEVEL or dev > 0.3:
        refx, refy, refz = fx, fy, fz
        if not recently_driving:
            wake()

    dot = (ax * bx + ay * by + az * bz) / (max(mag, 0.05) * bmag)
    if not dead and not upside and dot < -0.4:
        upside = True
        wake()
        scare_deadline = None
        health = max(0.0, health - 10)
        sound.play(SND["scared"])
    elif upside and dot > -0.1:
        upside = False
        scare_deadline = time.ticks_add(now, PET_WINDOW_MS)

    temp_active = temp_emo is not None and time.ticks_diff(temp_until, now) > 0
    if dead:
        shake = 0.0
    elif not upside:
        if recently_driving:
            shake = 0.0                       # driving rattles; only big bumps count
            if dev > TAP_LEVEL * 1.8 and not temp_active:
                set_temp("surprised", 900, "boing")
        elif shake > SHAKE_LEVEL:
            shake = 0.0
            if not (temp_active and temp_emo in ("dizzy", "angry")):
                if last_dizzy is not None and time.ticks_diff(now, last_dizzy) < 10000:
                    set_temp("angry", 4000, "angry")
                else:
                    set_temp("dizzy", 3000, "dizzy")
                health = max(0.0, health - 5)
                last_dizzy = now
        elif dev > TAP_LEVEL and not temp_active:
            set_temp("surprised", 900, "boing")

    # ---- Wheels ----
    if upside or dead:
        wheels.stop()
    else:
        l = clamp(drive_f * MAX_SPEED + drive_t * TURN_SPEED, -1.0, 1.0)
        r = clamp(drive_f * MAX_SPEED - drive_t * TURN_SPEED, -1.0, 1.0)
        wheels.drive(l, r)
    if abs(drive_t) > 0.6 and abs(drive_f) < 0.3:
        spin_ms += dt
        if spin_ms > SPIN_DIZZY_MS:
            spin_ms = 0
            set_temp("dizzy", 3000, "dizzy")
    else:
        spin_ms = 0
    if got_treat and not dead:                # button B on the remote = food
        wake()
        feed()

    # ---- Touch: rubbing = petting, tap = boop, drag the cookie to the mouth = food ----
    n = 0
    try:
        n = Touch.getCount()
    except Exception:
        pass
    if n > 0:
        x, y = Touch.getX(), Touch.getY()
        wake()
        if touch_start is None:
            touch_start = now
            touch_moved = 0
            dragging_food = (not dead and abs(x - FOOD_HOME[0]) < 32
                             and abs(y - FOOD_HOME[1]) < 32)
        else:
            d = abs(x - lx) + abs(y - ly)
            if d < 100:                       # ignore jumps
                if not dragging_food:
                    rub += d
                touch_moved += d
        lx, ly = x, y
        touch_xy = (x, y)
        if dragging_food:
            food_xy = (x, y)
    else:
        if touch_start is not None:
            if dragging_food:
                if abs(lx - MX) < 60 and abs(ly - MY) < 50:
                    feed()                    # dropped on the mouth: yum
                dragging_food = False
                food_xy = FOOD_HOME           # cookie goes back to its corner
            elif (not dead and time.ticks_diff(now, touch_start) < 350
                  and touch_moved < 20):
                tapped(lx, ly)
            touch_start = None
        touch_xy = None
    rub *= 0.5 ** (dt / 300.0)                # rubbing energy fades quickly
    if dead:                                  # rub for a while to bring it back
        if rub > RUB_LEVEL:
            revive_ms += dt
        else:
            revive_ms = max(0, revive_ms - dt)
        if revive_ms >= REVIVE_RUB_MS:
            revive()
    elif not petting and rub > RUB_LEVEL and not upside:
        petting = True
        pet_start = now
        start_pet()
    elif petting and rub < RUB_LEVEL * 0.4:
        petting = False
        set_temp("happy", HAPPY_MS)           # stays happy a moment after
    love = petting and time.ticks_diff(now, pet_start) > LOVE_AFTER_MS
    if petting:
        health = min(100.0, health + dt / 100.0)
        if touch_xy and due(next_heart_spawn):
            hearts.append([touch_xy[0], touch_xy[1], now])
            next_heart_spawn = time.ticks_add(now, 250)
        if love and not sound.busy():
            sound.play(SND["purr"])

    # ---- Microphone: loud sound = wake up / surprised ----
    if mic_ok and sound.quiet(now):
        try:
            if not sound.mic_on:
                sound.mic_start()
                mic_skip = 2
            lvl = mic_level()
        except Exception as e:
            print("Mic disabled:", e)
            mic_ok = False
            lvl = None
        if lvl is not None:
            if mic_skip > 0:
                mic_skip -= 1
            else:
                if lvl > mic_peak_log:
                    mic_peak_log = lvl
                if lvl > MIC_LOUD and not dead:
                    was_asleep = sleeping
                    wake()
                    temp_active = temp_emo is not None and time.ticks_diff(temp_until, now) > 0
                    if not was_asleep and not upside and not petting and not temp_active:
                        set_temp("surprised", 900, "boing")
    if due(next_mic_log):
        if mic_ok:
            print("mic peak:", mic_peak_log)
        mic_peak_log = 0
        next_mic_log = time.ticks_add(now, 2000)

    # ---- Lasting moods ----
    if scare_deadline is not None and due(scare_deadline) and not upside and not dead:
        scare_deadline = None
        broken = True
        heal_start = None
        health = max(0.0, health - 20)
        sound.play(SND["crack"] + [(0, 250)] + SND["sad"])
    hungry = time.ticks_diff(now, last_fed) > FEED_EVERY_MS
    sad = broken or health < 25
    if not dead:
        drain = dt / 20000.0                  # slowly wants attention again
        if hungry:
            drain += dt / HUNGRY_DRAIN_MS
        if sad:
            drain += dt / SAD_DRAIN_MS
        if upside or scare_deadline is not None:
            drain += dt / SCARED_DRAIN_MS
        health = max(0.0, health - drain)
        if hungry:
            if due(next_growl):
                sound.play(SND["growl"])
                next_growl = time.ticks_add(now, GROWL_EVERY_MS)
        else:
            next_growl = now                  # growl right away once it gets hungry
        if health <= 0:
            die()
    base_mood = "sad" if sad else ("hungry" if hungry else "normal")

    # ---- Sleepy -> asleep ----
    temp_active = temp_emo is not None and time.ticks_diff(temp_until, now) > 0
    can_sleep = (not dead and not upside and scare_deadline is None and not petting
                 and not temp_active and not driving and base_mood == "normal"
                 and not dragging_food)
    lid = 0.0
    if not sleeping:
        if can_sleep and time.ticks_diff(now, last_active) > SLEEPY_AFTER_MS:
            if drowsy_start is None:
                drowsy_start = now
                sound.play(SND["yawn"])
            k = min(1.0, time.ticks_diff(now, drowsy_start) / FALL_ASLEEP_MS)
            lid = 0.45 + 0.55 * k * k * k
            if k >= 1.0:
                sleeping = True
                drowsy_start = None
        else:
            drowsy_start = None

    # ---- Which emotion to show ----
    if dead:
        emo = "dead"
    elif upside:
        emo = "scared"
    elif sleeping:
        emo = "sleep"
    elif dragging_food:                       # watching the cookie come closer
        emo = "hungry"
    elif petting:                             # petting wins over short reactions
        emo = "love" if love else "happy"
    elif temp_active:
        emo = temp_emo
    elif scare_deadline is not None:
        emo = "scared"
    elif drowsy_start is not None:
        emo = "sleepy"
    else:
        emo = base_mood
    if emo != shown_emo:
        shown_emo = emo
        print("emotion:", emo)
    if emo == "sleep" and not dimmed:
        dimmed = True
        try:
            Display.setBrightness(25)
        except Exception:
            pass
    elif emo != "sleep" and dimmed:
        dimmed = False
        try:
            Display.setBrightness(BRIGHT)
        except Exception:
            pass

    # ---- Tell the remote how we feel ----
    if emo != sent_emo or due(next_status):
        try:
            en.send(BCAST, b"PT" + emo.encode())
        except Exception:
            pass
        sent_emo = emo
        next_status = time.ticks_add(now, 300)

    # ---- Heartbeat ----
    bpm += (BPM[emo] - bpm) * 0.05
    if due(next_beat):
        beat_start = now
        next_beat = time.ticks_add(now, int(60000 / max(bpm, 20)))
    s = beat_scale(time.ticks_diff(now, beat_start))

    # ---- Gaze ----
    if emo in ("scared", "dizzy", "sleep", "dead"):
        tx = ty = 0.0
    elif touch_xy:                            # look at the finger
        tx = clamp((touch_xy[0] - MX) / MX * 1.3, -1, 1)
        ty = clamp((touch_xy[1] - EYE_Y) / 110.0, -1, 1)
        next_look = time.ticks_add(now, 1500)
    elif driving:                             # look where it's turning
        tx = clamp(drive_t * 1.2, -1, 1)
        ty = 0.4 if drive_f < -0.2 else 0.0
        next_look = time.ticks_add(now, 1500)
    elif due(next_look):
        rr = random.random()
        if hungry and rr < 0.5:
            tx, ty = 1.0, 1.0                 # hungry: keeps glancing at the cookie
        elif rr < 0.5:
            tx, ty = 0.0, 0.0
        elif rr < 0.7:
            tx, ty = 0.0, random.choice((-1.0, 1.0))
        else:
            tx, ty = random.choice((-1.0, 1.0)), random.random() * 1.2 - 0.6
        next_look = time.ticks_add(now, random.randint(1200, 3000))
    gx += (tx - gx) * 0.4
    gy += (ty - gy) * 0.4
    ox, oy = int(round(gx * MOVE_X)), int(round(gy * MOVE_Y))

    # ---- Blinking ----
    blink = [1.0, 1.0]
    if emo not in ("sleep", "dizzy", "dead"):
        if blink_i < 0 and due(next_blink):
            blink_i, blink_which = 0, (True, True)
        if blink_i >= 0:
            b = BLINK[blink_i]
            blink = [b if blink_which[0] else 1.0, b if blink_which[1] else 1.0]
            blink_i += 1
            if blink_i >= len(BLINK):
                blink_i = -1
                gap = 150 if random.random() < 0.2 else random.randint(1500, 5000)
                next_blink = time.ticks_add(now, gap)

    # ---- Draw face (only when something changed) ----
    step = ANIM_MS.get(emo)
    key = (emo, ox, oy, blink[0], blink[1], int(lid * 20), now // step if step else 0,
           (now // 40) if hearts else -1, int(s * 20) if emo == "love" else 0, linked,
           food_xy, revive_ms // 200 if dead else -1)
    if key != last_key:
        last_key = key
        g.fillScreen(BLACK)
        draw_eyes(emo, now, ox, oy, blink, lid, s)
        draw_mouth(emo)
        alive = []
        for h in hearts:                      # little hearts float up from your finger
            age = time.ticks_diff(now, h[2])
            if age < 1500:
                heart_shape(h[0] + int(8 * math.sin(age / 150)), h[1] - age // 8, 7, PINK)
                alive.append(h)
        hearts = alive
        if dead:                              # how close it is to coming back
            g.drawRect(60, SH - 34, 200, 12, 0x777777)
            g.fillRect(62, SH - 32, int(196 * revive_ms / REVIVE_RUB_MS), 8, 0x00DD55)
        else:
            draw_food(food_xy[0], food_xy[1])
        draw_label("dead - rub me" if dead else emo, linked)
        if USE_CANVAS:
            g.push(0, 0)

    # ---- OLED: heart + bpm + health (H) and food (F) meters ----
    if oled is not None:
        split = None
        if heal_start is not None:
            split = 5 - time.ticks_diff(now, heal_start) * 5 // 1200
            if split <= 0:
                heal_start = None
                split = None
        elif broken:
            split = 4 + (1 if s > 1.0 else 0)
        hr = int(9 * s + 0.5)
        food = max(0, 100 - time.ticks_diff(now, last_fed) * 100 // FEED_EVERY_MS)
        okey = (dead, split, hr, int(bpm + 0.5), int(health) // 4, food // 5)
        if okey != last_okey:
            last_okey = okey
            fb.fill(0)
            if dead:
                fb.hline(0, 20, 44, 1)        # flat line
                fb.text("0", 46, 1, 1)
            else:
                if split is not None:
                    sag = 1 if split > 1 else 0
                    fb.blit(HALF_L, HEART_CX - 24 - split, sag, 0)
                    fb.blit(HALF_R, HEART_CX - 24 + split, -sag, 0)
                else:
                    draw_heart(fb, HEART_CX, 20 - hr // 2 - 1, hr)
                fb.text("%d" % int(bpm + 0.5), 46, 1, 1)
            fb.text("H", 46, 14, 1)           # health meter
            fb.rect(55, 14, 17, 8, 1)
            fb.fill_rect(57, 16, int(13 * health / 100), 4, 1)
            fb.text("F", 46, 28, 1)           # food meter
            fb.rect(55, 28, 17, 8, 1)
            fb.fill_rect(57, 30, 13 * food // 100, 4, 1)
            oled.show()

    time.sleep_ms(5)
