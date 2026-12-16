# ABOUTME: Compare CUDA model output to a CPU reference on one shared guest.
# ABOUTME: Check the advertised budget and release the test allocations.
import argparse
import gc
import time

import torch


@torch.inference_mode()
def exercise(sync_each, empty_each):
    torch.manual_seed(42)
    model = torch.nn.Sequential(
        torch.nn.Linear(1024, 2048),
        torch.nn.ReLU(),
        torch.nn.Linear(2048, 128),
    ).eval()
    inputs = torch.randn(64, 1024)
    expected = model(inputs)
    model = model.cuda()
    inputs = inputs.cuda()
    torch.testing.assert_close(model(inputs).cpu(), expected, rtol=1e-4, atol=1e-5)
    torch.cuda.synchronize()
    start = time.monotonic()
    for _ in range(500):
        output = model(inputs)
        if sync_each:
            torch.cuda.synchronize()
        if empty_each:
            torch.cuda.empty_cache()
    torch.cuda.synchronize()
    print("500 forward passes in seconds", time.monotonic() - start)
    torch.testing.assert_close(output.cpu(), expected, rtol=1e-4, atol=1e-5)
    print("peak bytes", torch.cuda.max_memory_allocated())


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--mib", required=True, type=int)
    parser.add_argument("--sync-each", action="store_true",
                        help="wait for the GPU after every forward pass")
    parser.add_argument("--empty-each", action="store_true",
                        help="release unused cached blocks after every forward pass")
    args = parser.parse_args()
    print("sync each", args.sync_each, "empty each", args.empty_each)
    print(torch.__version__, torch.cuda.get_device_name())
    free, total = torch.cuda.mem_get_info()
    print("free, total bytes", free, total)
    if total != args.mib * 1024**2:
        raise SystemExit("unexpected memory budget")
    # Measure live allocations after the first model initializes the runtime.
    exercise(args.sync_each, args.empty_each)
    gc.collect()
    torch.cuda.empty_cache()
    baseline = torch.cuda.memory_allocated()
    print("warm live bytes", baseline)
    for _ in range(4):
        exercise(args.sync_each, args.empty_each)
        gc.collect()
        torch.cuda.empty_cache()
        if torch.cuda.memory_allocated() != baseline:
            raise SystemExit("live allocations changed after warm-up")
    print("PASS")
