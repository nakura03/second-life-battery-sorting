"""Task B: compare turning points and pulse-only fitting on 47 real SOC records.

From the repository root: python -X utf8 repro/exp_l8_two_paths.py
"""
from __future__ import annotations

import csv
import json
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zipfile import ZipFile

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from repro.src import pulse
from repro.tools import workstep

CELLS = {
    "B157": ("515100102714", 70),
    "B61": ("515093002193", 80),
    "B90": ("515092905201", 85),
}
FEATURES = ("Z100_re", "Z100_im", "Z1_re", "Z1_im")
CURRENT = 12.5
TAU = (0.02, 150.0)
ENDPOINT_TOLERANCE_V = 0.002
# Input theta0 uses ohms and seconds internally, despite the returned theta
# using ohms and farads. These starts are fixed across all SOC records.
STARTS = ((0.003, 0.003, 0.5, 0.05, 150.0),
          (0.003, 0.003, 0.02, 0.05, 150.0),
          (0.003, 0.003, 0.10, 0.02, 3.0),
          (0.003, 0.003, 0.01, 0.005, 0.40))
LOWER = np.array([1e-5, 1e-5, 1e-4, 1e-5, 1e-2])
UPPER = np.array([0.5, 0.5, 1e3, 5.0, 1e5])
ROW_END = b"</x:row>"
HEADER_COLUMNS = {
    1: "绝对时间", 2: "实际电压(V)", 4: "实际电流(A)", 22: "步次", 23: "循环",
}
VALUES = re.compile(rb"<x:v>([^<]*)</x:v>")


def row_chunks(stream):
    """Yield bounded chunks ending at a complete worksheet row."""
    carry = b""
    while part := stream.read(4 * 1024 * 1024):
        data = carry + part
        end = data.rfind(ROW_END)
        if end == -1:
            carry = data
            continue
        end += len(ROW_END)
        yield data[:end]
        carry = data[end:]


