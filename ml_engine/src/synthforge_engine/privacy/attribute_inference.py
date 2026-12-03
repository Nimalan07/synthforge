from typing import Any

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
from sklearn.metrics import accuracy_score, r2_score
from sklearn.preprocessing import LabelEncoder

from synthforge_engine.privacy.features import prepare_feature_matrices
from synthforge_engine.utility.preprocessing import infer_task_type


def run_attribute_inference_attack(
    real_df: pd.DataFrame,
    synthetic_df: pd.DataFrame,
    sensitive_columns: list[str] | None,
    quasi_identifier_columns: list[str] | None = None,
    random_seed: int = 42,
) -> dict[str, Any]:
    """Evaluate whether sensitive attributes can be inferred from quasi-identifiers using synthetic data."""
    if not sensitive_columns:
        return {
            "applicable": False,
            "reason": "No sensitive_columns specified for attribute inference attack",
            "attributes": {},
        }

    common_cols = [str(c) for c in real_df.columns if str(c) in synthetic_df.columns]
    results: dict[str, dict[str, Any]] = {}

    for target in sensitive_columns:
        if target not in common_cols:
            results[target] = {
                "applicable": False,
                "reason": f"Sensitive column '{target}' not present in both datasets",
            }
            continue

        qids = (
            [c for c in quasi_identifier_columns if c in common_cols and c != target]
            if quasi_identifier_columns
            else [c for c in common_cols if c != target]
        )
        if not qids:
            results[target] = {
                "applicable": False,
                "reason": "No quasi-identifier columns available",
            }
            continue

        syn_clean = synthetic_df.dropna(subset=[target]).reset_index(drop=True)
        real_clean = real_df.dropna(subset=[target]).reset_index(drop=True)
        if len(syn_clean) < 10 or len(real_clean) < 5:
            results[target] = {
                "applicable": False,
                "reason": "Insufficient non-null rows for attribute inference",
            }
            continue

        x_syn, x_real = prepare_feature_matrices(
            fit_df=syn_clean,
            target_dfs=[syn_clean, real_clean],
            feature_columns=qids,
        )

        task = infer_task_type(real_clean[target])
        if task == "classification":
            le = LabelEncoder()
            y_syn_raw = syn_clean[target].astype(str)
            y_real_raw = real_clean[target].astype(str)
            le.fit(pd.concat([y_syn_raw, y_real_raw], ignore_index=True))
            y_syn = le.transform(y_syn_raw)
            y_real = le.transform(y_real_raw)

            if len(np.unique(y_syn)) < 2:
                results[target] = {
                    "applicable": False,
                    "reason": "Synthetic data has fewer than 2 classes for this attribute",
                }
                continue

            clf = RandomForestClassifier(n_estimators=50, random_state=random_seed)
            clf.fit(x_syn, y_syn)
            preds = clf.predict(x_real)

            attack_score = float(accuracy_score(y_real, preds))
            majority_class = int(pd.Series(y_real).mode().iloc[0])
            baseline_score = float(np.mean(y_real == majority_class))
            advantage = max(0.0, attack_score - baseline_score)
            metric_name = "accuracy"
        else:
            y_syn = pd.to_numeric(syn_clean[target], errors="coerce").to_numpy(dtype=float)
            y_real = pd.to_numeric(real_clean[target], errors="coerce").to_numpy(dtype=float)
            reg = RandomForestRegressor(n_estimators=50, random_state=random_seed)
            reg.fit(x_syn, y_syn)
            preds = reg.predict(x_real)

            attack_score = float(r2_score(y_real, preds))
            baseline_score = 0.0
            advantage = max(0.0, attack_score)
            metric_name = "r2"

        risk_level = "high" if advantage >= 0.30 else "moderate" if advantage >= 0.15 else "low"
        results[target] = {
            "applicable": True,
            "task_type": task,
            "metric": metric_name,
            "attack_score": round(attack_score, 6),
            "baseline_score": round(baseline_score, 6),
            "inference_advantage": round(advantage, 6),
            "risk_indicator": risk_level,
            "quasi_identifiers_used": qids,
        }

    applicable_attrs = [v for v in results.values() if v.get("applicable")]
    return {
        "applicable": len(applicable_attrs) > 0,
        "attributes": results,
    }
