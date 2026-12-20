import machine, time

led = machine.Pin(10, machine.Pin.OUT)
while True:
    led.value(0)   # ON (the LED is active-low)
    time.sleep_ms(300)
    led.value(1)   # OFF
    time.sleep_ms(300)
