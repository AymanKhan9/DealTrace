"""NDA reader. All decision features are computed on the three selected excerpts."""

import re

import numpy as np
from scipy.optimize import minimize
from scipy.special import logsumexp, softmax
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression

from ..bench5.common import order
from ..bench5.learn import reader_features

# Fixed order of the release's 17 hypotheses. Cues mark concepts, not verdicts.
CUES = (
    (
        r"mark|designat|identif|stamp|legend",
        r"reasonabl|nature|circumstance|whether or not|unmarked|obvious",
        r"writ|confirm|express",
        r"within|days|notice",
    ),
    (
        r"existence|fact that|fact of",
        r"negotiat|discuss|transaction|this agreement",
        r"announc|publici|reveal|disclos",
        r"terms|status",
    ),
    (
        r"reverse.engin|disassembl|decompil",
        r"source code|analy[sz]e",
        r"attempt|derive",
        r"software|product|sample",
    ),
    (
        r"independent",
        r"develop|creat|discover|generat",
        r"without|not us|no reference",
        r"access|use of",
    ),
    (
        r"third.part|other source|another source",
        r"receiv|obtain|acqui|availab",
        r"lawful|rightful|legitim",
        r"breach|obligation|restric",
    ),
    (
        r"licen[cs]|ownership|property",
        r"grant|confer|transfer|convey",
        r"right|interest|title",
        r"implied|implication|estoppel|remains",
    ),
    (
        r"destr|return|eras|delet",
        r"terminat|expir|cessation|completion|conclusion|end of",
        r"request|demand",
        r"upon|within|prompt",
    ),
    (
        r"\bcop(?:y|ies|ied|ying)\b|reproduc|duplicat",
        r"except|necessary|requir|permi|purpose",
        r"without|written|consent|approval",
        r"shall not|will not|may not|no cop|not to",
    ),
    (
        r"solicit|recruit|induce",
        r"employ|hire|personnel|staff",
        r"months|year|period",
        r"offer|engage",
    ),
    (
        r"surviv|continu|remain|persist",
        r"terminat|expir|cessation",
        r"year|months|perpet|indefinit",
        r"thereafter|after|beyond|following|from the date",
    ),
    (
        r"technical|technolog|scientific|engineer|software|specification",
        r"business|market|financ|pricing|commercial|customer|sales|non.technical",
        r"include|mean|define|relat",
        r"all information|any information|limitation|limited to",
    ),
    (
        r"retain|keep|archive|back.?up|record copy|legal file",
        r"except|however|notwithstanding|provided|save that",
        r"all|every|each|any|no cop",
        r"return|destr|eras|delet|purge",
    ),
    (
        r"\boral|verbal|spoken|orally",
        r"any form|any manner|any medium|in whatever|regardless",
        r"confirm|reduc|summari[sz]|writing",
        r"visual|tangible|written",
    ),
    (
        r"purpose|evaluat|transaction|project",
        r"only|sole|exclusive|other than|except|limited",
        r"\buse|utili[sz]",
        r"benefit|advantage|compete",
    ),
    (
        r"employ|personnel|staff|officer|director",
        r"need.to.know|require|necessary|access",
        r"disclos|share|communicat|provide",
        r"representativ|bound|undertak",
    ),
    (
        r"advis|consult|agent|lawyer|accountant|attorney|counsel|contractor|affiliate",
        r"third.part|other person|any person|anyone",
        r"need.to.know|representativ|except|other than|may disclose",
        r"without|consent|approval|shall not|will not",
    ),
    (
        r"notif|notice|inform|advise|alert",
        r"law|court|legal|regulat|obligat|compel|order|subpoena",
        r"disclos|request|requir",
        r"prompt|prior|immediate|protective",
    ),
)
PATTERNS = [[re.compile(s) for s in row] for row in CUES]


# Phrases distinguishing a duty from exceptions, a date trigger, or a permission.
SCOPE = {
    0: (
        r"whether or not|regardless|need not|not .{0,24}marked|unmarked",
        r"reasonabl|surrounding|circumstance|by its nature",
        r"marked|designated|labeled|labelled|identified",
        r"within .{0,18}days|promptly|time of disclosure",
        r"oral|verbal|visually",
        r"confirm|reduced to writing|written notice",
    ),
    6: (
        r"terminat|expir|conclusion",
        r"upon request|request of|on demand",
        r"earlier|decid|not to proceed|discontinu|abandon",
        r"cop(y|ies)|reproduction",
        r"electron|record",
        r"destr|return",
    ),
    7: (
        r"\bcopy\b|\bcopied\b|\breproduce|duplicate",
        r"make .{0,20}copies|reproduction|copying",
        r"except|permitted|necessary|reasonably required",
        r"approval|consent|authorization",
        r"reproduc.{0,35}without|no copies|not .{0,18}cop",
        r"notice|marking|original",
    ),
    9: (
        r"surviv",
        r"after|following|beyond|thereafter",
        r"from .{0,24}date",
        r"term of|term hereof",
        r"confidentiality|non.disclosure|obligation",
        r"indefinite|perpetu|so long as",
    ),
    10: (
        r"trade secret|know.how|invention",
        r"customer|supplie|list|business|marketing|pricing",
        r"all|without limitation|any and all",
        r"financial|commercial|cost|sales",
        r"non.technical|technical and",
        r"description|technical|specification",
    ),
    11: (
        r"\bretain|keep a|may keep",
        r"archiv|back.up|backup|automat|record copy",
        r"legal|counsel|law|regulat|compliance",
        r"one copy|a copy|single copy|one .{0,22}copy",
        r"notwithstanding|except|however|infeasible",
        r"originals|all copies|thereof|reproductions",
    ),
    15: (
        r"consultant|agent|accountant|attorney|advisor|adviser|lawyer|counsel",
        r"representative|affiliate",
        r"employee|officer|director|staff|personnel",
        r"third.part|other person|anyone",
        r"without|consent|approv|authoriz",
        r"except|other than|only to|need to know|may disclose",
    ),
}
SCOPE = {j: [re.compile(s) for s in texts] for j, texts in SCOPE.items()}


