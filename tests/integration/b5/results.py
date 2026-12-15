# ABOUTME: Check the actual output of the RTX 3080 regression and endurance probes.
# ABOUTME: Treat missing output, failed checks and wrong readbacks as failures.
import re

DECODE = "MD5=53132447d2baa09dca743913a0beadb9"
FLIP = "MD5=f1b26729ed7d28f0bf002d7324276c0b"
VULKAN = "MD5=484a703b1cf2f4c20efad50b143ab280"
COMPUTE = "pass=100 verified"
GRAPHICS = "CHECK egl_gl_Mtri_s ok"
OPENCL = "PASS OpenCL 65536 words verified"
WORK = {"graphics": [GRAPHICS, OPENCL], "compute": [COMPUTE],
        "prefetch": [COMPUTE],
        "video": [DECODE, "pass=4 verified"]}
PROBES = ("gpu cuda first cpu egl opencl clcompute vulkan encode decode hflip "
          "hwupload,hflip_vulkan,hwdownload,format=yuv420p inference prefetch recovery").split()


def require_work(role, output, *, pixels=False):
    lines = output.splitlines()
    required = WORK[role]
    if role == "graphics" and pixels:
        required = required + ["direct 32/32", "pack buffer 32/32"]
    if "FAIL" in output or any(lines.count(key) != 1 for key in required):
        raise ValueError(f"Incomplete {role} result: {output[-400:]}")
    if role == "graphics" and "[egl] renderer: NVIDIA" not in output:
        raise ValueError("Missing NVIDIA renderer")
    if role == "prefetch" and not re.search(
            r"^mode=both bytes=16777216 base=0x[0-9a-f]+ rounds=100$", output, re.M):
        raise ValueError("Missing bidirectional prefetch")


def require_suite(output):
    ends = re.findall(r"^END (.*)$", output, re.M)
    if ends != [name + " rc=0" for name in PROBES] or "COMPLETE" not in output.splitlines():
        raise ValueError("Missing or failed compatibility probe")
    require_work("graphics", output)
    if re.findall(r"^MD5=.*$", output, re.M) != [DECODE, FLIP, VULKAN]:
        raise ValueError("Video digest mismatch")
    if output.splitlines().count(COMPUTE) != 2 or "Vulkan0" not in output:
        raise ValueError("Missing CUDA or Vulkan result")
