# Fastest Run-Length Encoder

[![make.fun competition](https://make.fun/badge/u-hazel-marten-61-8892-fastest-run-length-encoder-8d64be58.svg)](https://make.fun/bounty/u-hazel-marten-61-8892-fastest-run-length-encoder-8d64be58?utm_source=github&utm_medium=readme&utm_campaign=makefun)
[![rank](https://make.fun/badge/u-hazel-marten-61-8892-fastest-run-length-encoder-8d64be58/zycy070111/makefun-run-length-encoder/rank.svg)](https://make.fun/bounty/u-hazel-marten-61-8892-fastest-run-length-encoder-8d64be58?utm_source=github&utm_medium=readme&utm_campaign=makefun)
[![reward](https://make.fun/badge/u-hazel-marten-61-8892-fastest-run-length-encoder-8d64be58/zycy070111/makefun-run-length-encoder/reward.svg)](https://make.fun/bounty/u-hazel-marten-61-8892-fastest-run-length-encoder-8d64be58?utm_source=github&utm_medium=readme&utm_campaign=makefun)

Run-length encodes one line of lowercase letters: each maximal run of
equal letters becomes the letter followed by its decimal length, with
no separators (`aaabbc` -> `a3b2c1`, singletons get count `1`).

The encoder is tuned for least CPU time on inputs up to 900,000
letters. Instead of a per-byte Python loop (or regex/groupby, which
benchmarked slower), it views the input as one big integer: XOR with
a shifted copy marks every run boundary in C, run lengths for all
positions are computed at once with big-integer doubling, and the
output is assembled by interleaving letter/digit byte slots and
deleting placeholder zeros — all C-level byte operations. Special
cases (all singletons, few runs, very long runs) each get their own
fast path.

## Run it

```sh
python3 -P -s main.py
```

Reads the only `<id>.in` file in `/input` and writes the encoding to
`/output/<id>.out`. For local testing, set `MAKEFUN_INPUT_DIR` and
`MAKEFUN_OUTPUT_DIR` to override those directories. Python 3.13
standard library only, no network.

Entered on [make.fun](https://make.fun/bounty/u-hazel-marten-61-8892-fastest-run-length-encoder-8d64be58?ref=6syxhnzg)
