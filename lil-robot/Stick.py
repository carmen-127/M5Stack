# Pet remote for M5StickC PLUS (UIFlow 2) - drives the CoreS3 pet (pet_cores3.py) over ESP-NOW
# - Hold the stick flat, screen up. Hold button A and tilt:
#   tip forward = drive forward, tip back = reverse, tilt left/right = turn. Let go of A = stop.
# - Button B = feed the pet (it needs food every 2 minutes)
# - The screen shows if the pet is connected and how it feels.
import M5
from M5 import *
import time, struct, network, espnow

# ================= Tuning =================
PASSPHRASE = "secret"         # your encrypt_credentials.py passphrase (never commit it to GitHub!)
CREDENTIALS_PATH = "/flash/.credentials.sys"
WIFI_TIMEOUT_MS = 15000  # give up on the hotspot after this long
FLIP_FWD = 1        # -1 if tipping forward shows the dot going down
FLIP_TURN = 1       # -1 if tilting right shows the dot going left
GAIN = 2.5          # higher = less tilt needed for full speed
DEADZONE = 0.12     # small tilts are ignored

MOOD_COLOR = {"normal": 0xFFFFFF, "happy": 0xFFE066, "love": 0xFF5A9E, "angry": 0xFF3B3B,
              "sad": 0x5A8CFF, "scared": 0xFFFFFF, "surprised": 0xFFFFFF,
              "dizzy": 0xC080FF, "sleepy": 0xBBBBDD, "sleep": 0x8888AA,
              "hungry": 0xFFB347, "eating": 0xFFE066, "dead": 0x777777}

M5.begin()
try:
    Speaker.setVolume(50)       # 0..255, quiet beeps
except Exception:
    pass
SW = Display.width()            # 135
BLACK = 0x000000
JX, JY, JR = SW // 2, 165, 42   # on-screen joystick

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

# ---- ESP-NOW ----
BCAST = b'\xff' * 6
sta = network.WLAN(network.STA_IF)
sta.active(True)
if not connect_wifi(sta):
    sta.disconnect()            # no hotspot: stop retries so the channel stays put
try:
    sta.config(pm=sta.PM_NONE)  # no Wi-Fi power saving, or it misses the pet's replies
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
print("ESP-NOW ready on channel", ch)

def hop():
    """Not linked: try the next channel to find the pet."""
    global ch
    if sta.isconnected():
        return
    ch = ch % 13 + 1
    try:
        sta.config(channel=ch)
    except Exception as e:
        print("Channel change failed:", e)

def beep(f, ms):
    try:
        Speaker.tone(f, ms)
    except Exception:
        pass

# ---- Screen ----
def clamp(v, lo, hi):
    return lo if v < lo else hi if v > hi else v

def draw_static():
    Display.fillScreen(BLACK)
    Display.setTextColor(0x888888, BLACK)
    Display.setCursor(22, 6)
    Display.print("PET REMOTE")
    Display.setCursor(4, 216)
    Display.print("A+tilt: drive")
    Display.setCursor(4, 228)
    Display.print("B: feed")

def draw_status(linked, mood):
    Display.fillRect(0, 22, SW, 92, BLACK)
    Display.setCursor(4, 26)
    if linked:
        Display.setTextColor(0x00DD55, BLACK)
        Display.print("linked  ch %d" % ch)
        Display.setTextColor(MOOD_COLOR.get(mood, 0xFFFFFF), BLACK)
        Display.setCursor(4, 50)
        Display.print("pet feels:")
        Display.setCursor(4, 66)
        Display.print(mood)
    else:
        Display.setTextColor(0xFFAA00, BLACK)
        Display.print("searching ch %d" % ch)
        Display.setTextColor(0x888888, BLACK)
        Display.setCursor(4, 50)
        Display.print("Is the pet on?")

def draw_stick(dot, color):
    Display.fillRect(JX - JR - 8, JY - JR - 8, 2 * JR + 17, 2 * JR + 17, BLACK)
    Display.drawCircle(JX, JY, JR, 0x444444)
    Display.drawLine(JX - JR, JY, JX + JR, JY, 0x222222)
    Display.drawLine(JX, JY - JR, JX, JY + JR, 0x222222)
    Display.fillCircle(dot[0], dot[1], 7, color)

# ---- State ----
draw_static()
now = time.ticks_ms()
base = None                     # tilt when A was pressed = "no movement"
fwd = turn = 0.0
treats = 0
next_send = now
next_hop = now
last_reply = None
mood = "?"
shown_status = None
shown_stick = None

while True:
    M5.update()
    now = time.ticks_ms()
    ax, ay, az = Imu.getAccel()

    # ---- Tilt -> drive (only while A is held) ----
    if BtnA.wasPressed():
        base = (ax, ay)
        beep(1500, 30)
    if BtnA.isPressed() and base is not None:
        f = FLIP_FWD * (ay - base[1]) * GAIN
        t = FLIP_TURN * (ax - base[0]) * GAIN
        f = 0.0 if abs(f) < DEADZONE else clamp(f, -1.0, 1.0)
        t = 0.0 if abs(t) < DEADZONE else clamp(t, -1.0, 1.0)
        fwd += (f - fwd) * 0.5
        turn += (t - turn) * 0.5
    else:
        base = None
        fwd = turn = 0.0

    send_now = False
    if BtnB.wasPressed():
        treats = (treats + 1) & 255
        send_now = True
        beep(2500, 40)

    # ---- Send (fast while driving, slower when idle) ----
    driving = base is not None
    if send_now or time.ticks_diff(now, next_send) >= 0:
        msg = b"RP" + struct.pack("bbB", int(fwd * 100), int(turn * 100), treats)
        try:
            en.send(BCAST, msg)
        except Exception:
            pass
        next_send = time.ticks_add(now, 40 if driving else 200)

    # ---- Replies from the pet ----
    for _ in range(10):
        try:
            host, m = en.recv(0)
        except Exception:
            m = None
        if not m:
            break
        if m[:2] == b"PT":
            mood = m[2:].decode()
            last_reply = now
    linked = last_reply is not None and time.ticks_diff(now, last_reply) < 1000
    if not linked and time.ticks_diff(now, next_hop) >= 0:
        hop()
        next_hop = time.ticks_add(now, 250)

    # ---- Screen (only redraw what changed) ----
    status = (linked, mood if linked else "", ch)
    if status != shown_status:
        shown_status = status
        draw_status(linked, mood)
    dot = (JX + int(turn * JR), JY - int(fwd * JR))
    stick = (dot, driving)
    if stick != shown_stick:
        shown_stick = stick
        draw_stick(dot, 0x00DD55 if driving else 0x666666)

    time.sleep_ms(10)
