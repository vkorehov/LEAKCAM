"""The LEAKCAM camera's look put on a clean, linear-light picture (user 2026-11-21: "get how typical our camera
current shoots and make similar looking light", "match in resolution and lighting to real camera", "only take most
sharp pictures out of our camera for reference").

Reference: the sharpest real shots, step0-change-real/board-2026-11-20 cam1 (room light: edge score 0.22 at full
size; cam0 was out of focus, 0.05, and is not a reference). Measured there (ML.txt 3c "CAMERA LOOK"):
  size        2592 x 1936 (the sensor's full picture, DESIGN.md: full resolution)
  sharpness   edges spread over ~5 px at full size (soft M12 lens), little grain (the ISP denoises)
  contrast    1st..99th percentile 0.21..0.53-0.65 (milky: veiling glare + the ISP's flat tone), median ~0.42
  saturation  0.04-0.06 (cam1)
  corners     0.72 of the centre (cam1), tinted
  colour      the auto white balance leaves a cast of about +-5-10 % (greenish in room light, bluish with LEDs)

Per unit (seeded by the scene: one camera per scene, the same for its base and every relit shot): lens blur,
vignetting and its colour tint, veiling haze, tone. Per shot (the caller's rng): the white-balance residue (white_balance(), shared by shots of one moment), noise.
"""
import numpy as np
import cv2

OUT_W, OUT_H = 2592, 1936


def unit(rng):
    """one camera's fixed optics and tone"""
    return dict(
        blur=rng.uniform(1.5, 2.8),                 # lens, sigma in full-size pixels
        vig=rng.uniform(0.35, 0.58),                # corner / centre, linear (0.7-0.85 once saved)
        tint=np.array([rng.uniform(0.96, 1.02), rng.uniform(1.0, 1.05), rng.uniform(0.95, 1.02)], np.float32),
        haze=rng.uniform(0.10, 0.22),               # veiling glare: a share of the picture's light spread wide
        lift=rng.uniform(0.03, 0.06),               # linear black lift (flare + the ISP's black level)
        contrast=rng.uniform(0.65, 0.85),           # the ISP's flat tone, around the middle grey (gamma space)
        sat=rng.uniform(0.9, 1.25),
    )


def white_balance(rng):
    """one moment's auto white balance residue: how much of the grey-world correction it makes and its leftover cast;
    shots of the same light moments apart share it (a leak and its base: only the leak differs, not the cast)"""
    return rng.uniform(0.5, 0.8), np.array([rng.uniform(0.92, 1.06), rng.uniform(0.97, 1.08),
                                            rng.uniform(0.92, 1.10)], np.float32)


def apply(lin, cam, rng, gain=1.0, wb=None):
    """lin: H x W x 3 float, linear light -> uint8 OUT_H x OUT_W x 3 as the camera saves it; gain: how far the
    sensor had to amplify (a dark scene: more noise); wb: white_balance() shared by shots of one moment (else drawn)"""
    img = cv2.resize(lin.astype(np.float32), (OUT_W, OUT_H), interpolation=cv2.INTER_CUBIC)
    img = np.maximum(img, 0)
    img = cv2.GaussianBlur(img, (0, 0), cam["blur"])
    wide = cv2.GaussianBlur(cv2.resize(img, (OUT_W // 8, OUT_H // 8), interpolation=cv2.INTER_AREA), (0, 0), 30)
    img = img * (1 - cam["haze"]) + cv2.resize(wide, (OUT_W, OUT_H)) * cam["haze"] + cam["lift"] * img.mean()
    yy, xx = np.mgrid[0:OUT_H, 0:OUT_W].astype(np.float32)
    r2 = ((xx - OUT_W / 2) ** 2 + (yy - OUT_H / 2) ** 2) / ((OUT_W / 2) ** 2 + (OUT_H / 2) ** 2)
    v = 1 - (1 - cam["vig"]) * r2 ** 1.2
    img = img * v[..., None] * (1 + (cam["tint"] - 1) * r2[..., None])
    grey = img.reshape(-1, 3).mean(0)                  # auto white balance, partial: a cast stays
    part, cast = wb if wb is not None else white_balance(rng)
    awb = (grey.mean() / np.maximum(grey, 1e-6)) ** part * cast
    img = img * awb
    img = img * (0.155 / max(float(np.median(img.mean(-1))), 1e-5))        # auto exposure on the middle
    noise = rng.normal(0, 1, (OUT_H // 2, OUT_W // 2, 3)).astype(np.float32)   # sensor noise, the ISP's denoise
    noise = cv2.GaussianBlur(cv2.resize(noise, (OUT_W, OUT_H)), (0, 0), 1.2)    # leaves soft, blotchy grain
    img = img + noise * np.sqrt(np.maximum(img, 0) * 0.0015 * gain + 3e-5 * gain ** 2)   # real shots: little grain
    g = np.clip(img, 0, 1) ** (1 / 2.2)
    m = 0.43
    g = m + (g - m) * cam["contrast"]
    y = g.mean(-1, keepdims=True)
    g = y + (g - y) * cam["sat"]
    return (np.clip(g, 0, 1) * 255 + 0.5).astype(np.uint8)


def to_linear(srgb_u8):
    """a picture as saved (sRGB-ish uint8) -> linear light 0..1"""
    return (srgb_u8.astype(np.float32) / 255) ** 2.2
