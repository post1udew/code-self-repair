import math
from collections import Counter

from code_repair.store import json_text


def encode(value):
    """Use JSON while preserving the Python types that affect MBPP+ grading."""
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else {"type": "float", "value": repr(value)}
    if isinstance(value, list):
        return [encode(item) for item in value]
    if isinstance(value, tuple):
        return {"type": "tuple", "value": [encode(item) for item in value]}
    if isinstance(value, (set, frozenset)):
        return {"type": type(value).__name__, "value": sorted(map(encode, value), key=json_text)}
    if isinstance(value, dict):
        kind = "counter" if isinstance(value, Counter) else "dict"
        return {"type": kind, "value": [[encode(key), encode(item)] for key, item in value.items()]}
    if isinstance(value, complex):
        return {"type": "complex", "value": [encode(value.real), encode(value.imag)]}
    if isinstance(value, bytes):
        return {"type": "bytes", "value": value.hex()}
    raise TypeError(f"Unsupported MBPP+ value type {type(value).__name__}.")


def decode(value):
    if isinstance(value, list):
        return [decode(item) for item in value]
    if not isinstance(value, dict):
        return value
    kind, encoded = value["type"], value["value"]
    if kind in ("dict", "counter"):
        mapping = {decode(key): decode(item) for key, item in encoded}
        return Counter(mapping) if kind == "counter" else mapping
    if kind == "complex":
        return complex(*map(decode, encoded))
    if kind == "bytes":
        return bytes.fromhex(encoded)
    if kind == "float":
        return float(encoded)
    constructors = {"tuple": tuple, "set": set, "frozenset": frozenset}
    return constructors[kind](map(decode, encoded))
