"""
Live PDM Mic Waveform Viewer
Reads framed audio packets from nRF52833 DK over UART in a background thread
and plots a continuously scrolling waveform in real time.

Frame format: [0xAA][0x55][LEN_LO][LEN_HI][DATA...][CHECKSUM]
"""

import serial
import struct
import threading
import collections
import numpy as np
import matplotlib.pyplot as plt
import matplotlib.animation as animation
from scipy.signal import butter, filtfilt

PORT = "/dev/ttyACM0"
BAUD = 1000000
SAMPLE_RATE = 16000

SYNC0 = 0xAA
SYNC1 = 0x55

# Rolling window: show last N seconds of audio
WINDOW_SECONDS = 3
WINDOW_SAMPLES = SAMPLE_RATE * WINDOW_SECONDS

# Thread-safe rolling buffer
sample_buffer = collections.deque(maxlen=WINDOW_SAMPLES)
buffer_lock = threading.Lock()
stop_flag = threading.Event()


def find_sync(ser):
    state = 0
    while not stop_flag.is_set():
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
    return False


def read_frame(ser):
    if not find_sync(ser):
        return None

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


def uart_reader_thread():
    print(f"Opening {PORT} at {BAUD} baud...")
    ser = serial.Serial(PORT, BAUD, timeout=1)

    while not stop_flag.is_set():
        frame = read_frame(ser)
        if frame is not None:
            samples = np.frombuffer(frame, dtype=np.int16)
            with buffer_lock:
                sample_buffer.extend(samples.tolist())

    ser.close()


def bandpass_filter(data, low=300, high=3400, fs=SAMPLE_RATE, order=4):
    nyq = fs / 2
    b, a = butter(order, [low / nyq, high / nyq], btype="band")
    return filtfilt(b, a, data)


def main():
    reader = threading.Thread(target=uart_reader_thread, daemon=True)
    reader.start()

    fig, (ax_raw, ax_filt) = plt.subplots(2, 1, figsize=(12, 8), sharex=True)

    line_raw, = ax_raw.plot([], [], linewidth=0.5, color="tab:blue")
    ax_raw.set_xlim(0, WINDOW_SECONDS)
    ax_raw.set_ylim(-32768, 32767)
    ax_raw.set_title("Raw PDM Output")
    ax_raw.set_ylabel("Amplitude")
    ax_raw.axhline(0, color="gray", linewidth=0.5, linestyle="--")
    ax_raw.grid(True, alpha=0.3)

    line_filt, = ax_filt.plot([], [], linewidth=0.5, color="tab:orange")
    ax_filt.set_xlim(0, WINDOW_SECONDS)
    ax_filt.set_ylim(-5000, 5000)
    ax_filt.set_title("Band-pass Filtered (300Hz - 3400Hz, voice band)")
    ax_filt.set_xlabel("Time (s, rolling window)")
    ax_filt.set_ylabel("Amplitude")
    ax_filt.axhline(0, color="gray", linewidth=0.5, linestyle="--")
    ax_filt.grid(True, alpha=0.3)

    fig.tight_layout()

    def update(frame_num):
        with buffer_lock:
            data = np.array(sample_buffer)

        if len(data) < 200:
            return line_raw, line_filt

        t = np.linspace(0, len(data) / SAMPLE_RATE, len(data))

        line_raw.set_data(t, data)
        ax_raw.set_xlim(max(0, t[-1] - WINDOW_SECONDS), max(WINDOW_SECONDS, t[-1]))

        try:
            filtered = bandpass_filter(data.astype(np.float64))
            line_filt.set_data(t, filtered)
            ax_filt.set_xlim(max(0, t[-1] - WINDOW_SECONDS), max(WINDOW_SECONDS, t[-1]))
        except Exception:
            pass

        return line_raw, line_filt

    ani = animation.FuncAnimation(fig, update, interval=150, blit=False)

    try:
        plt.show()
    except KeyboardInterrupt:
        pass
    finally:
        stop_flag.set()
        reader.join(timeout=2)


if __name__ == "__main__":
    main()