"""Save FLUX.2 klein base 4B once as this notebook's output (ML.txt 4.18).

Later notebooks attach this one with "kernel_sources" and load the weights from Kaggle's disk instead of
downloading them from Hugging Face every run (unauthenticated, slow; user 2026-11-29: "do it on next run").
Only the base model: both klein models together (~24 GB) would not fit the notebook's output.
"""
import os, subprocess, time

# Plain HTTP, no Xet: version 1 died in hf_xet ("File reconstruction error: ... receiver dropped") after 88 s
# (2026-11-29, ML.txt 4.18); the cache in /tmp keeps the 20 GB output folder for the weights alone.
os.environ["HF_HUB_DISABLE_XET"] = "1"
os.environ["HF_HOME"] = "/tmp/hf"
from huggingface_hub import snapshot_download

t = time.time()
path = snapshot_download("black-forest-labs/FLUX.2-klein-base-4B", local_dir="/kaggle/working/FLUX.2-klein-base-4B",
                         # the repo also holds the model as one single-file checkpoint (7.75 GB): 23.7 GB in all, over
                         # the 20 GB output ("No space left on device", version 2); diffusers needs only the folders
                         ignore_patterns=["flux-2-klein-base-4b.safetensors"])
print("downloaded in", round(time.time() - t), "s", flush=True)
print(subprocess.run(["du", "-sh", path], capture_output=True, text=True).stdout, flush=True)
