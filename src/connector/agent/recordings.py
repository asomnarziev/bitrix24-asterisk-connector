import asyncio
import base64
from pathlib import Path


async def find_recording(root: Path, call_ref: str, wait: float = 10.0) -> Path | None:
    """FreePBX and Issabel both embed the Linkedid/Uniqueid in the recording filename."""
    deadline = asyncio.get_running_loop().time() + wait
    while True:
        matches = [p for p in root.rglob(f"*{call_ref}*") if p.is_file()]
        if matches:
            return max(matches, key=lambda p: p.stat().st_mtime)
        if asyncio.get_running_loop().time() >= deadline:
            return None
        await asyncio.sleep(1)


def encode(path: Path, max_bytes: int) -> str | None:
    if path.stat().st_size > max_bytes:
        return None
    return base64.b64encode(path.read_bytes()).decode()
