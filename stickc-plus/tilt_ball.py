import M5
from M5 import *
import time

M5.begin()
Display.fillScreen(0x000000)
W, H, R = Display.width(), Display.height(), 8
x, y = W // 2, H // 2

while True:
    M5.update()
    ax, ay, az = Imu.getAccel()               # in g
    Display.fillCircle(x, y, R, 0x000000)     # erase old ball
    x = int(min(max(x - ax * 8, R), W - R))
    y = int(min(max(y + ay * 8, R), H - R))
    Display.fillCircle(x, y, R, 0xFF8800)     # draw new ball
    time.sleep_ms(20)
