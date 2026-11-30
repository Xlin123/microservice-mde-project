"""Emitters that render generated Python source from a validated `System`.

Every emitter is a pure function returning source text. Strings from the model are
written with `repr`, never interpolated raw, so they cannot break out of a literal.
"""
