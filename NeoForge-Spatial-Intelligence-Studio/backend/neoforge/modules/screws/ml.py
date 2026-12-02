"""Optional machine-learning re-scoring of screw candidates (trained locally from user-reviewed detections)."""
from __future__ import annotations

import json
import time

import joblib
import numpy as np

from ...config import paths

MODEL = paths.models / "screw_rf.joblib"
TRAIN = paths.models / "screw_train.npz"
META = paths.models / "screw_model.json"


def status() -> dict:
    if META.exists():
        return json.loads(META.read_text())
    n = int(np.load(TRAIN, allow_pickle=False)["y"].shape[0]) if TRAIN.exists() else 0
    return {"trained": False, "samples": n, "positives": 0, "negatives": 0, "cv_accuracy": None}


def add_samples(X: np.ndarray, y: np.ndarray, job_id: str = "") -> dict:
    """Store reviewed samples; samples from the same job replace its earlier ones (no duplicate inflation)."""
    tags = np.array([job_id] * len(y))
    if TRAIN.exists():
        d = np.load(TRAIN, allow_pickle=False)
        if d["X"].shape[1] == X.shape[1]:
            old_tags = d["job"] if "job" in d.files else np.array([""] * len(d["y"]))
            keep = (old_tags != job_id) if job_id else np.ones(len(old_tags), bool)
            X, y, tags = np.vstack([d["X"][keep], X]), np.concatenate([d["y"][keep], y]), np.concatenate([old_tags[keep], tags])
    np.savez(TRAIN, X=X, y=y, job=tags)
    return train()


def train() -> dict:
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.model_selection import StratifiedKFold, cross_val_score

    if not TRAIN.exists():
        return status()
    d = np.load(TRAIN, allow_pickle=False)
    X, y = d["X"], d["y"].astype(int)
    pos, neg = int((y == 1).sum()), int((y == 0).sum())
    info = {"trained": False, "samples": int(len(y)), "positives": pos, "negatives": neg, "cv_accuracy": None,
            "message": "Need at least 10 positive and 10 negative reviewed candidates to train."}
    if pos >= 10 and neg >= 10:
        clf = RandomForestClassifier(n_estimators=250, min_samples_leaf=2, class_weight="balanced", random_state=0, n_jobs=-1)
        folds = min(5, pos, neg)
        cv = float(cross_val_score(clf, X, y, cv=StratifiedKFold(folds, shuffle=True, random_state=0)).mean()) if folds >= 2 else None
        clf.fit(X, y)
        joblib.dump(clf, MODEL)
        info.update({"trained": True, "cv_accuracy": cv, "trained_at": time.time(),
                     "message": f"Random-forest trained on {len(y)} reviewed candidates. Cross-validated accuracy on YOUR labels "
                                f"({folds}-fold): {cv:.3f}. This estimate is only as representative as the labelled data."})
    META.write_text(json.dumps(info))
    return info


def reset() -> None:
    for f in (MODEL, TRAIN, META):
        if f.exists():
            f.unlink()


def predict(X: np.ndarray) -> np.ndarray | None:
    if not MODEL.exists() or not len(X):
        return None
    clf = joblib.load(MODEL)
    if clf.n_features_in_ != X.shape[1]:
        return None
    return clf.predict_proba(X)[:, list(clf.classes_).index(1)]
