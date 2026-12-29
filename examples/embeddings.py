"""Optional adapter. Use a trusted local sentence-transformers model directory only."""
import json
import os
from pathlib import Path
import sys

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
path = Path(os.environ["PB_MODEL"]).resolve(strict=True)
if not path.is_dir():
    raise ValueError("PB_MODEL must point to a directory")
from sentence_transformers import SentenceTransformer

model = SentenceTransformer(str(path), local_files_only=True, trust_remote_code=False)
texts = json.load(sys.stdin.buffer)
vectors = model.encode(texts, normalize_embeddings=True, show_progress_bar=False)
json.dump(vectors.tolist(), sys.stdout, allow_nan=False)
