"""
Keyword Template Recorder
Reads framed PDM audio from the nRF52833 over UART (same protocol as pdm.py),
detects a spoken utterance using simple energy-based voice activity detection,
and saves it as a labeled WAV template for later keyword matching.

Usage:
    python3 record_template.py <keyword_name>

Example:
    python3 record_template.py forward
    python3 record_template.py stop
"""

import sys
import serial
import struct
import wave
import numpy as np

PORT = "/dev/ttyACM0"
BAUD = 1000000
SAMPLE_RATE = 16000

SYNC0 = 0xAA
SYNC1 = 0x55

TEMPLATE_DIR = "templates"

# VAD tuning
ENERGY_THRESHOLD = 300      # RMS threshold to consider "speech present"
SILENCE_HANG_MS = 400       # how much trailing silence ends the utterance
MIN_UTTERANCE_MS = 200      # ignore blips shorter than this


def find_sync(ser):
    state = 0
    while True:
        b = ser.read(1)
        if not b:
            continue
        byte = b[0]
        if state == 0:
            state = 1 if byte == SYNC0 else 0
        elif state == 1:
            if byte == SYNC1:
                return True
            state = 1 if byte == SYNC0 else 0


def read_frame(ser):
    find_sync(ser)
    len_bytes = ser.read(2)
    if len(len_bytes) < 2:
        return None
    byte_len = struct.unpack("<H", len_bytes)[0]
    if byte_len == 0 or byte_len > 8192:
        return None
    data = ser.read(byte_len)
    if len(data) < byte_len:
        return None
    checksum_byte = ser.read(1)
    if len(checksum_byte) < 1:
        return None
    checksum = 0
    for b in data:
        checksum ^= b
    if checksum != checksum_byte[0]:
        return None
    return data


def main():
    if len(sys.argv) < 2:
        print("Usage: python3 record_template.py <keyword_name>")
        sys.exit(1)

    keyword = sys.argv[1]

    import os
    os.makedirs(TEMPLATE_DIR, exist_ok=True)

    print(f"Opening {PORT} at {BAUD} baud...")
    ser = serial.Serial(PORT, BAUD, timeout=1)

    print(f"Recording template for keyword: '{keyword}'")
    print("Speak the keyword now. Recording stops automatically after silence.")

    recorded = []
    in_speech = False
    silence_blocks = 0
    block_ms = 100  # each frame is ~100ms per your firmware block size

    silence_hang_blocks = max(1, SILENCE_HANG_MS // block_ms)

    try:
        while True:
            frame = read_frame(ser)
            if frame is None:
                continue

            samples = np.frombuffer(frame, dtype=np.int16).astype(np.float64)
            rms = np.sqrt(np.mean(samples ** 2))

            if rms > ENERGY_THRESHOLD:
                in_speech = True
                silence_blocks = 0
                recorded.append(frame)
            elif in_speech:
                silence_blocks += 1
                recorded.append(frame)  # keep a little trailing silence
                if silence_blocks >= silence_hang_blocks:
                    break
    except KeyboardInterrupt:
        print("Interrupted.")

    ser.close()

    if not recorded:
        print("No speech detected. Try again, speak louder or closer to the mic.")
        sys.exit(1)

    total_bytes = b"".join(recorded)
    duration_ms = (len(total_bytes) / 2) / SAMPLE_RATE * 1000

    if duration_ms < MIN_UTTERANCE_MS:
        print(f"Utterance too short ({duration_ms:.0f}ms) — discarded, try again.")
        sys.exit(1)

    out_path = f"{TEMPLATE_DIR}/{keyword}.wav"
    with wave.open(out_path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(total_bytes)

    print(f"Saved template: {out_path} ({duration_ms:.0f}ms)")


if __name__ == "__main__":
    main()
