"""Pinned local MiniLM encoders for semantic search and question/passage scoring."""

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

from .corpus import fetch

MODELS = {
    "embed": (
        "all-MiniLM-L6-v2",
        "751bff37182d3f1213fa05d7196b954e230abad9",
        "afdb6f1a0e45b715d0bb9b11772f032c399babd23bfc31fed1c170afc848bdb1",
        "da0e79933b9ed51798a3ae27893d3c5fa4a201126cef75586296df9b4d2c62a0",
    ),
    "rerank": (
        "ms-marco-MiniLM-L-6-v2",
        "a09144355adeed5f58c8ed011d209bf8ee5a1fec",
        "e9d8ebf845c413e981c175bfe49a3bfa9b3dcce2a3ba54875ee5df5a58639fbe",
        "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66",
    ),
}


class Encoder:
    def __init__(self, key):
        name, rev, weights, tok = MODELS[key]
        url = f"https://huggingface.co/Xenova/{name}/resolve/{rev}/"
        self.tokenizer = Tokenizer.from_file(
            str(fetch(key + "-tokenizer.json", url + "tokenizer.json", tok))
        )
        self.tokenizer.enable_truncation(max_length=384)
        self.tokenizer.enable_padding()
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 3
        self.session = ort.InferenceSession(
            str(
                fetch(
                    key + "-model_quantized.onnx",
                    url + "onnx/model_quantized.onnx",
                    weights,
                )
            ),
            opts,
            providers=["CPUExecutionProvider"],
        )

    def run(self, items):
        enc = self.tokenizer.encode_batch(items)
        inputs = {
            k: np.asarray([getattr(e, v) for e in enc], dtype=np.int64)
            for k, v in [
                ("input_ids", "ids"),
                ("attention_mask", "attention_mask"),
                ("token_type_ids", "type_ids"),
            ]
        }
        out = self.session.run(None, inputs)[0]
        if out.ndim == 2:
            return out.ravel()
        pooled = (out * inputs["attention_mask"][:, :, None]).sum(1)
        return pooled / np.maximum(np.linalg.norm(pooled, axis=1, keepdims=True), 1e-12)

    def __call__(self, items):
        return np.concatenate(
            [self.run(items[i : i + 8]) for i in range(0, len(items), 8)]
        )
