"""
PDM Mic UART Receiver
Reads framed audio packets from nRF52833 DK over UART,
verifies checksum, and saves to a WAV file for playback/inspection.

Frame format: [0xAA][0x55][LEN_LO][LEN_HI][DATA...][CHECKSUM]
"""

import serial
import struct
import wave
import sys
import numpy as np
import matplotlib.pyplot as plt

PORT = "/dev/ttyACM0"
BAUD = 1000000
SAMPLE_RATE = 16000
OUTPUT_WAV = "captured_audio.wav"

SYNC0 = 0xAA
SYNC1 = 0x55


def find_sync(ser):
    """Advance the stream until SYNC0, SYNC1 are found back-to-back."""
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
                return
            state = 1 if byte == SYNC0 else 0


def read_frame(ser):
    find_sync(ser)

    len_bytes = ser.read(2)
    if len(len_bytes) < 2:
        return None
    byte_len = struct.unpack("<H", len_bytes)[0]

    if byte_len == 0 or byte_len > 8192:
        return None  # sanity check against corrupted length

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
        print("Checksum mismatch — dropping frame")
        return None

    return data


def main():
    print(f"Opening {PORT} at {BAUD} baud...")
    ser = serial.Serial(PORT, BAUD, timeout=1)

    all_samples = bytearray()
    frame_count = 0

    print("Reading frames... Press Ctrl+C to stop and save.")
    try:
        while True:
            frame = read_frame(ser)
            if frame is not None:
                all_samples.extend(frame)
                frame_count += 1
                if frame_count % 10 == 0:
                    print(f"Received {frame_count} frames, "
                          f"{len(all_samples)} bytes total")
    except KeyboardInterrupt:
        print("\nStopping capture...")

    ser.close()

    if len(all_samples) == 0:
        print("No audio data captured.")
        sys.exit(1)

    with wave.open(OUTPUT_WAV, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)  # 16-bit
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(bytes(all_samples))

    print(f"Saved {len(all_samples)} bytes to {OUTPUT_WAV}")
    print(f"Duration: {len(all_samples) / 2 / SAMPLE_RATE:.2f} seconds")

    plot_waveform(all_samples)


def plot_waveform(raw_bytes):
    samples = np.frombuffer(bytes(raw_bytes), dtype=np.int16)
    time_axis = np.arange(len(samples)) / SAMPLE_RATE

    plt.figure(figsize=(12, 5))
    plt.plot(time_axis, samples, linewidth=0.5)
    plt.title("Captured PDM Mic Waveform (MP34DT01-P)")
    plt.xlabel("Time (s)")
    plt.ylabel("Amplitude (16-bit PCM)")
    plt.axhline(0, color="gray", linewidth=0.5, linestyle="--")
    plt.grid(True, alpha=0.3)
    plt.tight_layout()
    plt.savefig("waveform.png", dpi=150)
    print("Waveform image saved as waveform.png")
    plt.show()


if __name__ == "__main__":
    main()