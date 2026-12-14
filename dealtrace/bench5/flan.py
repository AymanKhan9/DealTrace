"""Local generative reader with one constrained label token from FLAN-T5-small."""

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

from ..corpus import fetch

REV = "311454e83bc784267fd7eef5940ee854144abbec"
FILES = {
    "tokenizer.json": "d7af4599a1914d04aaf44839418757f40ccca4c78033edeba369484978378335",
    "onnx/decoder_model_quantized.onnx": "7f090cbd1281a9c896a070b424ceb18df45da6e78d16895a14c72387708db216",
    "onnx/encoder_model_quantized.onnx": "968ce399b8dcdfd4c36833db51e9f78f327f7272ee9e2777fc2b3c8693208e90",
}


def model(name):
    return str(
        fetch(
            "bench5/" + name.split("/")[-1],
            "https://huggingface.co/Xenova/flan-t5-small/resolve/" + REV + "/" + name,
            FILES[name],
        )
    )


class Flan:
    def __init__(self):
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 3
        opts.inter_op_num_threads = 1
        self.encoder = ort.InferenceSession(
            model("onnx/encoder_model_quantized.onnx"),
            opts,
            providers=["CPUExecutionProvider"],
        )
        self.decoder = ort.InferenceSession(
            model("onnx/decoder_model_quantized.onnx"),
            opts,
            providers=["CPUExecutionProvider"],
        )
        self.tok = Tokenizer.from_file(model("tokenizer.json"))
        tokens = [self.tok.encode(s).ids for s in ("unknown", "yes", "no")]
        if not all(len(ids) == 2 and ids[-1] == 1 for ids in tokens):
            raise ValueError("Label must encode as one token plus EOS")
        self.labels = [ids[0] for ids in tokens]

    def prompt(self, question, spans):
        context = "\n".join(" ".join(t.split()) for t in spans)
        return (
            "Premise: "
            + context
            + "\nHypothesis: "
            + question
            + "\nBased on the premise, is the hypothesis true? Answer yes, no, or unknown."
        )

    def logits(self, question, spans):
        prompt = self.prompt(question, spans)
        ids = self.tok.encode(prompt).ids
        if len(ids) > 384:
            ids = ids[:300] + ids[-84:]
        seq = np.array([ids], dtype=np.int64)
        mask = np.ones_like(seq)
        hidden = self.encoder.run(None, {"input_ids": seq, "attention_mask": mask})[0]
        out = self.decoder.run(
            ["logits"],
            {
                "input_ids": np.array([[0]], dtype=np.int64),
                "encoder_hidden_states": hidden,
                "encoder_attention_mask": mask,
            },
        )[0]
        return out[0, 0, self.labels].astype(float), len(ids)


if __name__ == "__main__":
    import time

    f = Flan()
    for n in (20, 70, 120, 170):
        start = time.perf_counter()
        for i in range(6):
            scores, count = f.logits(
                "The recipient must keep the information confidential.",
                [
                    "Each party shall hold in confidence any materials received. "
                    * (n // 10)
                ],
            )
        print(count, scores, round((time.perf_counter() - start) / 6, 3))
