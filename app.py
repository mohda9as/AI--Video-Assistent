import os
import tempfile

import streamlit as st
from dotenv import load_dotenv

load_dotenv()

from utils.audio_processor import process_input
from core.transcriber import transcribe_all
from core.summarizer import summarize, generate_title, get_llm
from core.rag_engine import build_rag_chain, ask_question

st.set_page_config(page_title="ClipMind", page_icon="assets/icon.png", layout="wide")

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Space+Grotesk:wght@400;500;700&display=swap');
.stApp {background:#0e100d;}
.stApp h1, .stApp h2, .stApp h3, .stApp p, .stApp li, .stApp input, .stApp button {font-family:'Space Grotesk',sans-serif;}
header[data-testid="stHeader"] {background:transparent;}
.block-container {max-width:1150px; padding-top:3rem;}
.brand {display:flex; flex-wrap:wrap; align-items:center; gap:8px 16px;}
.logo {font-size:36px; font-weight:700; color:#c6f135;}
.logo span {color:#ffffff;}
.tag {font-size:16px; color:#b9c0b0; border-left:2px solid #3a4034; padding-left:16px;}
.hero {text-align:center; padding:12vh 0 24px;}
.stApp .hero h1 {font-size:clamp(40px,6vw,64px); color:#c6f135;}
.hero h1 a {display:none;}
.hero p {font-size:19px; color:#b9c0b0;}
.hero p span {animation:type .01s both;}
@keyframes type {from {opacity:0;} to {opacity:1;}}
@media (prefers-reduced-motion:reduce) {.hero p span {animation:none !important;}}
button[kind^="primary"], button[kind^="primary"] p {background:#c6f135; color:#0e100d; border:0; font-weight:700;}
button[kind^="primary"]:active, button[kind^="primary"]:active p {background:#ffffff !important; color:#0e100d !important;}
</style>
""", unsafe_allow_html=True)

# Home page only: link box, language and Analyse inside one box
SEARCH_BOX_CSS = """
<style>
[data-testid="stForm"] {max-width:850px; margin:0 auto; padding:8px; border:1px solid #3a4034; border-radius:18px; background:#161914;}
[data-testid="stForm"] [data-testid="stTextInput"] div[data-baseweb="input"],
[data-testid="stForm"] [data-testid="stTextInput"] div[data-baseweb="base-input"],
[data-testid="stForm"] [data-testid="stTextInput"] input {background:transparent; border-color:transparent;}
[data-testid="stForm"] div[data-baseweb="select"] > div {background:#23281f; border-color:transparent;}
[data-testid="InputInstructions"] {display:none;}
</style>
"""

st.session_state.setdefault("result", None)
st.session_state.setdefault("chat", [])


def is_youtube(source):
    return source.startswith("http") and ("youtube.com" in source or "youtu.be" in source)


def youtube_transcript(url):
    # Gemini reads public YouTube videos from the link, so nothing is downloaded
    from google import genai

    client = genai.Client()
    interaction = client.interactions.create(
        model=os.getenv("GEMINI_MODEL", "gemini-3.8-flash"),
        input=[
            {"type": "video", "uri": url},
            {
                "type": "text",
                "text": "Write a full transcript of the speech in this video, in English. "
                "Translate any Hindi speech into English. Return only the transcript.",
            },
        ],
    )
    if not interaction.output_text:
        raise ValueError("Gemini returned no transcript for this video.")
    return interaction.output_text


def analyse(source, language):
    if is_youtube(source):
        transcript = youtube_transcript(source)
    else:
        transcript = transcribe_all(process_input(source), language)
    summary = get_llm().invoke('Write a detailed summary in 250 to 400 words, with short headings and bullet points. Use only this transcript: ' + transcript).content if len(transcript) < 20000 else summarize(transcript)
    takeaways = get_llm().invoke(
        "List the 5 most important takeaways as short bullet points. "
        "Use only this summary:\n\n" + summary
    ).content
    return {
        "title": generate_title(transcript),
        "summary": summary,
        "takeaways": takeaways,
        "transcript": transcript,
        "rag_chain": build_rag_chain(transcript),
    }


def typed(text):
    return "".join(
        f'<span style="animation-delay:{0.3 + i * 0.045:.2f}s">{ch}</span>'
        for i, ch in enumerate(text)
    )


st.markdown(
    '<div class="brand"><div class="logo">Clip<span>Mind</span></div>'
    '<div class="tag">AI Video Summariser</div></div>',
    unsafe_allow_html=True,
)
r = st.session_state.result

if r is None:
    st.markdown(SEARCH_BOX_CSS, unsafe_allow_html=True)
    line = "Paste a video, get the key points, then ask it anything."
    st.markdown(
        '<div class="hero"><h1>Watch less, Know more.</h1>'
        f'<p aria-label="{line}">{typed(line)}</p></div>',
        unsafe_allow_html=True,
    )
    with st.form("video"):
        c1, clip, c2, c3 = st.columns([4.4, 0.8, 1.6, 1.3], vertical_alignment="center")
        source = c1.text_input(
            "Video link or file path",
            placeholder="YouTube link ya file path",
            label_visibility="collapsed",
        )
        language = c2.selectbox(
            "Video language", ["English", "Hinglish"], label_visibility="collapsed"
        )
        go = c3.form_submit_button("Analyse", type="primary", use_container_width=True)
        with clip.popover("📎", help="Upload a video or audio file"):
            upload = st.file_uploader(
                "Upload a video or audio file",
                type=["mp4", "mkv", "mov", "webm", "mp3", "wav", "m4a"],
            )

    if go:
        if upload is None and not source.strip():
            st.warning("Paste a video link or upload a file first.")
        else:
            path = None
            try:
                if upload is not None:
                    suffix = os.path.splitext(upload.name)[1]
                    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as f:
                        f.write(upload.getbuffer())
                        path = f.name
                with st.spinner("Watching your video. This can take a few minutes."):
                    st.session_state.result = analyse(path or source.strip(), language.lower())
                st.rerun()
            except Exception as e:
                st.error(f"Could not analyse this video: {e}")
            finally:
                if path and os.path.exists(path):
                    os.remove(path)
else:
    top, new = st.columns([5, 1], vertical_alignment="center")
    top.title(r["title"])
    if new.button("New video", use_container_width=True):
        st.session_state.result = None
        st.session_state.chat = []
        st.rerun()

    left, right = st.columns([1.4, 1], gap="large")
    with left.container(border=True):
        t1, t2, t3 = st.tabs(["Summary", "Key takeaways", "Transcript"])
        t1.markdown(r["summary"])
        t2.markdown(r["takeaways"])
        with t3.container(height=420):
            st.write(r["transcript"])

    with right.container(border=True):
        st.subheader("Ask ClipMind")
        messages = st.container(height=340)
        with st.form("ask", clear_on_submit=True, border=False):
            question = st.text_input("Your question", placeholder="Ask about this video")
            send = st.form_submit_button("Send", type="primary")

        if send and question.strip():
            try:
                with st.spinner("Thinking..."):
                    answer = ask_question(r["rag_chain"], question.strip())
                st.session_state.chat += [("user", question.strip()), ("assistant", answer)]
            except Exception as e:
                st.error(f"Could not answer: {e}")

        for role, text in st.session_state.chat:
            messages.chat_message(role).markdown(text)