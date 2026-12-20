"""Fastest Run-Length Encoder (make.fun).

Reads the only ``<id>.in`` file in the input directory (one line of
lowercase a-z letters) and writes its run-length encoding to
``<id>.out`` in the output directory: each maximal run of equal
letters becomes the letter followed by its decimal length, with no
separators (``aaabbc`` -> ``a3b2c1``).

The input/output directories default to ``/input`` and ``/output``
and can be overridden with the ``MAKEFUN_INPUT_DIR`` /
``MAKEFUN_OUTPUT_DIR`` environment variables for local testing.

Speed strategy (benchmarked on synthetic 900k inputs against a plain
Python loop, ``itertools.groupby`` and several ``re`` approaches; the
regex variants were all slower than the plain loop here):

* No repeated letter at all: interleave the data with ``b"1"`` using
  slice assignment (pure C).
* Otherwise view the data as one little-endian big integer ``x``.
  ``d = x ^ (x << 8)`` has a zero byte exactly where a letter repeats
  its predecessor, so run boundaries, run counts and the longest run
  are all readable with C-level byte operations.
* Few runs (or a run of 130..256): split the continuation-indicator
  bytes on run starts to get every run length, then interleave run
  letters with digit bytes produced by ``bytes.translate`` tables.
* Many runs, longest run <= 129: compute each run's length for all
  positions at once with big-integer doubling -- if ``s`` holds
  ``min(remaining run, k)`` per byte and ``ak`` marks positions with
  at least ``k`` repeats ahead, then ``s + ((s >> 8k) & ak*255)``
  holds ``min(remaining run, 2k)``.  A few stages give exact lengths
  at run starts; digit bytes come from translate tables and the
  letter/digit slots are interleaved and compacted in C.
* A run longer than 256: fall back to ``itertools.groupby`` when runs
  are long on average, else to the plain loop.
"""

from os import environ, listdir

