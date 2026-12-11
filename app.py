"""Hugging Face Space entry point: FastAPI API + Gradio UI in one process."""
import os

import gradio as gr
import uvicorn

PORT = int(os.getenv("PORT", "7860"))
os.environ.setdefault("API_URL", f"http://127.0.0.1:{PORT}")  # UI calls the API in this same process

import store  # noqa: E402
from main import app as api  # noqa: E402
from ui import demo  # noqa: E402

try:  # ZeroGPU Spaces refuse to start without a @spaces.GPU function; never called
    import spaces

    @spaces.GPU
    def _gpu_noop():
        return None
except ImportError:
    pass

store.init_db()
app = gr.mount_gradio_app(api, demo, path="/")  # API routes keep priority; UI served at /

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=PORT)
