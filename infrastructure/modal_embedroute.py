"""Deploy EmbedRoute (zero-CUDA Rust + wgpu server) on Modal Serverless T4 GPU.

Usage (one-time setup):
    pip install modal
    modal setup
    modal run infrastructure/modal_embedroute.py::download_models
    modal deploy infrastructure/modal_embedroute.py

Copy the printed HTTPS URL into Render's EMBEDROUTE_URL environment variable
(and optionally create a Modal secret named 'embedroute-secret' with
EMBEDROUTE_API_KEY matching Render's EMBEDROUTE_API_KEY).
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import modal

APP_NAME = "embedroute-gpu"
VOLUME_NAME = "embedroute-models"
MODELS_DIR = "/models"
PORT = 8080
EMBEDROUTE_SRC = os.environ.get("EMBEDROUTE_SRC_DIR", r"D:\EmbedRoute")

models_vol = modal.Volume.from_name(VOLUME_NAME, create_if_missing=True)

# 1) Lightweight helper image to fetch weights directly from Hugging Face into the Modal Volume.
dl_image = modal.Image.debian_slim(python_version="3.12").pip_install("huggingface_hub>=0.24")

# 2) EmbedRoute runtime image (multi-stage Rust + wgpu build + Vulkan NVIDIA driver capability).
#    Zero CUDA runtime installed: wgpu talks to the T4 GPU strictly over Vulkan.
server_image = (
    modal.Image.from_dockerfile(
        path=str(Path(EMBEDROUTE_SRC) / "Dockerfile"),
        context_dir=EMBEDROUTE_SRC,
        add_python="3.12",
    )
    .apt_install("vulkan-tools")
    .env(
        {
            # Critical: expose Vulkan graphics/compute driver capabilities inside Modal GPU containers.
            "NVIDIA_DRIVER_CAPABILITIES": "compute,graphics,utility",
            "EMBEDROUTE_HTTP_ADDR": f"0.0.0.0:{PORT}",
            "EMBEDROUTE_ROUTES": "/app/examples/routes.json",
            "EMBEDROUTE_MODELS_DIR": MODELS_DIR,
            "EMBEDROUTE_REQUEST_TIMEOUT_MS": "180000",
        }
    )
)

app = modal.App(APP_NAME)


@app.function(image=dl_image, volumes={MODELS_DIR: models_vol}, timeout=900)
def download_models() -> dict:
    """Download bge-small-en-v1.5 (384d) and Qwen2.5-0.5B-Instruct into the Modal Volume."""
    from huggingface_hub import hf_hub_download

    bge_dir = Path(MODELS_DIR) / "bge-small-en-v1.5"
    bge_dir.mkdir(parents=True, exist_ok=True)
    for fname in ("model.safetensors", "vocab.txt"):
        target = bge_dir / fname
        if not target.exists():
            hf_hub_download(
                repo_id="BAAI/bge-small-en-v1.5",
                filename=fname,
                local_dir=str(bge_dir),
            )

    qwen_dir = Path(MODELS_DIR) / "Qwen2.5-0.5B-Instruct"
    qwen_dir.mkdir(parents=True, exist_ok=True)
    for fname in ("config.json", "model.safetensors", "tokenizer.json"):
        target = qwen_dir / fname
        if not target.exists():
            hf_hub_download(
                repo_id="Qwen/Qwen2.5-0.5B-Instruct",
                filename=fname,
                local_dir=str(qwen_dir),
            )

    models_cfg = [
        {
            "id": "Qwen2.5-0.5B-Instruct",
            "model_path": str(qwen_dir / "model.safetensors"),
            "config_path": str(qwen_dir / "config.json"),
            "precision": "i8",
        }
    ]
    cfg_path = Path(MODELS_DIR) / "models.json"
    cfg_path.write_text(json.dumps(models_cfg, indent=2), encoding="utf-8")

    models_vol.commit()
    return {
        "bge_files": sorted(p.name for p in bge_dir.iterdir()),
        "qwen_files": sorted(p.name for p in qwen_dir.iterdir()),
        "models_config": str(cfg_path),
    }


@app.function(
    image=server_image,
    gpu="T4",
    volumes={MODELS_DIR: models_vol},
    # Scale to zero after 5 min idle -> $0 idle cost; cap at 1 container to protect free credits.
    min_containers=0,
    max_containers=1,
    scaledown_window=300,
    timeout=300,
)
@modal.concurrent(max_inputs=16)
@modal.web_server(PORT, startup_timeout=180)
def serve() -> None:
    """Launch EmbedRoute server bound to 0.0.0.0:8080 on a Modal NVIDIA T4 GPU via Vulkan."""
    models_vol.reload()

    env = os.environ.copy()
    env["EMBEDROUTE_HTTP_ADDR"] = f"0.0.0.0:{PORT}"
    env["EMBEDROUTE_MODEL"] = f"{MODELS_DIR}/bge-small-en-v1.5/model.safetensors"
    env["EMBEDROUTE_VOCAB"] = f"{MODELS_DIR}/bge-small-en-v1.5/vocab.txt"
    env["EMBEDROUTE_ROUTES"] = "/app/examples/routes.json"
    env["EMBEDROUTE_MODELS_CONFIG"] = f"{MODELS_DIR}/models.json"
    env["EMBEDROUTE_MODELS_DIR"] = MODELS_DIR
    env["EMBEDROUTE_PRECISION"] = "f16"
    env["EMBEDROUTE_REQUEST_TIMEOUT_MS"] = "180000"

    # Log Vulkan GPU visibility once on cold start for easy verification in Modal logs.
    try:
        subprocess.run(["vulkaninfo", "--summary"], check=False, env=env)
    except FileNotFoundError:
        pass

    subprocess.Popen(
        ["/usr/local/bin/embedroute-server", "serve"],
        env=env,
    )
