"""Paired SOH evaluation of turning-point versus pulse-only impedance features.

From the project root: python -X utf8 repro/exp_l9_lmo10_paired.py
Run the available 25 Ah smoke dataset with --capacity-ah 25 --out-dir repro/out/l9_smoke25.
"""
from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass, field
from datetime import datetime
import importlib.util
import json
from pathlib import Path
import re
import sys
from zipfile import BadZipFile

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from repro import exp_l8_two_paths as l8
from repro.src import idwridge, pulse

OFFICIAL = re.compile(
    r"LMO_C_(?P<capacity>\d+)_B_(?P<number>\d+)_SOC_(?P<soc_min>\d+)-(?P<soc_max>\d+)"
    r"_Part_(?P<part>\d+)-(?P<parts>\d+)_ID_(?P<id>[^.]+)\.xlsx", re.IGNORECASE
)
LOCAL = re.compile(r"LMO(?P<capacity>\d+)_B(?P<number>\d+)_SOC(?P<soc_min>\d+)-(?P<soc_max>\d+)\.xlsx",
                   re.IGNORECASE)
ALPHAS = (0.001, 0.01, 0.1, 1.0, 10.0, 100.0, 1000.0)
METHODS = ("turnpoint", "waveform")
FEATURES = tuple(l8.FEATURES)


@dataclass
class CellFiles:
    cell_id: str
    soc_min: int
    soc_max: int
    total_parts: int
    files: dict[int, Path] = field(default_factory=dict)


def l8_for_current(current):
    """Keep L8's current-specific checks and fitting in a private module instance."""
    spec = importlib.util.spec_from_file_location("_l9_l8_helpers", l8.__file__)
    helpers = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helpers)
    helpers.CURRENT = current
    return helpers


def labels_from_table(path, capacity):
    frame = pd.read_excel(path, sheet_name="SOC ALL", dtype={"ID": str})
    frame = frame.loc[frame.Qn.eq(capacity) & frame.Pt.eq(5)].copy()
    if frame.empty:
        raise ValueError(f"No 5-second samples for {capacity} Ah in {path}")
    frame["ID"] = frame.ID.str.strip()
    if frame.ID.isna().any() or frame.ID.eq("").any() or frame.duplicated(["ID", "SOC"]).any():
        raise ValueError("Missing ID or duplicate (ID, SOC) labels in the processed table")
    labels = {}
    number_ids = {}
    for row in frame.to_dict("records"):
        cell_id = row["ID"]
        if int(row["SOC"]) != row["SOC"]:
            raise ValueError(f"Nonintegral SOC for {cell_id}: {row['SOC']}")
        number = int(row["No."])
        number_ids.setdefault(number, set()).add(cell_id)
        y, q = float(row["SOH"]), float(row["Q"])
        if not (np.isfinite(y) and y > 0 and np.isclose(y, q / capacity, rtol=0, atol=1e-6)):
            raise ValueError(f"Invalid capacity/SOH label for {cell_id}")
        labels[(cell_id, int(row["SOC"]))] = row
    for cell_id, group in frame.groupby("ID"):
        if not np.allclose(group.SOH, group.SOH.iloc[0], rtol=0, atol=1e-6):
            raise ValueError(f"SOH varies within physical cell {cell_id}")
    return labels, number_ids


def discover_files(directory, capacity, number_ids, selected, custom):
    groups = {}
    ignored = []
    selected = set(selected)
    for path in sorted(directory.glob("*.xlsx")):
        match = custom.fullmatch(path.name) if custom else (OFFICIAL.fullmatch(path.name) or LOCAL.fullmatch(path.name))
        if match is None:
            ignored.append(path.name)
            continue
        parts = match.groupdict()
        if parts.get("capacity") and int(parts["capacity"]) != capacity:
            continue
        cell_id = parts.get("id")
        if not cell_id:
            choices = number_ids.get(int(parts["number"]), set()) if parts.get("number") else set()
            if len(choices) != 1:
                ignored.append(f"{path.name}: cell number not uniquely matched by processed table")
                continue
            cell_id = next(iter(choices))
        if selected and cell_id not in selected:
            continue
        low, high = int(parts.get("soc_min") or 5), int(parts["soc_max"])
        part, total = int(parts.get("part") or 1), int(parts.get("parts") or 1)
        cell = groups.setdefault(cell_id, CellFiles(cell_id, low, high, total))
        if ((cell.soc_min, cell.soc_max, cell.total_parts) != (low, high, total)
                or part in cell.files or not (1 <= part <= total)):
            raise ValueError(f"Conflicting or duplicate raw-file part for {cell_id}: {path.name}")
        cell.files[part] = path
    return groups, ignored


