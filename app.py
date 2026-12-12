"""Hugging Face Gradio Server entrypoint for the synthetic clinic application."""
from __future__ import annotations

import os
os.environ.setdefault("GRADIO_SSR_MODE", "false")
import json

import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import gradio as gr
import httpx
import spaces
from fastapi import Request
from fastapi.responses import JSONResponse, Response


PROJECT_ROOT = Path(__file__).resolve().parent
SPACE_PORT = int(os.environ.get("PORT", "7860"))
BACKEND_PORT = int(os.environ.get("CLINIC_BACKEND_PORT", "8765"))
BACKEND_URL = f"http://127.0.0.1:{BACKEND_PORT}"
OLLAMA_URL = "http://127.0.0.1:11434"
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "llama3.2").strip() or "llama3.2"
_OLLAMA_PROCESS: subprocess.Popen | None = None
_BACKEND_PROCESS: subprocess.Popen | None = None
_HOP_BY_HOP_HEADERS = {
    "connection", "content-encoding", "content-length", "keep-alive",
    "proxy-authenticate", "proxy-authorization", "te", "trailers",
    "transfer-encoding", "upgrade",
}

demo = gr.Server(title="Agentic Patient Management System")


def _start_ollama() -> None:
    """Install Ollama when needed, start its local CPU server, and preload the chat model."""
    global _OLLAMA_PROCESS
    ollama = shutil.which("ollama")
    if not ollama:
        installer_request = urllib.request.Request(
            "https://ollama.com/install.sh",
            headers={"User-Agent": "PatientManagementSystem-HF-Space"},
        )
        try:
            with urllib.request.urlopen(installer_request, timeout=30) as response:
                installer = response.read(1_000_001)
            if len(installer) > 1_000_000:
                raise RuntimeError("The Ollama installer response was unexpectedly large.")
            subprocess.run(["sh"], input=installer, check=True, timeout=600)
        except (OSError, subprocess.SubprocessError, urllib.error.URLError) as error:
            raise RuntimeError("Could not install Ollama in the Hugging Face container.") from error
        ollama = shutil.which("ollama")
    if not ollama:
        raise RuntimeError("Ollama installation finished without an ollama executable.")

    ollama_environment = os.environ.copy()
    ollama_environment.update({
        "OLLAMA_HOST": "127.0.0.1:11434",
        "OLLAMA_MODELS": "/tmp/ollama/models",
        "OLLAMA_KEEP_ALIVE": "15m",
        "OLLAMA_NUM_PARALLEL": "1",
        "OLLAMA_NO_CLOUD": "1",
        "OLLAMA_LLM_LIBRARY": "cpu",
    })
    Path(ollama_environment["OLLAMA_MODELS"]).mkdir(parents=True, exist_ok=True)
    _OLLAMA_PROCESS = subprocess.Popen([ollama, "serve"], env=ollama_environment)
    tags_url = f"{OLLAMA_URL}/api/tags"
    deadline = time.monotonic() + 120
    models: list[str] = []
    while time.monotonic() < deadline:
        if _OLLAMA_PROCESS.poll() is not None:
            raise RuntimeError("The Ollama service stopped during startup.")
        try:
            with urllib.request.urlopen(tags_url, timeout=2) as response:
                data = json.loads(response.read(1_000_001).decode("utf-8"))
            models = [
                str(item.get("name", ""))
                for item in data.get("models", [])
                if isinstance(item, dict)
            ]
            break
        except (OSError, urllib.error.URLError, ValueError):
            time.sleep(0.5)
    else:
        raise RuntimeError("Ollama did not become ready within 120 seconds.")

    installed = OLLAMA_MODEL in models or (
        ":" not in OLLAMA_MODEL and OLLAMA_MODEL + ":latest" in models
    )
    if not installed:
        print(f"Downloading Ollama model {OLLAMA_MODEL}; first startup may take several minutes.", flush=True)
        try:
            subprocess.run(
                [ollama, "pull", OLLAMA_MODEL],
                env=ollama_environment,
                check=True,
                timeout=1800,
            )
        except (OSError, subprocess.SubprocessError) as error:
            raise RuntimeError(f"Could not download Ollama model {OLLAMA_MODEL}.") from error


def _stop_ollama() -> None:
    global _OLLAMA_PROCESS
    if _OLLAMA_PROCESS is None or _OLLAMA_PROCESS.poll() is not None:
        return
    _OLLAMA_PROCESS.terminate()
    try:
        _OLLAMA_PROCESS.wait(timeout=10)
    except subprocess.TimeoutExpired:
        _OLLAMA_PROCESS.kill()
        _OLLAMA_PROCESS.wait(timeout=5)


