# ABOUTME: Run consecutive Stable Diffusion 1.5 jobs on a private ComfyUI server.
# ABOUTME: Check completed prompts, image dimensions and distinct pixel data.
import argparse
import hashlib
import io
import json
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from PIL import Image, ImageStat


BASE = "http://127.0.0.1:8188"


def workflow(seed):
    def node(kind, **inputs):
        return {"class_type": kind, "inputs": inputs}

    return {
        "1": node("CheckpointLoaderSimple", ckpt_name="sd15.safetensors"),
        "2": node("CLIPTextEncode", clip=["1", 1],
                  text="a red lighthouse on a rocky island, sea waves, blue sky, photograph"),
        "3": node("CLIPTextEncode", clip=["1", 1], text="blurry, text"),
        "4": node("EmptyLatentImage", width=512, height=512, batch_size=1),
        "5": node("KSampler", model=["1", 0], positive=["2", 0], negative=["3", 0],
                  latent_image=["4", 0], seed=seed, steps=20, cfg=7.0,
                  sampler_name="euler", scheduler="normal", denoise=1.0),
        "6": node("VAEDecode", samples=["5", 0], vae=["1", 2]),
        "7": node("SaveImage", images=["6", 0], filename_prefix="trial"),
    }


def render(seed):
    start = time.monotonic()
    request = Request(BASE + "/prompt", json.dumps({"prompt": workflow(seed)}).encode(),
                      {"Content-Type": "application/json"})
    with urlopen(request, timeout=10) as response:
        prompt_id = json.load(response)["prompt_id"]
    while time.monotonic() - start < 180:
        with urlopen(BASE + "/history/" + prompt_id, timeout=10) as response:
            record = json.load(response).get(prompt_id)
        if record:
            break
        time.sleep(0.25)
    else:
        raise TimeoutError(prompt_id)
    elapsed = time.monotonic() - start
    status = record["status"]
    if not status["completed"] or status["status_str"] != "success":
        raise RuntimeError(status)
    image, = record["outputs"]["7"]["images"]
    with urlopen(BASE + "/view?" + urlencode(image), timeout=10) as response:
        with Image.open(io.BytesIO(response.read())) as png:
            if png.format != "PNG" or png.size != (512, 512):
                raise ValueError("unexpected output format or size")
            rgb = png.convert("RGB")
    deviation = ImageStat.Stat(rgb.convert("L")).stddev[0]
    if deviation < 5:
        raise ValueError("low contrast output")
    digest = hashlib.sha256(rgb.tobytes()).hexdigest()
    print(seed, image["filename"], round(elapsed, 2), round(deviation, 2), digest, flush=True)
    return digest


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--count", type=int, default=2)
    args = parser.parse_args()
    if args.count < 2:
        parser.error("use at least two seeds")
    seen = set()
    for seed in range(104, 104 + args.count):
        digest = render(seed)
        if digest in seen:
            raise ValueError("identical images from different seeds")
        seen.add(digest)
    print("PASS")
