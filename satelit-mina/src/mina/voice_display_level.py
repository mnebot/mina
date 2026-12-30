"""Derive a bounded visual level without retaining audio."""

import math
import struct


def pcm_level(pcm: bytes | bytearray) -> float:
    if len(pcm) % 2:
        raise ValueError("PCM audio must contain complete 16-bit samples")
    if not pcm:
        return 0.0
    squares = sum(sample * sample for (sample,) in struct.iter_unpack("<h", pcm))
    return min(1.0, math.sqrt(squares / (len(pcm) // 2)) / 32768)
