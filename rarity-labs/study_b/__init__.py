"""Study B: exploratory extensions, kept apart from the locked Study A.

Study A (the retrospective test, its locks, code and archived predictions) is final and is never refitted here.
Study B code may read Study A's archive and the v2 development tensors, but it never writes to data/final,
data/research, the prospective ledger or the live model. Everything here is development work: results from
data that has already been seen generate hypotheses, and only a test on new, prospectively logged dates can
confirm one (see STUDY-B.md).

Outputs go to output/review/, which git leaves out because it is built from TCGplayer prices.
"""
