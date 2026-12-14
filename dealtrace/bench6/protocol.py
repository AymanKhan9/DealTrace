"""Frozen inference and decision protocol for V6."""

import json
from pathlib import Path

from ..bench5.common import OUT, ROOT, freeze, load, sha
from ..bench5.public import FILES_USED, GENERATIVE
from ..bench5.public import PLAN as PARENT
from .crossfit import CACHE
from .prompts import signature

ARMS = GENERATIVE
READERS = ("raw", "calibrated", "linear", "reader", "combined")
PLAN = {
    "version": 6,
    "parent": {**PARENT, "arms": list(PARENT["arms"]), "llm_arms": list(GENERATIVE)},
    "arms": list(ARMS),
    "readers": list(READERS),
    "train": "423 training contracts. 3 word folds by normalized contract hash. Same head for all arms trained on out-of-fold text top 3 in document order. Calibrate on 112 hash-selected training contracts.",
    "validation": "Official dev excluding previous V5 smoke 8 and pilot first two contracts and normalized train/test overlap. One normalized copy each. Freeze before running.",
    "test": "Secondary reuse of every V5 official ContractNLI test retrieval after observing V5 aggregates. Report excluding exact training overlap and duplicate tests as secondary sensitivity. Do not retune.",
    "primary": "Macro F1, V6 evidence reader without FLAN minus V5 supervised linear reader, graph retrieval, held-out validation. Strong improvement requires >=0.03 and lower 95% paired bound above zero.",
    "LLM": "Same quantized FLAN prompt, 384 token cap and model for all seven. Three scores saved. Compare calibrated logits against raw. Add FLAN to the evidence reader only if validation combined minus reader macro F1 lower paired bound >0 and accuracy does not fall.",
    "utility": "Separate graph-specific claim requires at least 3 accuracy points and a positive lower 95% bound against trained hybrid, proximity and shuffled using the same reader. Report full split, multi-span accuracy and complete evidence. Classifier gains are not graph gains.",
    "risk": "Flag for review below training-only 25th confidence percentile. Separate from NotMentioned. Compare with linear confidence at matched coverage. All questions count in primary metrics.",
    "bootstrap": "5000 paired resamples by normalized contract text, seed 61214, no multiplicity adjustment",
    "outputs": "Source span indices, graph edges, prompt digest, rounded logits, predicted class probabilities, training-only threshold and CPU timing estimates",
}


def folder(split):
    return OUT / ("v6-" + split)


def frozen(split, model, fit_sha):
    files = [
        *(
            Path(__file__).with_name(n + ".py")
            for n in (
                "crossfit",
                "prompts",
                "corpus",
                "train",
                "reader",
                "protocol",
                "run",
            )
        ),
        ROOT / "scripts/v6-bench.sh",
        *FILES_USED,
    ]
    cal = sha(
        "".join(
            sha(
                json.dumps(
                    [{k: v for k, v in r.items() if k != "ms"} for r in load(p)],
                    sort_keys=True,
                )
            )
            for p in sorted((CACHE / signature()).glob("*.json"))
        )
    )
    return freeze(
        folder(split) / "run.json",
        {
            **PLAN,
            "v5_fit": fit_sha,
            "reader_hash": model.model_hash(),
            "threshold": model.threshold,
            "calibration_trace": cal,
        },
        files,
    )


def validate_parent(model_id):
    root = OUT / "v5-nli-test"
    spec = load(root / "run.json")["spec"]

    run = sha(json.dumps(spec, sort_keys=True))
    if spec["plan"]["fitted"] != model_id or load(root / "summary.json")["run"] != run:
        raise ValueError("Saved V5 retriever differs from active model")
    for name, expected in spec["sha256"].items():
        if sha((ROOT / name).read_bytes()) != expected:
            raise ValueError("Changed frozen parent " + name)
    return run
