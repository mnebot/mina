"""Optional GC9A01 display using the Adafruit RGB Display library."""

from contextlib import ExitStack
from dataclasses import dataclass
from threading import Lock

from PIL import Image


@dataclass(frozen=True)
class GC9A01Config:
    bus: int = 0
    device: int = 0
    dc: int = 25
    reset: int = 27
    backlight: int = 18
    baudrate: int = 32_000_000

    def __post_init__(self) -> None:
        if min(self.bus, self.device, self.dc, self.reset, self.backlight) < 0:
            raise ValueError("Display bus, device and GPIO pins must be nonnegative")
        if len({self.dc, self.reset, self.backlight}) != 3:
            raise ValueError("Display GPIO pins must be distinct")
        if not 1 <= self.baudrate <= 32_000_000:
            raise ValueError("Display SPI speed must be between 1 and 32000000 Hz")


class _SPI:
    def __init__(self, bus: int, device: int) -> None:
        import spidev

        self._device = spidev.SpiDev()
        try:
            self._device.open(bus, device)
        except Exception:
            self._device.close()
            raise
        self._lock = Lock()

    def try_lock(self) -> bool:
        return self._lock.acquire(blocking=False)

    def unlock(self) -> None:
        self._lock.release()

    def configure(self, *, baudrate: int, polarity: int, phase: int) -> None:
        self._device.max_speed_hz = baudrate
        self._device.mode = (polarity << 1) | phase
        self._device.bits_per_word = 8

    def write(self, data: bytes | bytearray) -> None:
        self._device.writebytes2(data)

    def close(self) -> None:
        self._device.close()


class GC9A01Backend:
    def __init__(self, config: GC9A01Config) -> None:
        self._config = config
        self._resources: ExitStack | None = None
        self._screen = None
        self._backlight = None

    def _initialize(self) -> None:
        import board
        import digitalio
        from adafruit_rgb_display import gc9a01a

        with ExitStack() as resources:
            spi = _SPI(self._config.bus, self._config.device)
            resources.callback(spi.close)
            dc = digitalio.DigitalInOut(getattr(board, f"D{self._config.dc}"))
            resources.callback(dc.deinit)
            reset = digitalio.DigitalInOut(getattr(board, f"D{self._config.reset}"))
            resources.callback(reset.deinit)
            backlight = digitalio.DigitalInOut(getattr(board, f"D{self._config.backlight}"))
            resources.callback(backlight.deinit)
            backlight.switch_to_output(value=False)
            resources.callback(setattr, backlight, "value", False)
            screen = gc9a01a.GC9A01A(
                spi, dc=dc, cs=None, rst=reset, baudrate=self._config.baudrate
            )
            self._screen = screen
            self._backlight = backlight
            self._resources = resources.pop_all()

    def show(self, frame: Image.Image) -> None:
        if frame.size != (240, 240) or frame.mode != "RGB":
            raise ValueError("Display frames must be 240x240 RGB images")
        if self._resources is None:
            self._initialize()
        assert self._screen is not None and self._backlight is not None
        self._screen.image(frame)
        self._backlight.value = True

    def close(self) -> None:
        if self._resources is not None:
            resources = self._resources
            self._resources = None
            self._screen = None
            self._backlight = None
            resources.close()
