"""Check our fast scorer against an exact, SHA-pinned copy of the CUAD functions."""

import ast
import json
import sys
from pathlib import Path

import numpy as np
from sklearn import metrics

from .corpus import fetch
from .score import sweep

REV = "67faa0e6023b04fcaae6cc09497ab00e5d63a2a2"


def verify(folder, limit=None):
    path = fetch(
        "evaluate.py",
        f"https://raw.githubusercontent.com/TheAtticusProject/cuad/{REV}/evaluate.py",
        "5c56ac9fc82fe56ef77616a1dffba0707e4366ba916f7ab5d3e4434013d0a624",
    )
    # Exclude the upstream command line, imports and unused CSV loader.
    tree = ast.parse(path.read_text())
    tree.body = [f for f in tree.body if isinstance(f, ast.FunctionDef)]
    official = {"np": np, "metrics": metrics, "IOU_THRESH": 0.5}
    exec(compile(tree, str(path), "exec"), official)  # noqa: S102 - trusted SHA-256 verified above
    rows = [json.loads(s) for s in (folder / "traces.jsonl").read_text().splitlines()][
        :limit
    ]
    gold = {r["id"]: [a["text"] for a in r["gold"]] for r in rows}
    for arm in rows[0]["arms"]:
        preds = {
            r["id"]: [
                {"text": h["text"], "probability": h["probability"]}
                for h in r["arms"][arm]["hits"]
            ]
            for r in rows
        }
        if limit is None:
            out = folder / arm
            out.mkdir(exist_ok=True)
            (out / "nbest_predictions_.json").write_text(json.dumps(preds))
        prec, recall, confs = official["get_precisions_recalls"](preds, gold)
        p80, _ = official["get_prec_at_recall"](prec, recall, confs, 0.8)
        aupr = official["get_aupr"](prec, recall)
        mine = sweep(rows, arm)
        np.testing.assert_allclose([mine["aupr"], mine["p80"]], [aupr, p80], atol=1e-10)
        print(arm, "official match", len(rows), aupr, p80, flush=True)


if __name__ == "__main__":
    verify(Path(sys.argv[1]), int(sys.argv[2]) if len(sys.argv) > 2 else None)
