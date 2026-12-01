"""End-to-end checks: actual UART pins, changed flash data, and failure paths."""
import pathlib
import os
import subprocess

root = pathlib.Path(__file__).resolve().parents[1]
build = root / "build"
sim = pathlib.Path(os.environ.get("MINIDEMO_SIM", build / "obj_dir_fast/Vminidemo"))


def run(name, image, *, expect="hello ecos", cycles=1000000, success=True, reason=None):
    result = subprocess.run(
        [str(sim), "--flash", str(image), "--expect", expect,
         "--max-cycles", str(cycles)],
        cwd=root, capture_output=True, text=True, timeout=30,
    )
    (build / f"test-{name}.log").write_text(result.stdout + result.stderr)
    assert (result.returncode == 0) == success, result.stdout + result.stderr
    if success:
        assert result.stdout == expect + "\n", repr(result.stdout)
        assert "PASS:" in result.stderr, result.stderr
    if reason:
        assert reason in result.stderr, result.stderr
    print(f"PASS {name}")


run("hello", build / "hello.bin")
original = (build / "hello.bin").read_bytes()
assert original.count(b"hello ecos\n") == 1
changed = build / "changed.bin"
changed.write_bytes(original.replace(b"hello ecos\n", b"HELLO ECOS\n"))
run("changed-flash", changed, expect="HELLO ECOS")
run("wrong-output", changed, success=False, reason="differs from expected")
bad_bus = build / "bad-bus.bin"
# The first instruction is LUI a0, 0x10000 (UART). Redirect it to unmapped memory.
assert int.from_bytes(original[:4], "little") == 0x10000537
bad_bus.write_bytes((0x20000537).to_bytes(4, "little") + original[4:])
run("unmapped-bus", bad_bus, success=False, reason="SoC bus fault")
run("timeout", build / "hello.bin", cycles=100, success=False, reason="timeout")
run("missing-image", build / "does-not-exist.bin", success=False, reason="cannot open")
