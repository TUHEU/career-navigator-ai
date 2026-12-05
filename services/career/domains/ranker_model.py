# -*- coding: utf-8 -*-
"""A small trained model: it learns how much each explained criterion counts.

It is a logistic regression written in pure Python (no numpy needed). Its inputs are the same ratios the explained
score already shows (skills, experience, languages, degree, closeness to the job
description), so a CV is still explained criterion by criterion. Only the weights
come from examples judged by a recruiter instead of being fixed by hand.

Never used as an automatic decision: the must-have filter and the human decision
stay as they are.
"""
import json
import math

FEATURES = ("must", "nice", "years", "languages", "degree", "similarity")
# A criterion the job does not define counts as satisfied; a missing similarity is neutral.
NEUTRAL = {"must": 1.0, "nice": 1.0, "years": 1.0, "languages": 1.0, "degree": 1.0, "similarity": 0.5}


def features(parts):
    """Vector of the criterion ratios (0-1), in the order of ``FEATURES``."""
    return [float(parts.get(name, NEUTRAL[name])) for name in FEATURES]


def _sigmoid(value):
    value = max(-30.0, min(30.0, value))
    return 1.0 / (1.0 + math.exp(-value))


class TrainedModel:
    def __init__(self, weights=None, bias=0.0, meta=None):
        self.weights = [float(w) for w in (weights if weights is not None else [0.0] * len(FEATURES))]
        if len(self.weights) != len(FEATURES):
            raise ValueError("the model needs %d weights" % len(FEATURES))
        self.bias = float(bias)
        self.meta = dict(meta or {})

    def probability(self, parts):
        """Chance (0-1) that HR would shortlist this CV for the job."""
        total = self.bias + sum(w * x for w, x in zip(self.weights, features(parts)))
        return _sigmoid(total)

    def score(self, parts):
        return round(100.0 * self.probability(parts), 1)

    def contributions(self, parts):
        """What each criterion adds to the model's raw output (before the sigmoid)."""
        return {name: w * x for name, w, x in zip(FEATURES, self.weights, features(parts))}

    def to_dict(self):
        return {"features": list(FEATURES), "weights": [round(w, 6) for w in self.weights],
                "bias": round(self.bias, 6), "meta": self.meta}

    @classmethod
    def from_dict(cls, data):
        if list(data.get("features", [])) != list(FEATURES):
            raise ValueError("the model was trained on other criteria")
        return cls(data["weights"], data.get("bias", 0.0), data.get("meta"))

    def save(self, path):
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(self.to_dict(), fh, indent=2, ensure_ascii=False)
            fh.write("\n")

    @classmethod
    def load(cls, path):
        with open(path, encoding="utf-8") as fh:
            return cls.from_dict(json.load(fh))


def log_loss(model, samples):
    total = 0.0
    for parts, label in samples:
        p = min(max(model.probability(parts), 1e-9), 1.0 - 1e-9)
        total -= math.log(p) if label else math.log(1.0 - p)
    return total / len(samples)


def train(samples, epochs=2000, rate=1.5, l2=0.001):
    """Fit the weights on ``samples``: a list of ``(parts, label)`` where ``parts`` maps a
    criterion name to its ratio and ``label`` is 1 when HR shortlisted the CV, else 0.

    Full-batch gradient descent with a small L2 penalty: deterministic, no random seed."""
    if not samples:
        raise ValueError("no training samples")
    data = [(features(parts), 1.0 if label else 0.0) for parts, label in samples]
    count, dim = len(data), len(FEATURES)
    weights, bias = [0.0] * dim, 0.0
    for _ in range(epochs):
        grad_w, grad_b = [0.0] * dim, 0.0
        for x, y in data:
            error = _sigmoid(bias + sum(w * v for w, v in zip(weights, x))) - y
            grad_b += error
            for i in range(dim):
                grad_w[i] += error * x[i]
        weights = [w - rate * (g / count + l2 * w) for w, g in zip(weights, grad_w)]
        bias -= rate * grad_b / count
    model = TrainedModel(weights, bias, {"samples": count, "epochs": epochs, "l2": l2})
    model.meta["log_loss"] = round(log_loss(model, samples), 4)
    return model
