import sys
from types import SimpleNamespace

from PIL import Image
import pytest

from mina.voice_display_gc9a01 import GC9A01Backend, GC9A01Config


@pytest.fixture
def hardware(monkeypatch):
    events = []
    screens = []
    fail = {"init": False, "image": False}

    class SpiDevice:
        def open(self, bus, device):
            events.append(("spi-open", bus, device))

        def writebytes2(self, data):
            events.append(("spi-write", bytes(data)))

        def close(self):
            events.append(("spi-close",))

    class Pin:
        def __init__(self, number):
            self.number = number
            self.value = None
            events.append(("pin-open", number))

        def switch_to_output(self, *, value):
            self.value = value
            events.append(("pin-output", self.number, value))

        def deinit(self):
            events.append(("pin-close", self.number, self.value))

    class Screen:
        def __init__(self, spi, *, dc, cs, rst, baudrate):
            assert cs is None
            assert spi.try_lock()
            spi.configure(baudrate=baudrate, polarity=0, phase=0)
            spi.write(b"\x01")
            spi.unlock()
            events.append(("screen-init", dc.number, rst.number, baudrate))
            if fail["init"]:
                raise OSError("initialization failed")
            screens.append(self)

        def image(self, frame):
            if fail["image"]:
                raise OSError("display failed")
            events.append(("frame", frame.size, frame.mode))

    monkeypatch.setitem(sys.modules, "spidev", SimpleNamespace(SpiDev=SpiDevice))
    monkeypatch.setitem(sys.modules, "board", SimpleNamespace(D25=25, D27=27, D18=18))
    monkeypatch.setitem(sys.modules, "digitalio", SimpleNamespace(DigitalInOut=Pin))
    monkeypatch.setitem(
        sys.modules, "adafruit_rgb_display", SimpleNamespace(gc9a01a=SimpleNamespace(GC9A01A=Screen))
    )
    return events, screens, fail


def test_backend_is_lazy_configurable_and_cleans_up(hardware):
    events, screens, _ = hardware
    backend = GC9A01Backend(GC9A01Config(bus=1, device=2, baudrate=12_000_000))
    assert events == []
    backend.show(Image.new("RGB", (240, 240)))
    assert ("spi-open", 1, 2) in events
    assert ("screen-init", 25, 27, 12_000_000) in events
    assert ("frame", (240, 240), "RGB") in events
    assert len(screens) == 1
    backend.close()
    assert ("pin-close", 18, False) in events
    assert events[-1] == ("spi-close",)


def test_failed_initialization_releases_open_devices(hardware):
    events, _, fail = hardware
    fail["init"] = True
    backend = GC9A01Backend(GC9A01Config())
    with pytest.raises(OSError):
        backend.show(Image.new("RGB", (240, 240)))
    assert ("pin-close", 18, False) in events
    assert events[-1] == ("spi-close",)
    backend.close()


def test_runtime_failure_can_be_cleaned_up(hardware):
    events, _, fail = hardware
    backend = GC9A01Backend(GC9A01Config())
    frame = Image.new("RGB", (240, 240))
    backend.show(frame)
    fail["image"] = True
    with pytest.raises(OSError):
        backend.show(frame)
    backend.close()
    assert ("pin-close", 18, False) in events
    assert events[-1] == ("spi-close",)


@pytest.mark.parametrize(
    "values",
    [{"bus": -1}, {"dc": 18}, {"baudrate": 0}, {"baudrate": 32_000_001}],
)
def test_invalid_hardware_configuration_is_rejected(values):
    with pytest.raises(ValueError):
        GC9A01Config(**values)


def test_invalid_frame_is_rejected_before_hardware_is_opened(hardware):
    events, _, _ = hardware
    with pytest.raises(ValueError):
        GC9A01Backend(GC9A01Config()).show(Image.new("RGB", (32, 32)))
    assert events == []
