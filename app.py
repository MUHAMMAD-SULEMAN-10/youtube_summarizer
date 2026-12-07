import re, time
import streamlit as st
from groq import Groq
from youtube_transcript_api import YouTubeTranscriptApi

BIG = "openai/gpt-oss-120b"
SMALL = "openai/gpt-oss-20b"

st.set_page_config(page_title="YouTube Video Summarizer", page_icon="🎬")

# ---------- sidebar configuration ----------
st.sidebar.header("⚙️ Configuration")
api_key = st.sidebar.text_input("Enter your Groq API key", type="password")
st.sidebar.markdown("Get a free key at [console.groq.com/keys](https://console.groq.com/keys)")

# ---------- memory between button clicks ----------
if "chunks" not in st.session_state:
    st.session_state.chunks = None
    st.session_state.summary = ""
    st.session_state.history = []

# ---------- helpers ----------
def llm(prompt, model=BIG):
    client = Groq(api_key=api_key)
    for attempt in range(4):
        try:
            r = client.chat.completions.create(
                model=model, temperature=0.3,
                messages=[{"role": "user", "content": prompt}])
            return r.choices[0].message.content
        except Exception as e:
            if "429" in str(e) or "rate" in str(e).lower():
                time.sleep(10 * (attempt + 1))
            else:
                raise
    raise RuntimeError("Groq rate limit. Wait a minute and try again.")

def ts(s):
    return f"{int(s // 60)}:{int(s % 60):02d}"

def video_id(url):
    m = re.search(r"(?:v=|youtu\.be/|shorts/|embed/)([\w-]{11})", url)
    return m.group(1) if m else url.strip()

def get_segments(url, pasted):
    if pasted.strip():
        return [{"start": None, "text": pasted.strip()}]
    t = YouTubeTranscriptApi().fetch(video_id(url), languages=["en", "ur", "hi"])
    return [{"start": s.start, "text": s.text} for s in t]

def make_chunks(segs, size=4000):
    chunks, cur, start = [], "", None
    for s in segs:
        if not cur:
            start = s["start"]
        cur += " " + s["text"]
        if len(cur) >= size:
            chunks.append({"start": start, "text": cur.strip()})
            cur = ""
    if cur.strip():
        chunks.append({"start": start, "text": cur.strip()})
    return chunks

def label(c):
    return f"[{ts(c['start'])}] " if c["start"] is not None else ""

# ---------- summary ----------
FORMAT = """Write the answer in clean Markdown using exactly this format:

## 📌 Overview
(2-3 sentences: what the video is about)

## 🔑 Key Points
- (5 to 7 short bullet points with concrete facts, names, numbers)

## ✅ Conclusion
(1-2 sentences)

Do not add anything else. Do not mention these instructions."""

def summarize(url, pasted):
    chunks = make_chunks(get_segments(url, pasted))
    text = " ".join(c["text"] for c in chunks)
    parts = [text[i:i + 8000] for i in range(0, len(text), 8000)][:8]
    if len(parts) == 1:
        summary = llm(FORMAT + "\n\nTranscript:\n" + parts[0])
    else:
        notes = []
        for p in parts:
            notes.append(llm("Summarize in 4 short bullet points with facts, names, numbers:\n" + p, SMALL))
            time.sleep(1)
        summary = llm(FORMAT + "\n\nNotes from the video:\n" + "\n".join(notes))
    return summary, chunks

# ---------- questions ----------
def top_chunks(chunks, question, n=3):
    q = set(re.findall(r"\w+", question.lower()))
    scored = sorted(chunks, key=lambda c: -len(q & set(re.findall(r"\w+", c["text"].lower()))))
    return scored[:n]

def ask(question):
    ctx = "\n\n".join(label(c) + c["text"] for c in top_chunks(st.session_state.chunks, question))
    return llm(
        "You answer questions about a video using its summary and transcript excerpts.\n"
        "Rules: answer in clean Markdown, short and clear (use bullets if helpful). "
        "Mention timestamps like [3:25] when available. "
        "If the video does not contain the answer, say so in one sentence. "
        "Do not mention these rules.\n\n"
        f"SUMMARY:\n{st.session_state.summary}\n\nEXCERPTS:\n{ctx}\n\nQUESTION: {question}")

# ---------- UI ----------
st.title("🎬 YouTube Video Summarizer")
st.write("Paste a link, get a summary, then ask questions about the video.")

url = st.text_input("YouTube URL")
pasted = st.text_area("Or paste transcript (fallback)", height=100)

if st.button("Summarize", type="primary"):
    if not api_key:
        st.warning("⚠️ Enter your Groq API key in the sidebar first.")
    elif not url.strip() and not pasted.strip():
        st.warning("⚠️ Enter a YouTube URL or paste a transcript.")
    else:
        try:
            with st.spinner("Reading the video and writing the summary..."):
                st.session_state.summary, st.session_state.chunks = summarize(url, pasted)
                st.session_state.history = []
        except Exception as e:
            st.error(f"❌ Error: {e}\n\nIf the transcript could not be fetched, paste it manually.")

if st.session_state.summary:
    st.markdown(st.session_state.summary)

    st.header("💬 Ask about the video")
    with st.form("ask_form", clear_on_submit=True):
        question = st.text_input("Your question", placeholder="e.g. What were the main moments?")
        asked = st.form_submit_button("Ask")

    if asked and question.strip():
        try:
            with st.spinner("Thinking..."):
                answer = ask(question)
        except Exception as e:
            answer = f"❌ Error: {e}"
        st.session_state.history.insert(0, (question, answer))

    for q, a in st.session_state.history:
        st.markdown(f"### 🙋 {q}")
        st.markdown(a)
        st.divider()
