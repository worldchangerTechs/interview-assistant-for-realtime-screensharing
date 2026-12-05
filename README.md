<div align="center">

# 👻 intASS — Your Invisible AI Interview Copilot

**Real-time, screen-aware AI that whispers the perfect answer while you stay in the spotlight.**

`Windows` · `Local Whisper` · `Multi-LLM` · `Invisible to Screen Share`

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.12](https://img.shields.io/badge/python-3.12-blue.svg)](https://www.python.org/)
[![PRs Welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)](http://makeapullrequest.com)
[![Star this repo](https://img.shields.io/badge/⭐%20Star%20this%20repo-black?logo=github)](https://github.com/yourname/intASS)

</div>

---

## 🎯 The 10-second pitch

Interviews are high-pressure. **intASS** listens to the interviewer, reads your screen, and streams a crisp, professional answer in real time — through a sleek overlay that is **completely invisible to Zoom, Teams, Meet, Discord, and OBS**.

You don't copy questions. You don't alt-tab. You just **stay present and answer like a senior engineer.**

---

## ✨ Why people star it

| | |
|---|---|
| 👻 **Truly invisible** | Uses `SetWindowDisplayAffinity(WDA_EXCLUDEFROMCAPTURE)` — visible to *you*, invisible to *screen share*. |
| 🖥️ **Reads any region** | Drag a box anywhere on any monitor → OCR turns it into a question. |
| 🎙️ **Live voice coaching** | Local **Whisper** transcription with smart silence detection — no cloud audio. |
| 🧠 **Multi-LLM, zero lock-in** | Groq, NVIDIA, OpenAI, Gemini, Mistral, DeepSeek, local models — automatic failover. |
| ⚡ **Streams in ~1s** | Token-by-token answers, not a spinner. |
| 🪶 **Lightweight** | Runs on CPU, capped Whisper `base` model, O(1) audio buffering. |
| 🎨 **Beautiful UI** | A polished, frameless desktop app built with `pywebview`. |
| 🔒 **Private by default** | Local transcription + your own API keys. Nothing proxied. |

---

## 🚀 Quick start (60 seconds)

```powershell
# 1. Clone
git clone https://github.com/yourname/intASS.git
cd intASS

# 2. Create a virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 3. Install dependencies
pip install -r requirements.txt

# 4. Add your keys
copy .env.example .env   # then edit .env

# 5. Launch
python ghost_mode.py
```

> **Windows 10 2004+** required for screen-share invisibility.
> Install [Tesseract OCR](https://github.com/UB-Mannheim/tesseract/wiki) for screen reading.

---

## ⌨️ The workflow

1. **Click the screenshot button** → drag a box around the interviewer's question.
2. The text drops into the composer → **press Enter**.
3. A streamed, tailored answer appears instantly.
4. Or hit the **mic**, speak naturally, and let intASS capture the question for you.

---

## 🔌 Supported providers

Configure any of these in `.env` — intASS tries them in order and fails over automatically:

`Groq` · `NVIDIA` · `OpenAI` · `Google Gemini` · `Mistral` · `DeepSeek` · `SambaNova` · `Cerebras` · `Anthropic` · `Local (Ollama / LM Studio)`

```ini
LLM_ORDER=groq,nvidia,openai,gemini
GROQ_API_KEY=...
NVIDIA_API_KEY=...
OPENAI_API_KEY=...
```

---

## 🗂️ Project structure

```
intASS/
├── ghost_mode.py        # Ghost overlay + capture exclusion + region selector
├── ghost_backend.py     # LLM failover, Whisper mic, OCR, history, window control
├── ghost_ui.html        # The desktop UI (chat, voice, upload, history, settings)
├── requirements.txt
└── .env
```

---

## 🤝 Contributing

PRs are welcome! Whether it's a new provider, a UI polish, or a bug fix — fork it, branch it, ship it.

```bash
git checkout -b feature/my-awesome-thing
git commit -m "feat: my awesome thing"
git push origin feature/my-awesome-thing
```

---

## ⭐ Support

If intASS helped you land an interview or just made your day easier — **give it a star**. It genuinely helps others discover the project.

<div align="center">

**[⭐ Star on GitHub](https://github.com/yourname/intASS)** · **[🐛 Report a bug](https://github.com/yourname/intASS/issues)** · **[💡 Request a feature](https://github.com/yourname/intASS/issues)**

<sub>Built with ☕ by developers who've been in the hot seat.</sub>

</div>

---

## 📄 License

MIT — use it, ship it, make it yours.