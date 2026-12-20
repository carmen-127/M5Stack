import M5
from M5 import *
import time

M5.begin()
Display.setBrightness(80)          # 0-255; lower saves battery

while True:
    M5.update()
    if BtnA.wasPressed():
        Speaker.tone(1500, 100)
    Display.fillScreen(0x000000)
    Display.setTextColor(0xFFFFFF, 0x000000)
    Display.setCursor(5, 10)
    Display.print("Battery: %d mV" % Power.getBatteryVoltage())
    time.sleep_ms(200)
