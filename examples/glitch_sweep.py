"""Skeleton for a voltage-glitch sweep against a password check on a serial console.

Replace `fire_glitch` with your glitcher (ChipWhisperer, crowbar MOSFET, ...).
"""

from hwntools import GlitchSweep, serial

io = serial("/dev/ttyUSB0", 115200)


def fire_glitch(offset: int, width: int) -> None:
    raise NotImplementedError("drive your glitcher here")


def trigger(p: dict) -> bytes:
    io.clean(0.05)
    io.sendline(b"wrongpassword")
    fire_glitch(p["offset"], p["width"])
    return io.clean(0.3)


def classify(p: dict, out: bytes) -> str:
    if b"#" in out or b"Welcome" in out:
        return "success"
    if b"U-Boot" in out:
        return "reset"
    return "normal"


sweep = GlitchSweep(
    {"offset": range(0, 5000, 25), "width": range(2, 40, 2)},
    trigger,
    classify=classify,
    log_path="glitch.jsonl",
    stop_on_success=True,
)
summary = sweep.run(force=True)  # glitching can damage the target
print(summary.counts, [r.params for r in summary.successes])
