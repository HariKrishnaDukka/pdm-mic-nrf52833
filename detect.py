"""
Live Keyword Detector
Reads live PDM audio from the nRF52833 over UART, segments spoken utterances
using energy-based VAD, extracts MFCC features, and matches against stored
keyword templates using Dynamic Time Warping (DTW).

Requires template WAV files created with record_template.py, stored under
templates/<keyword_name>.wav

Install deps:
    pip install pyserial numpy librosa --break-system-packages
"""

import os
import glob
import serial
import struct
import numpy as np
import librosa

PORT = "/dev/ttyACM0"
BAUD = 1000000
SAMPLE_RATE = 16000

SYNC0 = 0xAA
SYNC1 = 0x55

TEMPLATE_DIR = "templates"

ENERGY_THRESHOLD = 300
SILENCE_HANG_MS = 400
MIN_UTTERANCE_MS = 200
BLOCK_MS = 100

N_MFCC = 13

MATCH_THRESHOLD = 4000   # DTW distance cutoff -- tune based on your testing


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


def extract_mfcc(samples_int16):
    y = samples_int16.astype(np.float32) / 32768.0
    mfcc = librosa.feature.mfcc(y=y, sr=SAMPLE_RATE, n_mfcc=N_MFCC)
    return mfcc.T  # shape: (time_frames, n_mfcc)


def dtw_distance(a, b):
    n, m = len(a), len(b)
    cost = np.full((n + 1, m + 1), np.inf)
    cost[0, 0] = 0

    for i in range(1, n + 1):
        for j in range(1, m + 1):
            dist = np.linalg.norm(a[i - 1] - b[j - 1])
            cost[i, j] = dist + min(cost[i - 1, j],
                                     cost[i, j - 1],
                                     cost[i - 1, j - 1])

    return cost[n, m]


def load_templates():
    templates = {}
    for path in glob.glob(f"{TEMPLATE_DIR}/*.wav"):
        name = os.path.splitext(os.path.basename(path))[0]
        import wave
        with wave.open(path, "rb") as wf:
            data = wf.readframes(wf.getnframes())
            samples = np.frombuffer(data, dtype=np.int16)
            templates[name] = extract_mfcc(samples)
        print(f"Loaded template: {name} ({len(templates[name])} frames)")
    return templates


def classify(utterance_samples, templates):
    mfcc = extract_mfcc(utterance_samples)

    best_name = None
    best_dist = float("inf")

    for name, template_mfcc in templates.items():
        dist = dtw_distance(mfcc, template_mfcc)
        # Normalize by path length so longer/shorter utterances are comparable
        norm_dist = dist / (len(mfcc) + len(template_mfcc))
        if norm_dist < best_dist:
            best_dist = norm_dist
            best_name = name

    return best_name, best_dist


def main():
    templates = load_templates()
    if not templates:
        print(f"No templates found in {TEMPLATE_DIR}/. "
              f"Run record_template.py first for each keyword.")
        return

    print(f"Opening {PORT} at {BAUD} baud...")
    ser = serial.Serial(PORT, BAUD, timeout=1)

    print("Listening for keywords... (Ctrl+C to stop)")

    recorded = []
    in_speech = False
    silence_blocks = 0
    silence_hang_blocks = max(1, SILENCE_HANG_MS // BLOCK_MS)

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
                recorded.append(frame)

                if silence_blocks >= silence_hang_blocks:
                    total_bytes = b"".join(recorded)
                    duration_ms = (len(total_bytes) / 2) / SAMPLE_RATE * 1000

                    if duration_ms >= MIN_UTTERANCE_MS:
                        utterance = np.frombuffer(total_bytes, dtype=np.int16)
                        name, dist = classify(utterance, templates)

                        if dist < MATCH_THRESHOLD:
                            print(f">>> Detected: '{name}' (distance={dist:.1f})")
                        else:
                            print(f"(unrecognized utterance, "
                                  f"closest='{name}' distance={dist:.1f})")

                    recorded = []
                    in_speech = False
                    silence_blocks = 0

    except KeyboardInterrupt:
        print("\nStopping.")

    ser.close()


if __name__ == "__main__":
    main()
