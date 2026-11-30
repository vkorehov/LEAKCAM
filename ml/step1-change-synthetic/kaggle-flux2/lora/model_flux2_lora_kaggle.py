"""Train a LoRA for FLUX.2 klein base 4B on our approved leaks, then run the leak test with it (Kaggle GPU).

ML.txt 4.18: as it comes, FLUX.2 never paints the faint damp kinds and turns puddles into drains. The LoRA learns
the look from the 166 approved Nano Banana leaks (the 20 test leaks held out): crops around each mask at 512 px,
captioned with the test's own prompts (data_flux2_lora_set.py). Training: diffusers' own
train_dreambooth_lora_flux2_klein.py (v0.43.0), fp16 (the T4 has no bf16). Then the test script (in the training
dataset) paints the 20 test masks at 512 with and without the LoRA, same seed: the A/B.

v2 2026-11-30: the faint kinds 3 times in the set, 600 steps (v1: 400 steps, ML.txt 4.18).
Out: /kaggle/working/lora/pytorch_lora_weights.safetensors, /kaggle/working/out/ (the test pictures).
"""
import glob, os, shutil, subprocess, sys, time, urllib.request

os.environ.update(HF_HUB_DISABLE_XET="1", HF_HOME="/tmp/hf")   # Xet downloads crash on Kaggle (skill ml-kaggle-gpu)
subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-U", "diffusers==0.43.0", "transformers",
                "accelerate", "peft", "datasets", "bitsandbytes", "tensorboard"], check=True)

T0 = time.time()
MODEL = "/tmp/FLUX.2-klein-base-4B"
LORA = "/kaggle/working/lora"

# the weights notebook's copy (kernel_sources), copied off the slow /kaggle/input mount first (skill ml-kaggle-gpu)
src = [os.path.dirname(f) for f in glob.glob("/kaggle/input/**/model_index.json", recursive=True)
       if os.path.basename(os.path.dirname(f)) == os.path.basename(MODEL)][0]
shutil.copytree(src, MODEL)
train = os.path.dirname(glob.glob("/kaggle/input/**/metadata.jsonl", recursive=True)[0])
shutil.copytree(train, "/tmp/train")
test = glob.glob("/kaggle/input/**/data_flux2_leaks_kaggle.py", recursive=True)[0]
print("weights + data copied in", round(time.time() - T0), "s", flush=True)

url = ("https://raw.githubusercontent.com/huggingface/diffusers/v0.43.0/examples/dreambooth/"
       "train_dreambooth_lora_flux2_klein.py")
code = urllib.request.urlopen(url).read().decode()
# The script puts the transformer (8 GB in fp16) on the GPU before it encodes the captions with the Qwen3 text
# encoder (8 GB): 16 GB do not fit a 15 GB T4. Left on the CPU here, accelerator.prepare() moves it to the GPU
# after the encoder has gone back to the CPU.
# No --offload: with the transformer on the CPU, the text encoder and the VAE fit the GPU together; --offload
# moved the 8 GB encoder on and off the GPU for every picture (~8 s each while caching, 2026-11-30 first run).
old = "    if not is_fsdp:\n        transformer.to(**transformer_to_kwargs)\n"
assert code.count(old) == 1, "the training script changed: check the transformer placement patch"
code = code.replace(old, "    if not is_fsdp:\n        transformer.to(dtype=weight_dtype)\n")
open("/tmp/train_lora.py", "w").write(code)

r = subprocess.run(["accelerate", "launch", "--num_processes", "1", "--mixed_precision", "fp16", "/tmp/train_lora.py",
                    "--pretrained_model_name_or_path", MODEL, "--dataset_name", "/tmp/train",
                    "--image_column", "image", "--caption_column", "text", "--instance_prompt", "water leak",
                    "--output_dir", LORA, "--mixed_precision", "fp16", "--resolution", "512",
                    "--train_batch_size", "1", "--gradient_accumulation_steps", "4", "--gradient_checkpointing",
                    "--cache_latents", "--use_8bit_adam", "--optimizer", "adamW",
                    "--rank", "16", "--lora_alpha", "16", "--learning_rate", "1e-4", "--lr_scheduler", "constant",
                    "--lr_warmup_steps", "20", "--max_train_steps", "600", "--checkpointing_steps", "100000",
                    "--skip_final_inference", "--seed", "0"])
print("training exit", r.returncode, "after", round(time.time() - T0), "s", flush=True)
if r.returncode:
    sys.exit(r.returncode)

shutil.copy(test, "/tmp/test.py")
# v2 (2026-11-30): the faint kinds x3 in the data, 600 steps. Tested on all 20; and with guidance 7 on the six
# that v1 left empty. (v1, 400 steps on the plain set, against no LoRA: ML.txt 4.18.)
for extra in ({}, {"FLUX_GUIDANCE": "7", "FLUX_ONLY": "01,02,03,09,10,16", "FLUX_TAG": "-g7"}):
    env = dict(os.environ, FLUX_RUN="kleinbase4b-lora", FLUX_SIDE="512", FLUX_LORA=LORA, **extra)
    r = subprocess.run([sys.executable, "/tmp/test.py"], env=env)
    print("test", extra, "exit", r.returncode, "after", round(time.time() - T0), "s", flush=True)
