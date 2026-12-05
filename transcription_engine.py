import numpy as np
import faster_whisper
from config import WHISPER_MODEL_SIZE, WHISPER_DEVICE, WHISPER_COMPUTE_TYPE

class TranscriptionEngine:
    def __init__(self):
        print(f"Loading Whisper model: {WHISPER_MODEL_SIZE}...")
        self.model = faster_whisper.WhisperModel(
            WHISPER_MODEL_SIZE,
            device=WHISPER_DEVICE,
            compute_type=WHISPER_COMPUTE_TYPE
        )
        print("Whisper model loaded.")

    def transcribe(self, audio_data):
        """
        Transcribes a numpy array of audio data.
        Expects float32 audio data at 16kHz.
        """
        if audio_data is None or len(audio_data) == 0:
            return ""
        
        # Convert float32 to int16 for Whisper
        audio_int16 = (audio_data * 32767).astype(np.int16)
        
        try:
            segments, info = self.model.transcribe(
                audio_int16,
                beam_size=5,
                language="en",  # Force English for interview context
                vad_filter=True,
                vad_parameters=dict(min_silence_duration_ms=500)
            )
            
            # Join segments into a single string
            text = " ".join([segment.text.strip() for segment in segments])
            return text
        except Exception as e:
            print(f"Transcription error: {e}")
            return ""