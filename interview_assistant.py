# import numpy as np
# import sounddevice as sd
# import faster_whisper
# import time
# import threading
# from queue import Queue
# import mss
# from PIL import Image
# import pytesseract
# import openai
# import os

# # --- Configuration ---
# # Set your OpenAI API key here
# os.environ['OPENAI_API_KEY'] = 'sk-your-api-key-here'

# # Audio Settings
# SAMPLE_RATE = 16000
# CHUNK_SIZE = 1024
# CHANNELS = 1

# # LLM Settings
# LLM_MODEL = "gpt-4o"

# class InterviewAssistant:
#     def __init__(self):
#         # Initialize Whisper for transcription
#         self.model = faster_whisper.WhisperModel("large-v3", device="auto", compute_type="auto")
        
#         # Initialize OpenAI Client
#         self.client = openai.OpenAI()
        
#         # Queue for audio chunks
#         self.audio_queue = Queue()
        
#         # State management
#         self.current_transcript = ""
#         self.is_listening = False
#         self.screen_context = ""
        
#         # Start the audio listener
#         self.start_listener()

#     def start_listener(self):
#         """Starts a background thread to capture system audio."""
#         def audio_callback(indata, frames, time, status):
#             if status:
#                 print(status)
#             # Convert to numpy array and queue
#             self.audio_queue.put(indata.copy())

#         # Use the default input device (usually your microphone, but you want 
#         # 'loopback' to hear the interviewer. On Windows, use 'Stereo Mix' 
#         # or enable 'Listen to this device' in Sound Settings to route 
#         # system audio to input, OR use a virtual audio cable like VB-Cable)
#         # For this demo, we assume 'Stereo Mix' is set as default input.
#         sd.InputStream(
#             samplerate=SAMPLE_RATE,
#             blocksize=CHUNK_SIZE,
#             channels=CHANNELS,
#             callback=audio_callback,
#             dtype='float32'
#         )

#     def get_screen_text(self):
#         """Captures the screen and extracts text using OCR."""
#         with mss.mss() as sct:
#             # Capture the primary monitor
#             monitor = sct.monitors[1]
#             img = sct.grab(monitor)
#             img = Image.frombytes("RGB", img.size, img.bgra, "raw", "BGRX")
            
#             # OCR the image
#             text = pytesseract.image_to_string(img)
#             return text.strip()

#     def transcribe_chunk(self, audio_data):
#         """Transcribes a chunk of audio using Whisper."""
#         # Convert float32 to int16 for Whisper
#         audio_int16 = (audio_data * 32767).astype(np.int16)
        
#         # Whisper expects a list of segments
#         segments, info = self.model.transcribe(audio_int16, beam_size=5)
        
#         # Join segments into a string
#         text = " ".join([segment.text for segment in segments])
#         return text.strip()

#     def process_question(self, question, context=""):
#         """Sends the question and context to the LLM for an answer."""
#         prompt = f"""
# You are a senior software engineer in a high-stakes job interview. 
# The interviewer just asked you this:

# "{question}"

# Here is the current context from my screen (code, notes, or diagrams):
# {context}

# Provide a concise, professional, and technically accurate answer that I can read out loud. 
# Keep it under 3 sentences. Focus on the key technical concept.
# """
        
#         try:
#             response = self.client.chat.completions.create(
#                 model=LLM_MODEL,
#                 messages=[
#                     {"role": "system", "content": "You are an expert interview coach."},
#                     {"role": "user", "content": prompt}
#                 ],
#                 temperature=0.7
#             )
#             return response.choices[0].message.content
#         except Exception as e:
#             return f"Error generating answer: {str(e)}"

#     def process_turn(self):
#         """Main loop to process audio and generate answers."""
#         if not self.is_listening:
#             return

#         # Wait for audio to accumulate
#         if self.audio_queue.empty():
#             return

#         # Get the latest chunk (in a real app, you'd buffer for silence detection)
#         audio_chunk = self.audio_queue.get()
        
