"""The shared kernel: the few things every layer needs (logging, request id, the result
envelope) and that depend on nothing else. The layers import it; it imports no layer."""
