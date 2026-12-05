import numpy as np
import sounddevice as sd
from queue import Queue
import threading
import time

class AudioEngine:
    def __init__(self, sample_rate=16000, channels=1):
        self.sample_rate = sample_rate
        self.channels = channels
        self.audio_queue = Queue()
        self.is_listening = False
        self.stream = None
        self._lock = threading.Lock()

    def _audio_callback(self, indata, frames, time_info, status):
        if status:
            print(f"Audio status: {status}")
        # Convert to numpy array and queue
        self.audio_queue.put(indata.copy())

    def start(self):
        if self.is_listening:
            return
        with self._lock:
            self.stream = sd.InputStream(
                samplerate=self.sample_rate,
                channels=self.channels,
                callback=self._audio_callback,
                dtype='float32'
            )
            self.stream.start()
            self.is_listening = True
            print("Audio engine started.")

    def stop(self):
        if not self.is_listening:
            return
        with self._lock:
            self.stream.stop()
            self.stream.close()
            self.is_listening = False
            print("Audio engine stopped.")

    def get_chunk(self, timeout=0.1):
        try:
            return self.audio_queue.get(timeout=timeout)
        except:
            return None

    def get_buffer(self):
        """Drains the queue and returns all accumulated audio."""
        chunks = []
        while not self.audio_queue.empty():
            chunks.append(self.audio_queue.get())
        if chunks:
            return np.concatenate(chunks)
        return None