def scope_flags(j, text):
    if j not in SCOPE:
        return np.zeros(12)
    marks = np.array(
        [[bool(pattern.search(t)) for pattern in SCOPE[j]] for t in text], dtype=float
    )
    return np.r_[marks.max(axis=0), np.minimum(2, marks.sum(axis=0)) * 0.5]


def vector(raw, excerpts, j):
    if raw.shape != (3, 17, 3) or len(excerpts) != 3:
        raise ValueError("Reader needs exactly three selected spans")
    text = [" ".join(t.lower().split()) for t in excerpts]
    x = raw[:, j, :]
    ranked = x[order(x[:, 0])]
    p = ranked[0]
    cues = np.array(
        [[bool(regex.search(t)) for regex in PATTERNS[j]] for t in text], dtype=float
    )
    total = cues.max(axis=0)
    task = np.r_[
        reader_features(x),
        ranked[1],
        p[1] - p[2],
        p[0] - ranked[1, 0],
        x[:, 1].max() - x[:, 2].max(),
        np.max(cues.sum(axis=1)),
        total.sum(),
        (x[:, 0] > 0).sum(),
        np.log1p(sum(map(len, text))) / 4,
    ]
    contextual = np.r_[
        total,
        cues[order(x[:, 0])[0]],
        total[0] * total[1],
        total[0] * total[2],
        total[1] * total[2],
        total[0] * total[3],
    ]
    # Cross-hypothesis scores use only the selected text, with no scores from other spans.
    return np.r_[
        task, contextual, raw[:, :, 0].max(axis=0), np.eye(17)[j], scope_flags(j, text)
    ]


def cases(docs, truth, raw):
    x = []
    y = []
    for doc, gold, m in zip(docs, truth, raw, strict=True):
        s = doc.spans
        rows = []
        for j in range(17):
            idx = sorted(order(m[:, j, 0])[:3])
            rows.append(vector(m[idx], [s[i] for i in idx], j))
        x.append(rows)
        y.append([a for a, _ in gold])
    return np.asarray(x), np.asarray(y)


def normalized(p):
    p = np.maximum(p, 1e-6)
    return p / p.sum(axis=-1, keepdims=True)


def expand(model, x):
    v = np.zeros((len(x), 3))
    v[:, model.classes_] = model.predict_proba(x)
    return normalized(v)


def design(x):
    # Regularize the supporting cues and the cross-task scores more strongly.
    return np.column_stack(
        [
            x[:, :6],
            0.45 * x[:, 6:12],
            0.16 * x[:, 12:16],
            0.48 * x[:, 16:28],
            0.22 * x[:, 28:45],
            0.6 * x[:, 62:],
        ]
    )


class Head:
    def __init__(self, x, y):
        self.tasks = []
        for j in range(17):
            self.tasks.append(
                LogisticRegression(alpha=1 / 1.2, max_iter=500).fit(
                    design(x[:, j]), y[:, j]
                )
            )
        shared = x.reshape(-1, x.shape[-1])
        self.tree = HistGradientBoostingClassifier(
            max_iter=95,
            max_leaf_nodes=12,
            min_samples_leaf=30,
            l2_regularization=3.5,
            learning_rate=0.07,
            random_state=61214,
            early_stopping=False,
        ).fit(shared, y.ravel())

    def components(self, x):
        local = np.stack(
            [expand(m, design(x[:, j])) for j, m in enumerate(self.tasks)], axis=1
        )
        pooled = self.tree.predict_proba(x.reshape(-1, x.shape[-1])).reshape(-1, 17, 3)
        return local, pooled

    def predict(self, x):
        local, pooled = self.components(x)
        return normalized(0.60 * local + 0.40 * pooled)


def centered(logits):
    return logits - logits.mean(axis=-1, keepdims=True)


class Correction:
    """Regularized residual log-odds. Zero correction recovers the non-LLM model."""

    def __init__(self, probs, logits, labels):
        x = centered(logits.reshape(-1, 3))
        self.mu = x.mean(axis=0)
        x = (x - self.mu) / 2
        lp = np.log(normalized(probs.reshape(-1, 3)))
        y = np.eye(3)[labels.ravel()]

        def loss(flat):
            w = flat.reshape(3, 3)
            z = lp + x @ w
            value = (logsumexp(z, axis=1) - (y * z).sum(axis=1)).sum() + 25 * (
                w * w
            ).sum()
            gradient = x.T @ (softmax(z, axis=1) - y) + 50 * w
            return value, gradient.ravel()

        fit = minimize(loss, np.zeros(9), method="L-BFGS-B", jac=True)
        if not fit.success:
            raise ValueError("Could not fit FLAN residual")
        self.w = fit.x.reshape(3, 3)

    def predict(self, probs, logits):
        adjustment = ((centered(logits) - self.mu) / 2) @ self.w
        return softmax(np.log(normalized(probs)) + adjustment, axis=-1)
