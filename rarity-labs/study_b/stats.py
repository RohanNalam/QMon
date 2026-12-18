"""Paired-comparison statistics shared by Study B scripts. Pure numpy: no data files are read on import."""
import numpy as np


def block_stats(diff, block=14, reps=5000, seed=20261218):
    """95% moving-block bootstrap interval of the mean daily difference, and the exact two-sided sign-flip p
    on block sums (the smallest possible value is 2 / 2**blocks)."""
    n = len(diff)
    rng = np.random.default_rng(seed)
    starts = rng.integers(0, n-block+1, (reps, (n+block-1)//block))
    idx = (starts[:, :, None]+np.arange(block)).reshape(reps, -1)[:, :n]
    lo, hi = np.quantile(diff[idx].mean(1), [.025, .975])
    blocks = np.add.reduceat(diff, np.arange(0, n, block))
    signs = 2*((np.arange(2**len(blocks))[:, None] >> np.arange(len(blocks))) & 1)-1
    p = float(np.mean(np.abs(signs@blocks) >= abs(blocks.sum())-1e-14))
    return lo, hi, p
