"""CANDIDATUS on Modal: the API, and a reader that runs only while resumes are waiting.

Run from the repo root; docs/DEPLOYMENT.md has the whole procedure:

    modal deploy deploy/modal_app.py
    modal run deploy/modal_app.py::manage --words "migrate"
"""

import shlex
from pathlib import Path
from typing import Any

import modal

ROOT = Path(__file__).resolve().parent.parent if modal.is_local() else Path("/app")
# Reading stops shortly before Modal would stop it.
READER_SECONDS = 4 * 3600

# With `enable_memory_snapshot`, Modal starts the API from a picture of its memory taken after these
# imports, which are most of what a cold start waits for.
app = modal.App("candidatus")
image = (
    modal.Image.debian_slim(python_version="3.12")
    .uv_sync(str(ROOT / "backend"), uv_version="0.10", extra_options="--no-dev")
    .env(
        {
            "CANDIDATUS_ENV": "modal",
            "CANDIDATUS_CONFIG_DIR": "/app/config",
            "PYTHONPATH": "/app/backend/src",
        }
    )
    .add_local_dir(ROOT / "config", "/app/config")
    .add_local_dir(ROOT / "backend" / "src", "/app/backend/src", ignore=["**/__pycache__"])
)
# Holds CANDIDATUS_DATABASE_URL, CANDIDATUS_VAULT_URL and CANDIDATUS_VAULT_TOKEN.
secrets = [modal.Secret.from_name("candidatus")]

with image.imports():
    from candidatus import hosted


@app.function(
    image=image,
    secrets=secrets,
    memory=1024,
    timeout=600,
    scaledown_window=300,
    max_containers=2,
    enable_memory_snapshot=True,
)
@modal.concurrent(max_inputs=40)
@modal.asgi_app(label="candidatus-api")
def api() -> Any:
    """Serve the API. It starts with the first visitor and stops after five quiet minutes."""
    return hosted.create_app(read_resumes.spawn)


# One at a time: the reader puts back resumes that an earlier one left halfway.
@app.function(
    image=image, secrets=secrets, memory=2048, timeout=READER_SECONDS + 600, max_containers=1
)
def read_resumes() -> None:
    """Read waiting resumes until none are left."""
    from candidatus import worker

    worker.drain(READER_SECONDS)


@app.function(image=image, secrets=secrets, timeout=1800)
def manage(words: str) -> None:
    """Run the app's command line, such as "migrate" or "sign-in-link someone@example.com".

    Args:
        words: The command and its arguments.
    """
    import sys

    from candidatus import cli

    sys.argv = ["candidatus", *shlex.split(words)]
    cli.main()