def step_specs(path, socs, current, processed):
    """L8's official workstep indices with an amplitude check in amperes."""
    rows = l8.workstep.read_sheet(path)
    matrix = l8.workstep.to_matrix(rows)
    current_tolerance = 0.2
    specs, failures = {}, {}
    for endpoint in l8.workstep.extract_features(matrix, socs, pt=5, u_max=5):
        soc = endpoint["SOC"]
        try:
            pre_index = 5 - 1 + 202 * (soc // 5 - 1) + 2 + 20 * 9 + 1
            worksteps = rows[pre_index:pre_index + 3]
            if len(worksteps) != 3:
                raise ValueError("missing workstep")
            pre, charge, rest = (float(r[13]) for r in worksteps)
            if not (abs(pre) < 0.05 and abs(charge - current) < current_tolerance and abs(rest) < 0.05):
                raise ValueError(f"unexpected workstep current A: {pre}, {charge}, {rest}")
            keys = [(int(r[1]), int(r[3])) for r in worksteps]
            windows = [(datetime.fromisoformat(r[8]), datetime.fromisoformat(r[25])) for r in worksteps]
            points = np.array([endpoint[f"U{i}"] for i in range(1, 6)])
            official = np.array([float(processed[soc][f"U{i}"]) for i in range(1, 6)])
            delta_mv = (points - official) * 1000
            if not np.all(np.isfinite(delta_mv)) or np.max(abs(delta_mv)) > l8.ENDPOINT_TOLERANCE_V * 1000:
                raise ValueError(f"workstep vs processed U1..U5 mismatch (mV): {delta_mv.tolist()}")
            specs[soc] = (keys, windows, points, delta_mv)
        except (ValueError, KeyError, TypeError, IndexError) as exc:
            failures[soc] = str(exc)
    return specs, failures


def read_parts(cell, specs):
    found = {}
    errors = {}
    for number, path in sorted(cell.files.items()):
        try:
            by_key = l8.read_traces(path, {soc: spec[:3] for soc, spec in specs.items()})
            for key, rows in by_key.items():
                if not rows:
                    continue
                merged = found.setdefault(key, {})
                for timestamp, voltage, current in rows:
                    value = (voltage, current)
                    if timestamp in merged and merged[timestamp] != value:
                        raise ValueError(f"conflicting duplicate timestamp for workstep {key}")
                    merged[timestamp] = value
        except (OSError, ValueError, KeyError, IndexError, BadZipFile) as exc:
            errors[str(number)] = str(exc)
    traces = {key: [(t, *pair) for t, pair in sorted(rows.items())] for key, rows in found.items()}
    satisfied = all(all(key in traces for key in spec[0]) for spec in specs.values())
    # Conflicting records leave provenance ambiguous even if each step has samples.
    conflict = any(reason.startswith("conflicting duplicate") for reason in errors.values())
    return traces, errors, (satisfied and not conflict), conflict


def compare_cell(cell, socs, labels, current, helpers):
    audits = {soc: {"cell_id": cell.cell_id, "soc_percent": soc, "status": "unprocessed",
                    "eligible": False, "soh": None} for soc in socs}
    records = []
    processed = {soc: labels[(cell.cell_id, soc)] for soc in socs if (cell.cell_id, soc) in labels}
    for soc, row in audits.items():
        if soc in processed:
            row["soh"] = float(processed[soc]["SOH"])
        if not cell.soc_min <= soc <= cell.soc_max:
            row["status"] = "outside_raw_filename_soc_range"
        elif soc not in processed:
            row["status"] = "missing_processed_id_soc_label"
    targets = [soc for soc, row in audits.items() if row["status"] == "unprocessed"]
    inventory = {"cell_id": cell.cell_id, "files": {str(k): str(v) for k, v in cell.files.items()},
                 "missing_parts": sorted(set(range(1, cell.total_parts + 1)) - set(cell.files)),
                 "declared_soc_range": [cell.soc_min, cell.soc_max]}
    if not targets:
        return records, list(audits.values()), inventory
    try:
        if 1 not in cell.files:
            raise ValueError("Part 1 is required for the workstep layer")
        specs, spec_failures = step_specs(cell.files[1], targets, current, processed)
    except (OSError, ValueError, KeyError, IndexError, BadZipFile) as exc:
        for soc in targets:
            audits[soc].update(status="workstep_read_failed", detail=str(exc))
        return records, list(audits.values()), inventory
    traces, errors, satisfied, conflict = read_parts(cell, specs)
    inventory.update(record_part_errors=errors, any_records_missing=not satisfied)
    for soc in targets:
        row = audits[soc]
        if soc not in specs:
            row.update(status="workstep_alignment_failed", detail=spec_failures.get(soc, "missing U1..U5"))
            continue
        if conflict:
            row.update(status="conflicting_raw_records", detail=errors)
            continue
        keys, windows, points, delta_mv = specs[soc]
        row["workstep_vs_processed_endpoint_delta_mv"] = delta_mv.tolist()
        audit, failures, trace = helpers.audit_trace(keys, windows, points, traces)
        row.update(audit)
        if failures:
            row.update(status=";".join(failures))
            continue
        theta = pulse.invert_turnpoints(*points, current, pulse_s=5, rest_s=75,
                                        tau1=l8.TAU[0], tau2=l8.TAU[1])
        fit, trials = helpers.fit_all_starts(*trace, points[0])
        row.update(selected_fit=fit, fit_trials=trials)
        if theta is None or fit is None:
            row.update(status="feature_extraction_failed")
            continue
        turnpoint = pulse.four_features(theta)
        if not np.all(np.isfinite(turnpoint)) or not (np.all(turnpoint[::2] > 0) and np.all(turnpoint[1::2] < 0)):
            row.update(status="invalid_turnpoint_impedance")
            continue
        row.update(status="paired", turnpoint_features_ohm=turnpoint.tolist())
        records.append((cell.cell_id, soc, row["soh"], turnpoint.tolist(), fit["features_ohm"]))
    return records, list(audits.values()), inventory


def fold_plan(cells, fold_count, seed):
    rng = np.random.default_rng(seed)
    outer = {}
    for held in cells:
        training = [c for c in cells if c != held]
        outer[held] = [fold.tolist() for fold in np.array_split(rng.permutation(training),
                                                               min(fold_count, len(training)))]
    return outer


def paired_oof(ids, soc, y, z_by_path, capacity, plan):
    predictions = {name: np.full(len(y), np.nan) for name in METHODS}
    fixed = {name: {a: np.full(len(y), np.nan) for a in ALPHAS} for name in METHODS}
    diagnostics = {}
    cn = np.full(len(y), capacity)
    design = {"use_soc": False, "use_parabola": True, "use_capacity_norm": True}
    for held, folds in plan.items():
        test = ids == held
        train = ~test
        diagnostics[held] = {}
        for path, z in z_by_path.items():
            by_alpha = {a: [] for a in ALPHAS}
            for val_ids in folds:
                val = np.isin(ids, val_ids)
                fit = train & ~val
                phi_fit, st = idwridge.make_design(z[fit], cn[fit], soc[fit], **design)
                phi_val, _ = idwridge.make_design(z[val], cn[val], soc[val], standard=st, **design)
                w = idwridge.idw_weights(y[fit])
                for a in ALPHAS:
                    coef = idwridge.weighted_ridge_fit(phi_fit, y[fit], w, a)
                    by_alpha[a].append(idwridge.rmse(y[val], phi_val @ coef))
            scores = {a: float(np.mean(values)) for a, values in by_alpha.items()}
            # With just one training cell in an inner fold, the label is constant
            # and all alphas should tie. Use a fixed diagnostic alpha for 3 cells.
            if len(plan) == 3:
                best = 1.0
            else:
                low = min(scores.values())
                best = next(a for a, score in scores.items() if np.isclose(score, low, rtol=0, atol=1e-12))
            phi_train, st = idwridge.make_design(z[train], cn[train], soc[train], **design)
            phi_test, _ = idwridge.make_design(z[test], cn[test], soc[test], standard=st, **design)
            w = idwridge.idw_weights(y[train])
            for a in ALPHAS:
                coef = idwridge.weighted_ridge_fit(phi_train, y[train], w, a)
                fixed[path][a][test] = phi_test @ coef
            predictions[path][test] = fixed[path][best][test]
            diagnostics[held][path] = {
                "alpha": best, "inner_mean_rmse_pp": {a: 100 * e for a, e in scores.items()},
                "alpha_policy": "fixed alpha=1 for a three-cell diagnostic" if len(plan) == 3
                else "minimum inner mean RMSE; smallest alpha for numerical ties",
            }
    if not all(np.all(np.isfinite(v)) for v in predictions.values()):
        raise ValueError("Incomplete or nonfinite OOF predictions")
    return predictions, fixed, diagnostics


def errors(y, p):
    result = {f"{k}_rmse_pp": idwridge.rmse(y, p[k]) * 100 for k in METHODS}
    result.update({f"{k}_mae_pp": idwridge.mae(y, p[k]) * 100 for k in METHODS})
    result["delta_rmse_pp"] = result["waveform_rmse_pp"] - result["turnpoint_rmse_pp"]
    return result


def evaluate(records, capacity, args):
    cells = sorted({r[0] for r in records})
    if len(cells) < 3:
        return [], [], {"status": "insufficient_cells_for_nested_lobo", "minimum_cells": 3,
                        "n_cells": len(cells), "n_rows": len(records)}
    ids = np.array([r[0] for r in records])
    soc = np.array([r[1] for r in records])
    y = np.array([r[2] for r in records])
    z = {k: np.array([r[i] for r in records]) for i, k in enumerate(METHODS, 3)}
    plan = fold_plan(cells, args.inner_folds, args.seed)
    pred, fixed, diagnostics = paired_oof(ids, soc, y, z, capacity, plan)
    rows, cell_rows = [], []
    for i, (cell, level, label, *_features) in enumerate(records):
        row = {"cell_id": cell, "soc_percent": level, "soh": label, "capacity_ah": capacity}
        for method in METHODS:
            row.update({f"{method}_pred_soh": float(pred[method][i]),
                        f"{method}_error_pp": float(100 * (pred[method][i] - y[i])),
                        f"{method}_alpha": diagnostics[cell][method]["alpha"]})
            row.update({f"{method}_{name}_ohm": float(value) for name, value in zip(FEATURES, z[method][i])})
        rows.append(row)
    omit = {}
    cell_sse, n_by_cell = [], []
    for cell in cells:
        mask = ids == cell
        p = {k: pred[k][mask] for k in METHODS}
        cell_rows.append(dict(cell_id=cell, n_soc=int(mask.sum()), soh=float(y[mask][0]),
                              **errors(y[mask], p)))
        cell_sse.append([np.sum((y[mask] - p[k]) ** 2) for k in METHODS])
        n_by_cell.append(int(mask.sum()))
        omit[cell] = errors(y[~mask], {k: pred[k][~mask] for k in METHODS})
    result = dict(status="computed", n_cells=len(cells), n_rows=len(rows), **errors(y, pred),
                  mean_cell_rmse_pp={k: float(np.mean([r[f"{k}_rmse_pp"] for r in cell_rows])) for k in METHODS},
                  cells_with_waveform_rmse_lower=sum(r["delta_rmse_pp"] < 0 for r in cell_rows),
                  shared_inner_validation_cells=plan, by_held_out_cell=diagnostics,
                  fixed_alpha_sensitivity={a: errors(y, {k: fixed[k][a] for k in METHODS}) for a in ALPHAS},
                  omit_one_test_cell_without_refitting=omit)
    if args.bootstrap > 0:
        rng = np.random.default_rng(args.seed + 1)
        picks = rng.integers(len(cells), size=(args.bootstrap, len(cells)))
        rmse = 100 * np.sqrt(np.asarray(cell_sse)[picks].sum(axis=1) /
                             np.asarray(n_by_cell)[picks].sum(axis=1)[:, None])
        delta = rmse[:, 1] - rmse[:, 0]
        result["cell_bootstrap_on_fixed_oof"] = {"draws": args.bootstrap,
            "delta_rmse_percentiles_2_5_50_97_5_pp": np.percentile(delta, [2.5, 50, 97.5]).tolist(),
            "interpretation": "Descriptive sensitivity conditional on trained models; small cohorts and shared training folds limit inference."}
    return rows, cell_rows, result


def write_csv(path, rows, columns):
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, default=ROOT / "data/raw")
    parser.add_argument("--out-dir", type=Path, default=ROOT / "repro/out")
    parser.add_argument("--processed-table", type=Path, help="Defaults to PulseBat table matching capacity.")
    parser.add_argument("--capacity-ah", type=int, choices=(10, 25), default=10)
    parser.add_argument("--filename-regex", help="Full filename regex with named soc_max and id (or number) groups. Optional groups: capacity, soc_min, part, parts.")
    parser.add_argument("--cell-id", action="append", default=[], help="Limit to specified physical ID; repeatable. Bypasses the default manifest.")
    parser.add_argument("--manifest", type=Path, help="Manifest with records[].cell_id. The official L9 manifest is used by default for 10 Ah if present.")
    parser.add_argument("--soc-max", type=int, default=50, help="Analyze SOC 5%% through this value inclusive in 5%% steps.")
    parser.add_argument("--allow-partial", action="store_true", help="Include cells with an incomplete paired SOC grid; descriptive only.")
    parser.add_argument("--inner-folds", type=int, default=4)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--bootstrap", type=int, default=2000, help="Number of descriptive cell bootstrap draws; 0 disables.")
    args = parser.parse_args()
    if not 5 <= args.soc_max <= 90 or args.soc_max % 5 or args.inner_folds < 2 or args.bootstrap < 0 or args.seed < 0:
        parser.error("SOC max must be a multiple of 5 in [5, 90], inner folds >= 2, and seed/bootstrap >= 0")
    if not args.input_dir.is_dir():
        parser.error(f"Raw input directory does not exist: {args.input_dir}")
    try:
        custom = re.compile(args.filename_regex, re.IGNORECASE) if args.filename_regex else None
    except re.error as exc:
        parser.error(str(exc))
    if custom and ("soc_max" not in custom.groupindex or not {"id", "number"} & set(custom.groupindex)):
        parser.error("--filename-regex requires named soc_max and id or number groups")
    if args.capacity_ah == 25 and args.out_dir.resolve() == (ROOT / "repro/out").resolve():
        parser.error("25 Ah diagnostic run requires a separate --out-dir")
    capacity = args.capacity_ah
    table = args.processed_table or ROOT / "data/pulsebat" / f"LMO_{capacity}Ah_W_5000.xlsx"
    labels, number_ids = labels_from_table(table, capacity)
    default_manifest = ROOT / "repro/out/l9_download_manifest.json"
    manifest_path = args.manifest
    if manifest_path and args.cell_id:
        parser.error("Use --manifest or --cell-id, not both")
    if not manifest_path and not args.cell_id and capacity == 10 and default_manifest.is_file():
        manifest_path = default_manifest
    manifest_status = None
    selected = args.cell_id
    if manifest_path:
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            selected = [str(row["cell_id"]).strip() for row in manifest["records"]]
            manifest_status = manifest.get("status")
            if not selected or any(not x for x in selected) or len(set(selected)) != len(selected):
                raise ValueError("manifest requires unique nonempty physical IDs")
            valid_ids = {cell for cell, _ in labels}
            if unknown := sorted(set(selected) - valid_ids):
                raise ValueError(f"manifest IDs missing from processed table: {unknown}")
        except (OSError, ValueError, KeyError, TypeError) as exc:
            parser.error(f"Invalid manifest {manifest_path}: {exc}")
    groups, ignored = discover_files(args.input_dir, capacity, number_ids, selected, custom)
    current = capacity * 0.5
    helpers = l8_for_current(current)
    socs = list(range(5, args.soc_max + 1, 5))
    all_audits, inventory, records = [], [], []
    for cell in groups.values():
        paired, audit, files = compare_cell(cell, socs, labels, current, helpers)
        eligible = len(paired) == len(socs) or (args.allow_partial and bool(paired))
        for row in audit:
            row["eligible"] = eligible and row["status"] == "paired"
        if eligible:
            records.extend(paired)
        all_audits.extend(audit)
        inventory.append(dict(files, paired_rows=len(paired), eligible=eligible))
        print(f"{cell.cell_id}: {len(paired)}/{len(socs)} SOC pairs; eligible={eligible}", flush=True)
    missing = sorted(set(selected) - groups.keys())
    for cell_id in missing:
        all_audits.extend({"cell_id": cell_id, "soc_percent": s, "status": "missing_requested_raw_file",
                           "eligible": False} for s in socs)
    records.sort(key=lambda row: (row[0], row[1]))
    oof, per_cell, result = evaluate(records, capacity, args)
    summary = dict(experiment="L9 10 Ah paired SOH" if capacity == 10 else "25 Ah diagnostic only",
                   config={"capacity_ah": capacity, "processed_table": str(table), "input_dir": str(args.input_dir),
                           "soc_levels": socs, "allow_partial": args.allow_partial, "seed": args.seed,
                           "inner_folds_target": args.inner_folds, "alpha_grid": ALPHAS,
                           "pulse": f"0.5C charge, {current:g} A, 5 s; sign passed to fit is negative",
                           "feature_paths": {"turnpoint": "workstep U1..U5; includes 75 s rest endpoints; fixed taus",
                                             "waveform": "charge-only voltage trace; same fixed workstep U1; fitted taus"},
                           "turnpoint_tau_s": l8.TAU, "starts_r0_r1_tau1_r2_tau2": l8.STARTS,
                           "regression_inputs": "four capacity-normalised impedance terms and (SOC-50)^2; no raw SOC",
                           "delta_definition": "waveform minus turnpoint; negative means waveform has lower error",
                           "limitations": "Tang describes discharge and TRF. L9 uses charge and existing bounded LM. Paths differ in use of rest endpoints and fixed vs fitted taus. Fit gives no solver exit status. No EIS reference."},
                   file_inventory=inventory, manifest={"path": str(manifest_path) if manifest_path else None,
                       "status": manifest_status, "selected_ids": sorted(selected)},
                   missing_requested_ids=missing, ignored_input_files=ignored,
                   expected_soc_rows=len(all_audits), paired_features_rows=sum(r["status"] == "paired" for r in all_audits),
                   failed_soc_rows=sum(r["status"] != "paired" for r in all_audits), evaluation=result,
                   audits=all_audits)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    oof_cols = ["cell_id", "soc_percent", "soh", "capacity_ah"]
    for k in METHODS:
        oof_cols.extend([f"{k}_pred_soh", f"{k}_error_pp", f"{k}_alpha", *(f"{k}_{f}_ohm" for f in FEATURES)])
    status = "blocked_no_raw_files" if not groups else result["status"]
    result["status"] = status
    if oof:
        write_csv(args.out_dir / "l9_paired_oof.csv", oof, oof_cols)
        write_csv(args.out_dir / "l9_per_cell.csv", per_cell, ["cell_id", "n_soc", "soh", "turnpoint_rmse_pp",
            "waveform_rmse_pp", "turnpoint_mae_pp", "waveform_mae_pp", "delta_rmse_pp"])
    if all_audits and groups:
        write_csv(args.out_dir / "l9_qc.csv", all_audits, ["cell_id", "soc_percent", "soh", "status", "eligible",
            "detail", "pulse_start", "pulse_end", "n_pulse", "duration_s", "median_dt_ms", "max_dt_ms", "current_min_a",
            "current_max_a", "rest_duration_s", "pre_gap_s", "endpoint_delta_mv", "workstep_vs_processed_endpoint_delta_mv"])
    summary["artifacts_for_this_run"] = (["l9_paired_oof.csv", "l9_per_cell.csv"] if oof else []) + (
        ["l9_qc.csv"] if all_audits and groups else [])
    (args.out_dir / "l9_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2,
                                                           allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({"experiment": summary["experiment"], **{k: result[k] for k in
          ("status", "n_cells", "n_rows", "turnpoint_rmse_pp", "waveform_rmse_pp", "delta_rmse_pp") if k in result}},
          ensure_ascii=False), flush=True)
    return 0 if result["status"] == "computed" else 2


if __name__ == "__main__":
    sys.exit(main())