def _start_backend() -> None:
    global _BACKEND_PROCESS
    environment = os.environ.copy()
    environment.update({
        "HOST": "127.0.0.1",
        "PORT": str(BACKEND_PORT),
        "HF_SPACE": "true",
        "OPEN_BROWSER": "false",
        "OLLAMA_HOST": OLLAMA_URL,
        "OLLAMA_MODEL": OLLAMA_MODEL,
    })
    environment.setdefault("CLINIC_DEMO_DB", "/tmp/patient-management-demo.sqlite3")
    _BACKEND_PROCESS = subprocess.Popen(
        [sys.executable, "-m", "Backend.server"],
        cwd=PROJECT_ROOT,
        env=environment,
    )

    health_url = f"{BACKEND_URL}/health"
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if _BACKEND_PROCESS.poll() is not None:
            raise RuntimeError("The clinic API process stopped during startup.")
        try:
            with urllib.request.urlopen(health_url, timeout=1) as response:
                if response.status == 200:
                    return
        except (OSError, urllib.error.URLError):
            time.sleep(0.25)
    _stop_backend()
    raise RuntimeError("The clinic API did not become ready within 30 seconds.")


def _stop_backend() -> None:
    global _BACKEND_PROCESS
    if _BACKEND_PROCESS is None or _BACKEND_PROCESS.poll() is not None:
        return
    _BACKEND_PROCESS.terminate()
    try:
        _BACKEND_PROCESS.wait(timeout=5)
    except subprocess.TimeoutExpired:
        _BACKEND_PROCESS.kill()
        _BACKEND_PROCESS.wait(timeout=5)


@spaces.GPU(duration=1)
def _zerogpu_compatibility_marker() -> str:
    """No-op marker function used only to register ZeroGPU support."""
    return "ready"


@demo.api(name="zerogpu_compatibility_marker", api_visibility="private")
def zerogpu_compatibility_marker() -> str:
    """Register a hidden Gradio API that calls the ZeroGPU marker."""
    return _zerogpu_compatibility_marker()


async def _proxy_to_clinic(request: Request) -> Response:
    path = request.url.path
    query = request.url.query
    target = f"{BACKEND_URL}{path}" + (f"?{query}" if query else "")

    forwarded_headers = {
        name: value for name, value in request.headers.items()
        if name.lower() not in _HOP_BY_HOP_HEADERS and name.lower() != "host"
    }
    if request.headers.get("host"):
        forwarded_headers["host"] = request.headers["host"]

    try:
        slow_ai_request = (
            path == "/api/patient/ai/chat"
            or path == "/api/reports/generate"
            or path.startswith("/api/ai/")
        )
        async with httpx.AsyncClient(timeout=360 if slow_ai_request else 60) as client:
            upstream = await client.request(
                request.method,
                target,
                headers=forwarded_headers,
                content=await request.body(),
            )
    except httpx.RequestError:
        return JSONResponse(
            {"error": "The clinic application backend is unavailable."},
            status_code=502,
        )

    response = Response(content=upstream.content, status_code=upstream.status_code)
    response.raw_headers = [
        (name.lower().encode("latin-1"), value.encode("latin-1"))
        for name, value in upstream.headers.multi_items()
        if name.lower() not in _HOP_BY_HOP_HEADERS
    ]
    response.headers["content-length"] = str(len(upstream.content))
    return response


@demo.get("/")
async def proxy_root(request: Request) -> Response:
    return await _proxy_to_clinic(request)


@demo.get("/index.html")
async def proxy_index(request: Request) -> Response:
    return await _proxy_to_clinic(request)


@demo.get("/app.js")
async def proxy_javascript(request: Request) -> Response:
    return await _proxy_to_clinic(request)


@demo.get("/styles.css")
async def proxy_stylesheet(request: Request) -> Response:
    return await _proxy_to_clinic(request)


@demo.get("/mermaid.min.js")
async def proxy_mermaid_renderer(request: Request) -> Response:
    return await _proxy_to_clinic(request)


@demo.get("/workflow.mmd")
async def proxy_workflow_diagram(request: Request) -> Response:
    return await _proxy_to_clinic(request)


@demo.get("/health")
async def proxy_health(request: Request) -> Response:
    return await _proxy_to_clinic(request)


@demo.api_route("/api/{api_path:path}", methods=["GET", "POST", "DELETE", "OPTIONS"])
async def proxy_clinic_api(request: Request, api_path: str) -> Response:
    return await _proxy_to_clinic(request)


def main() -> None:
    try:
        _start_ollama()
        _start_backend()
        demo.launch(
            server_name="0.0.0.0",
            server_port=SPACE_PORT,
        )
    finally:
        _stop_backend()
        _stop_ollama()


if __name__ == "__main__":
    main()
