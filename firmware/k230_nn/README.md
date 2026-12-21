# K230 nets: from a trained net to a kmodel

The host side of the K230's KPU nets: compiles an ONNX file into an int8 kmodel with nncase 2.11 and checks it on
the nncase simulator. The compiler is x86-64 only; this host is arm64, so it runs in an amd64 container under
qemu-user (skill k230-kpu).

| File | What |
|---|---|
| `run_x86.sh <script.py>` | runs a script of this folder in the `python:3.11-slim` amd64 image (container name `k230nn`) |
| `compile_photographer.py` | `data/photographer-light.onnx` -> `../k230_app/main/photonet.kmodel`, then the check frames on the simulator against the trained net's answers |
| `data/` | the net and its frames, copied from leakcam-ml `step0-photographer-train/output/kpu/` (made by `model_export_photographer.py`); not in git |
| `build/` | the compiler's IR dump (which layers stay on the CPU); not in git |

## The photographer net (light part)

1. In leakcam-ml: `python3 step0-photographer-train/model_export_photographer.py`, then copy
   `step0-photographer-train/output/kpu/*` into `data/`.
2. `./run_x86.sh compile_photographer.py > compile.log 2>&1` (several minutes under qemu; run it in the background).
3. Read `compile.log`: the kmodel's size, and per head how many blocks the simulator answers as the trained net.
4. `grep -o -E "\b[A-Z][A-Za-z0-9]+\(" build/6_QuantizePass/1_LowerFakeMain/main/End_main.il | sort | uniq -c`:
   no plain `Conv2D(` may be left (a layer on the CPU costs seconds an inference, tests/test013).
5. Build and flash the K230 image (`../k230_board/install.sh`): the kmodel is inside the program
   (`../k230_app/main/photonet_data.c`).

## Local installs (not in git)

Made in this folder (they were moved here from `attic/firmware/k230_nn/` on 2026-12-20):

```
docker run --rm --platform linux/amd64 --user "$(id -u):$(id -g)" -e HOME=/tmp -v "$PWD":/w python:3.11-slim \
  pip install -q --target /w/pyenv nncase==2.11.0 nncase-kpu==2.11.0 'numpy<2'
mkdir -p dotnet && curl -sSL https://builds.dotnet.microsoft.com/dotnet/Runtime/7.0.20/dotnet-runtime-7.0.20-linux-x64.tar.gz | tar xz -C dotnet
curl -sSLO http://deb.debian.org/debian/pool/main/q/qemu/qemu-user_11.1.4+ds-1_arm64.deb
mkdir -p qemu11 && dpkg-deb --fsys-tarfile qemu-user_11.1.4+ds-1_arm64.deb | tar -x -C qemu11 --wildcards '*/qemu-x86_64' && rm qemu-user_*.deb
```

The .NET 7 runtime is the compiler's; the host's binfmt qemu 8.2.2 crashes starting it, Debian's qemu-user 11 does
not. Debian keeps only the newest package: 11.1.1 was gone on 2026-12-20, take the 11.x the pool lists.
