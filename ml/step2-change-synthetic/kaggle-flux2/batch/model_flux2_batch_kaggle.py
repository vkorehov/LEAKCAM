"""Paint the FLUX.2 leak batch on Kaggle's GPU: klein base 4B + our LoRA (ML.txt 4.18).

The places come from data_flux2_batch_masks.py (dataset vkorehov/leakcam-flux2-batch, with the test script); the
LoRA from the training notebook's output (kernel_sources vkorehov/leakcam-flux2-lora). PART ("i/n") picks every n-th
item, so a batch fits Kaggle's 12 h a run (~85 s a picture on a T4): push once per part, PART changed.
The lightness-only step and the labels are made at home (data_flux2_import.py), from the raw pasted pictures here.

Out: /kaggle/working/out/<item>-kleinbase4b-lora.jpg (+ -mask.jpg: the raw difference, not the final label).
"""
import glob, os, shutil, subprocess, sys, time

PART = "1/2"
os.environ.update(HF_HUB_DISABLE_XET="1", HF_HOME="/tmp/hf")
T0 = time.time()
lora = os.path.dirname(glob.glob("/kaggle/input/**/lora/pytorch_lora_weights.safetensors", recursive=True)[0])
test = glob.glob("/kaggle/input/**/data_flux2_leaks_kaggle.py", recursive=True)[0]
shutil.copy(test, "/tmp/test.py")   # the test script copies the weights to /tmp itself
# LoRA v2 (ML.txt 4.18): guidance 7 for the faint ceiling kinds, the model's 4 for the rest
env = dict(os.environ, FLUX_RUN="kleinbase4b-lora", FLUX_SIDE="512", FLUX_LORA=lora, FLUX_PART=PART,
           FLUX_KIND_GUIDANCE="ceiling-damp-spot,ceiling-fresh-ring,ceiling-seam-seep:7")
r = subprocess.run([sys.executable, "/tmp/test.py"], env=env)
print("batch part", PART, "exit", r.returncode, "after", round(time.time() - T0), "s", flush=True)