#         # Transcribe
#         transcript = self.transcribe_chunk(audio_chunk)
        
#         if transcript and len(transcript) > 5: # Ignore very short/noise
#             self.current_transcript += " " + transcript
            
#             # Optional: Grab screen context if the question seems technical
#             context = self.get_screen_text() if "code" in self.current_transcript.lower() or "bug" in self.current_transcript.lower() else ""
            
#             # Generate Answer
#             answer = self.process_question(self.current_transcript, context)
            
#             # Update UI with the answer
#             self.update_ui(answer, self.current_transcript)
            
#             # Reset transcript for next question
#             self.current_transcript = ""

#     def update_ui(self, answer, question):
#         """Sends data to the UI thread."""
#         # In a full app, you'd use a thread-safe method to update the Tkinter widget
#         print(f"--- QUESTION ---\n{question}")
#         print(f"--- ANSWER ---\n{answer}\n")

#     def start_processing_loop(self):
#         """Runs the processing loop in a separate thread."""
#         def loop():
#             while self.is_listening:
#                 self.process_turn()
#                 time.sleep(0.5) # Check every 0.5s
#         threading.Thread(target=loop, daemon=True).start()

#     def start(self):
#         """Starts the assistant."""
#         self.is_listening = True
#         self.start_processing_loop()

#     def stop(self):
#         """Stops the assistant."""
#         self.is_listening = False

# # --- UI (Tkinter Overlay) ---
# import tkinter as tk

# class InterviewUI:
#     def __init__(self, assistant):
#         self.assistant = assistant
#         self.root = tk.Tk()
#         self.root.title("AI Interview Assistant")
#         self.root.geometry("800x600")
        
#         # Make window always on top
#         self.root.attributes('-topmost', True)
        
#         # Make window semi-transparent (Windows specific)
#         # 0.8 is 80% opaque
#         self.root.attributes('-alpha', 0.9)

#         # Text Area
#         self.text_area = tk.Text(self.root, wrap='word', font=('Segoe UI', 14))
#         self.text_area.pack(fill='both', expand=True, padx=10, pady=10)
        
#         # Buttons
#         btn_frame = tk.Frame(self.root)
#         btn_frame.pack(pady=5)
        
#         tk.Button(btn_frame, text="Start/Stop Listening", command=self.toggle_listening).pack(side='left', padx=5)
#         tk.Button(btn_frame, text="Exit", command=self.root.quit).pack(side='left', padx=5)
        
#         # Start the assistant
#         self.assistant.start()
        
#         self.root.mainloop()

#     def toggle_listening(self):
#         if self.assistant.is_listening:
#             self.assistant.stop()
#             self.text_area.insert(tk.END, "\n--- LISTENING STOPPED ---\n")
#         else:
#             self.assistant.start()
#             self.text_area.insert(tk.END, "\n--- LISTENING STARTED ---\n")

#     def update_display(self, answer, question):
#         """Thread-safe update of the text area."""
#         def _update():
#             self.text_area.insert(tk.END, f"\n🎤 Interviewer: {question}\n\n📝 Suggested Answer:\n{answer}\n" + "-"*40 + "\n")
#             self.text_area.see(tk.END)
        
#         self.root.after(0, _update)

# # Hook up the UI update method
# def main():
#     assistant = InterviewAssistant()
    
#     # Monkey-patch the update_ui method to use the Tkinter queue
#     original_update = assistant.update_ui
#     def new_update(answer, question):
#         # This will be called from the processing thread
#         # We need a reference to the UI instance, which we'll set up below
#         pass
        
#     # For simplicity in this example, we'll just print to console 
#     # and use a global variable if needed, but the Tkinter class above 
#     # is ready to accept updates if you refactor slightly.
    
#     # Let's run the UI
#     ui = InterviewUI(assistant)
    
#     # We need to connect the assistant's update_ui to the UI's update_display
#     # We'll do this by overriding the method after instantiation
#     assistant.update_ui = lambda ans, q: ui.update_display(ans, q)

# if __name__ == "__main__":
#     main()