# d byte 0 (letter repeats predecessor) -> 1, anything else -> 0.
_Z_TABLE = b"\x01" + b"\x00" * 255
# Digit tables indexed by v = run_length - 1 (split path, v <= 255).
# A zero byte marks "no digit in this slot" and is deleted later.
_ONES = bytes(48 + ((v + 1) % 10) for v in range(256))
_TENS = bytes(48 + (((v + 1) // 10) % 10) if v >= 9 else 0 for v in range(256))
_HUNDREDS = bytes(48 + ((v + 1) // 100) if v >= 99 else 0 for v in range(256))
# Same tables for the big-integer path, where continuation positions
# carry the sentinel value 255 (and v <= 128 at run starts).
_A_ONES = bytes(48 + ((v + 1) % 10) if v <= 128 else 0 for v in range(256))
_A_TENS = bytes(
    48 + (((v + 1) // 10) % 10) if 9 <= v <= 128 else 0 for v in range(256)
)
_A_HUNDREDS = bytes(
    48 + ((v + 1) // 100) if 99 <= v <= 128 else 0 for v in range(256)
)


def _encode_loop(data):
    """Plain per-byte loop; best for tiny inputs and as a fallback."""
    if not data:
        return b""
    out = []
    append = out.append
    extend = out.extend
    prev = data[0]
    count = 1
    for ch in data[1:]:
        if ch == prev:
            count += 1
        else:
            append(prev)
            if count < 10:
                append(48 + count)
            else:
                extend(str(count).encode())
            prev = ch
            count = 1
    append(prev)
    if count < 10:
        append(48 + count)
    else:
        extend(str(count).encode())
    return bytes(out)


def _encode_groupby(data):
    """itertools.groupby path; best when runs are very long."""
    from itertools import groupby

    chars = [bytes([c]) for c in range(256)]
    digits = [str(i).encode() for i in range(1000)]
    return b"".join(
        chars[k] + (digits[n] if (n := len(list(g))) < 1000 else str(n).encode())
        for k, g in groupby(data)
    )


def _encode_split(data, x, d):
    """Few-runs path: run lengths from splitting indicator bytes.

    ``x`` is ``data`` as a little-endian integer and ``d`` the
    boundary bytes (zero exactly at repeat positions).  The longest
    run is at most 256, so run_length - 1 fits in one byte.
    """
    from array import array

    n = len(data)
    z_bytes = d.translate(_Z_TABLE)
    pieces = z_bytes.split(b"\x00")
    del pieces[0]  # empty piece before the first run start
    counts = array("B", map(len, pieces)).tobytes()
    z = int.from_bytes(z_bytes, "little")
    chars = (x & ~(z * 255)).to_bytes(n, "little").translate(
        None, delete=b"\x00"
    )
    runs = len(counts)
    if b"\x00" * 8 not in d:  # every run length < 10: one digit slot
        out = bytearray(2 * runs)
        out[0::2] = chars
        out[1::2] = counts.translate(_ONES)
        return out
    if b"\x00" * 98 not in d:  # every run length < 100: two digit slots
        out = bytearray(3 * runs)
        out[0::3] = chars
        out[1::3] = counts.translate(_TENS)
        out[2::3] = counts.translate(_ONES)
        return out.translate(None, delete=b"\x00")
    out = bytearray(4 * runs)
    out[0::4] = chars
    out[1::4] = counts.translate(_HUNDREDS)
    out[2::4] = counts.translate(_TENS)
    out[3::4] = counts.translate(_ONES)
    return out.translate(None, delete=b"\x00")


def _encode_bigint(data, x, d, cap):
    """Many-runs path: all run lengths via big-integer doubling.

    ``cap`` is a power of two >= the largest run_length - 1 (<= 128).
    ``s`` starts as min(repeats ahead, 2) per byte and each stage
    doubles the cap; at run starts ``s`` ends up as run_length - 1.
    Continuation positions are masked to the sentinel 255 so their
    digit slots translate to zero bytes and get deleted.
    """
    n = len(data)
    z = int.from_bytes(d.translate(_Z_TABLE), "little")
    a = z >> 8  # byte i: 1 iff data[i + 1] repeats data[i]
    ak = a & (a >> 8)  # byte i: 1 iff at least 2 repeats ahead
    s = a + ak  # min(repeats ahead, 2)
    stage = 2
    while stage < cap:
        s = s + ((s >> (8 * stage)) & (ak * 255))
        ak = ak & (ak >> (8 * stage))
        stage *= 2
    zmask = z * 255  # 0xFF at continuation positions, 0 at run starts
    letters = (x & ~zmask).to_bytes(n, "little")
    values = (s | zmask).to_bytes(n, "little")
    if cap <= 8:  # run lengths < 10: one digit slot
        out = bytearray(2 * n)
        out[0::2] = letters
        out[1::2] = values.translate(_A_ONES)
        return out.translate(None, delete=b"\x00")
    if cap <= 64:  # run lengths < 100: two digit slots
        out = bytearray(3 * n)
        out[0::3] = letters
        out[1::3] = values.translate(_A_TENS)
        out[2::3] = values.translate(_A_ONES)
        return out.translate(None, delete=b"\x00")
    out = bytearray(4 * n)
    out[0::4] = letters
    out[1::4] = values.translate(_A_HUNDREDS)
    out[2::4] = values.translate(_A_TENS)
    out[3::4] = values.translate(_A_ONES)
    return out.translate(None, delete=b"\x00")


def encode(data):
    """Return the run-length encoding of ``data`` (bytes of a-z)."""
    n = len(data)
    if n < 64:
        return _encode_loop(data)
    x = int.from_bytes(data, "little")
    # d[i] == 0 exactly where data[i] repeats data[i - 1] (d[0] != 0).
    d = (x ^ (x << 8)).to_bytes(n + 1, "little")[:n]
    if d.find(b"\x00", 1) < 0:  # all runs have length 1
        out = bytearray(2 * n)
        out[0::2] = data
        out[1::2] = b"1" * n
        return out
    if b"\x00" * 256 in d:  # some run longer than 256
        runs = n - d.count(0)
        if n > 14 * runs:
            return _encode_groupby(data)
        return _encode_loop(data)
    runs = n - d.count(0)
    if runs * 16 < n or b"\x00" * 128 in d:
        return _encode_split(data, x, d)
    if b"\x00" * 8 not in d:
        cap = 8
    elif b"\x00" * 32 not in d:
        cap = 32
    elif b"\x00" * 64 not in d:
        cap = 64
    else:
        cap = 128
    return _encode_bigint(data, x, d, cap)


def main():
    input_dir = environ.get("MAKEFUN_INPUT_DIR", "/input")
    output_dir = environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    name = listdir(input_dir)[0]
    with open(input_dir + "/" + name, "rb") as fh:
        data = fh.read().rstrip(b"\r\n")
    stem = name[:-3] if name.endswith(".in") else name.rsplit(".", 1)[0]
    with open(output_dir + "/" + stem + ".out", "wb") as fh:
        fh.write(encode(data))


if __name__ == "__main__":
    main()
