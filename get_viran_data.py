"""Wait for a Hugging Face login + granted access, then download the Viran starter dataset.

Prints one line per state change; exits when the download is done (or after ~40 minutes).
"""
import time
from pathlib import Path

from huggingface_hub import get_token, snapshot_download
from huggingface_hub.utils import GatedRepoError, HfHubHTTPError

REPO = "viran-ai/win-before-the-tender-drops"
DEST = Path(__file__).parent / "data" / "viran-hf"

last = None
deadline = time.time() + 4 * 3600
while time.time() < deadline:
    if not get_token():
        state = "waiting for Hugging Face login (hf auth login)"
    else:
        try:
            path = snapshot_download(REPO, repo_type="dataset", local_dir=str(DEST))
            files = sorted(str(p.relative_to(DEST)) for p in DEST.rglob("*.parquet"))
            print("DOWNLOADED", files, flush=True)
            break
        except GatedRepoError:
            state = "logged in, but access to the dataset is not granted yet (accept the terms on the dataset page)"
        except HfHubHTTPError as e:
            state = f"HTTP error: {str(e)[:120]}"
    if state != last:
        print(state, flush=True)
        last = state
    time.sleep(20)
else:
    print("TIMED OUT waiting for login/access", flush=True)