def step_specs(path, soc_max):
    rows = workstep.read_sheet(path)
    mat = workstep.to_matrix(rows)
    specs = {}
    for feature in workstep.extract_features(mat, range(5, soc_max + 1, 5), pt=5, u_max=5):
        soc = feature["SOC"]
        # Official formula uses 0-based data-row index. rows includes the header.
        pre_index = 5 - 1 + 202 * (soc // 5 - 1) + 2 + 20 * 9 + 1
        records = [rows[pre_index + offset] for offset in range(3)]
        keys = [(int(r[1]), int(r[3])) for r in records]
        windows = [(datetime.fromisoformat(r[8]), datetime.fromisoformat(r[25])) for r in records]
        if not (abs(records[0][13]) < 0.05 and 12 < records[1][13] < 13
                and abs(records[2][13]) < 0.05):
            raise ValueError(f"{path.name}, SOC {soc}: unexpected workstep currents")
        specs[soc] = (keys, windows, np.array([feature[f"U{i}"] for i in range(1, 6)]))
    return specs


def read_traces(path, specs):
    """Filter complete XML rows by time prefix, then validate step and cycle."""
    wanted = {}
    prefixes = set()
    for keys, windows, _ in specs.values():
        for slot, (key, (first, last)) in enumerate(zip(keys, windows)):
            if slot == 0:
                first = last - timedelta(seconds=1)
            wanted[key] = (first - timedelta(milliseconds=20), last + timedelta(milliseconds=20), slot)
            minute = wanted[key][0].replace(second=0, microsecond=0)
            while minute <= wanted[key][1]:
                prefixes.add(minute.strftime("%Y-%m-%d %H:%M:").encode())
                minute += timedelta(minutes=1)
    if not wanted:
        return {}
    times = re.compile(rb"<x:v>((?:" + b"|".join(sorted(prefixes)) + rb")\d\d\.\d+)</x:v>")
    found = {key: [] for key in wanted}
    last_time = max(last for _, last, _ in wanted.values())
    last_stamp = last_time.isoformat(sep=" ", timespec="milliseconds").encode()
    with ZipFile(path) as zip_file:
        names = [s for s in ("记录层", "记录层-2", "记录层-3")
                 if s.encode() in zip_file.read("xl/workbook.xml")]
        if not names:
            raise ValueError(f"{path.name}: no record layers")
        for name in names:
            sheet = workstep._sheet_path(zip_file, name)
            with zip_file.open(sheet) as record_stream:
                for number, chunk in enumerate(row_chunks(record_stream)):
                    if number == 0:
                        header = VALUES.findall(chunk[:chunk.index(ROW_END)])
                        if any(header[i].decode() != label for i, label in HEADER_COLUMNS.items()):
                            raise ValueError(f"{path.name}, {name}: record columns changed")
                    for match in times.finditer(chunk):
                        start = chunk.rfind(b"<x:row ", 0, match.start())
                        end = chunk.index(ROW_END, match.end())
                        fields = VALUES.findall(chunk[start:end])
                        key = (int(fields[22]), int(fields[23]))
                        if key not in wanted:
                            continue
                        instant = datetime.fromisoformat(fields[1].decode())
                        first, last, slot = wanted[key]
                        if first <= instant <= last:
                            found[key].append((instant, float(fields[2]), float(fields[4])))
                    end = chunk.rfind(b"<x:row ")
                    last = VALUES.findall(chunk[end:])
                    if len(last) > 1 and last[1] > last_stamp:
                        return found
    return found


def audit_trace(keys, windows, points, found):
    pre, charge, rest = (found.get(key, []) for key in keys)
    audit = {"pulse_step": keys[1][0], "pulse_cycle": keys[1][1],
             "n_pulse": len(charge), "n_pre": len(pre), "n_rest": len(rest)}
    if not all((pre, charge, rest)):
        return audit, ["missing_record_layer_workstep"], None
    t = np.array([(a[0] - charge[0][0]).total_seconds() for a in charge])
    v = np.array([a[1] for a in charge])
    amps = np.array([a[2] for a in charge])
    measured = np.array([pre[-1][1], v[0], v[-1], rest[0][1], rest[-1][1]])
    delta = measured - points
    pre_gap = (charge[0][0] - pre[-1][0]).total_seconds()
    dt = np.diff(t)
    audit.update(
        pulse_start=charge[0][0].isoformat(), pulse_end=charge[-1][0].isoformat(),
        pre_time=pre[-1][0].isoformat(), pre_gap_s=pre_gap, duration_s=float(t[-1]),
        median_dt_ms=float(np.median(dt) * 1000) if dt.size else None,
        max_dt_ms=float(max(dt) * 1000) if dt.size else None,
        current_min_a=float(min(amps)), current_max_a=float(max(amps)),
        rest_duration_s=(rest[-1][0] - rest[0][0]).total_seconds(),
        endpoint_delta_mv={f"U{i}": float(x * 1000) for i, x in enumerate(delta, 1)},
        step_u1_to_u5_v=points.tolist(), record_u1_to_u5_v=measured.tolist(),
    )
    failures = []
    if not (490 <= len(t) <= 510 and 4.95 <= t[-1] <= 5.05 and np.all(dt > 0)
            and 0.009 <= np.median(dt) <= 0.011 and max(dt) <= 0.025):
        failures.append("pulse_sampling_or_duration")
    if not (0 < pre_gap < 1 and abs(pre[-1][2]) < 0.05
            and (rest[0][0] - charge[-1][0]).total_seconds() > 0):
        failures.append("wrong_pre_or_post_window")
    if not (np.all(abs(amps - CURRENT) < 0.2) and abs(rest[0][2]) < 0.05
            and abs(audit["rest_duration_s"] - 75) < 0.1):
        failures.append("current_direction_amplitude_or_rest")
    if max(abs(delta)) > ENDPOINT_TOLERANCE_V:
        failures.append("endpoint_voltage_mismatch")
    return audit, failures, (t, v)


def fit_all_starts(t, v, u0):
    candidates = []
    trials = []
    for start_idx, start in enumerate(STARTS, 1):
        try:
            theta, sse = pulse.fit_pulse(t, v, -CURRENT, u0_init=u0, theta0=start)
            if not (np.all(np.isfinite(theta)) and np.all(theta > 0) and np.isfinite(sse)):
                raise ValueError("nonfinite or nonpositive fitting result")
            z = pulse.four_features(theta)
            if not (np.all(np.isfinite(z)) and np.all(z[::2] > 0) and np.all(z[1::2] < 0)):
                raise ValueError("nonphysical impedance signs or nonfinite features")
            parameters = theta.copy()
            parameters[[2, 4]] *= theta[[1, 3]]
            near_boundary = np.isclose(parameters, LOWER, rtol=0.01, atol=0) | np.isclose(
                parameters, UPPER, rtol=0.01, atol=0)
            trial = {"start": start_idx, "voltage_rmse_mv": float(np.sqrt(sse / len(t)) * 1000),
                     "max_abs_voltage_residual_mv": float(max(abs(pulse.rc_voltage(
                         t, u0, -CURRENT, *theta) - v)) * 1000),
                     "parameters_r0_r1_tau1_r2_tau2": parameters.tolist(),
                     "features_ohm": z.tolist(),
                     "near_bound": [name for name, hit in zip(("R0", "R1", "tau1", "R2", "tau2"),
                                                             near_boundary) if hit]}
            candidates.append((sse, trial, z))
        except (ArithmeticError, np.linalg.LinAlgError, ValueError) as err:
            trial = {"start": start_idx, "error": str(err)}
        trials.append(trial)
    if not candidates:
        return None, trials
    best = min(candidates, key=lambda c: c[0]); _, selected, z = best
    selected = dict(selected)
    near = [z_i for _, diag, z_i in candidates
            if diag["voltage_rmse_mv"] <= selected["voltage_rmse_mv"] + 0.02]
    selected["near_equal_residual_candidates"] = len(near)
    selected["near_equal_fit_feature_spread_percent"] = (
        np.ptp(np.asarray(near), axis=0) / abs(z) * 100).tolist()
    return selected, trials


def summarise(rows):
    good = [row for row in rows if row["status"] == "computed"]
    signed = np.array([r["relative_difference_percent"] for r in good])
    absolute = abs(signed)
    return {
        "n_features": len(good), "failed_soc": len({(r["cell"], r["soc_percent"]) for r in rows
                                                      if r["status"] != "computed"}),
        "median_signed_percent": float(np.median(signed)) if len(signed) else None,
        "mean_absolute_percent": float(np.mean(absolute)) if len(absolute) else None,
        "median_absolute_percent": float(np.median(absolute)) if len(absolute) else None,
        "max_absolute_percent": float(max(absolute)) if len(absolute) else None,
    }


def main():
    rows, audits = [], []
    for cell, (cell_id, soc_max) in CELLS.items():
        path = ROOT / "data" / "raw" / f"LMO25_{cell}_SOC5-{soc_max}.xlsx"
        specs = step_specs(path, soc_max)
        found = read_traces(path, specs)
        for soc in range(5, soc_max + 1, 5):
            record = {"cell": cell, "cell_id": cell_id, "soc_percent": soc}
            issues = ["missing_workstep_endpoints"]
            if soc in specs:
                keys, windows, points = specs[soc]
                audit, issues, arrays = audit_trace(keys, windows, points, found)
                record.update(audit)
            if not issues:
                theta = pulse.invert_turnpoints(*points, CURRENT, pulse_s=5, rest_s=75,
                                               tau1=TAU[0], tau2=TAU[1])
                fit, trials = fit_all_starts(*arrays, points[0])
                record.update(selected_fit=fit, fit_trials=trials)
                if theta is None or fit is None:
                    issues.append("turnpoint_inversion_or_full_fit_failed")
                else:
                    z_turn = pulse.four_features(theta)
                    if not np.all(np.isfinite(z_turn)) or np.any(abs(z_turn) < 1e-12):
                        issues.append("turnpoint_relative_difference_denominator")
            status = ";".join(issues) if issues else "computed"
            record["status"] = status
            audits.append(record)
            for j, feature in enumerate(FEATURES):
                row = {key: record[key] for key in ("cell", "cell_id", "soc_percent", "status")}
                row.update(feature=feature, turnpoint_ohm=None, fit_ohm=None,
                           relative_difference_percent=None, abs_difference_ohm=None)
                if not issues:
                    second = fit["features_ohm"][j]
                    delta = second - z_turn[j]
                    row.update(turnpoint_ohm=float(z_turn[j]), fit_ohm=second,
                               relative_difference_percent=float(delta / z_turn[j] * 100),
                               abs_difference_ohm=float(abs(delta)))
                rows.append(row)
        print(f"{cell}: {len(specs)} SOC worksteps located; finished", flush=True)
    total = summarise(rows)
    comparison = total["median_absolute_percent"]
    label = ("insufficient_data" if comparison is None else "large_feature_difference_gt20pct"
             if comparison > 20 else "moderate_feature_difference_5to20pct"
             if comparison >= 5 else "small_feature_difference_lt5pct")
    summary = {
        "method": {"current_charge_a": CURRENT, "fit_current_a": -CURRENT,
                   "turnpoint_tau_seconds": TAU, "fit_u0": "workstep U1, fixed",
                   "starts_r0_r1_tau1_r2_tau2": STARTS,
                   "endpoint_tolerance_v": ENDPOINT_TOLERANCE_V,
                   "fit_status_note": "fit_pulse returns no solver exit status; computed means finite and physically signed, not certified convergence",
                   "threshold_note": "Screening labels for impedance features only (not an SOH-error attribution)"},
        "expected_soc": len(audits), "overall": total, "feature_screening_label": label,
        "per_cell": {c: summarise([r for r in rows if r["cell"] == c]) for c in CELLS},
        "per_feature": {f: summarise([r for r in rows if r["feature"] == f]) for f in FEATURES},
        "audits": audits,
    }
    out = ROOT / "repro" / "out"
    out.mkdir(exist_ok=True)
    with (out / "l8_path_compare.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=rows[0].keys()); writer.writeheader(); writer.writerows(rows)
    (out / "l8_summary.json").write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({"overall": total, "per_cell": summary["per_cell"], "label": label}, indent=2))


if __name__ == "__main__":
    main()
