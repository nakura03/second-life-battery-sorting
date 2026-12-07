"""Sensitivity of 10 Ah turning-point predictions to externally derived RC priors.

Run from the project root: python -X utf8 repro/exp_l9_tau_sensitivity.py
"""
import csv
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from repro.src import idwridge, pulse, pulsebat


def main():
    out = ROOT / 'repro' / 'out'
    diagnostics = json.loads((out / 'l8_summary.json').read_text(encoding='utf-8'))
    pilot = [row for row in diagnostics['audits']
             if row['soc_percent'] <= 50 and row['status'] == 'computed']
    parameters = np.array([row['selected_fit']['parameters_r0_r1_tau1_r2_tau2']
                           for row in pilot])
    times = np.sort(parameters[:, [2, 4]], axis=1)
    quartiles = np.percentile(times, [25, 50, 75], axis=0)
    fast, slow = quartiles[1].tolist()
    configurations = {
        'existing_20ms_150s': (0.02, 150.0),
        'replace_fast_tau_only': (fast, 150.0),
        'replace_both_taus': (fast, slow),
    }

    data = pulsebat.load_system('LMO10')
    cell, capacity, soc, truth = (data[k] for k in ('cell', 'cn', 'soc', 'soh'))
    voltages = data['df'][[f'U{i}' for i in range(1, 6)]].to_numpy()
    rows, results = [], []
    for name, (tau1, tau2) in configurations.items():
        theta = np.array([pulse.invert_turnpoints(*points, 0.5 * cn, tau1=tau1, tau2=tau2)
                          for points, cn in zip(voltages, capacity)])
        features = np.array([pulse.four_features(row) for row in theta])
        result = idwridge.lobo_cv(cell, features, capacity, soc, truth, use_soc=False,
                                  return_pred=True)
        results.append(dict(configuration=name, tau_seconds=[tau1, tau2],
                            rmse_pp=result['rmse'] * 100, mae_pp=result['mae'] * 100,
                            r1_at_floor_count=int(np.sum(theta[:, 1] <= 1.00001e-6)),
                            r2_at_floor_count=int(np.sum(theta[:, 3] <= 1.00001e-6))))
        for cid, level, soh, estimate in zip(cell, soc, truth, result['pred']):
            rows.append(dict(configuration=name, cell_id=str(cid), soc_percent=int(level),
                             true_soh=float(soh), pred_soh=float(estimate)))
        print(results[-1], flush=True)

    with (out / 'l9_tau_sensitivity_oof.csv').open('w', newline='', encoding='utf-8') as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    summary = {'scope': '10 Ah turning points only; illustrative priors from separate 25 Ah '
                        'pilot, not a raw-waveform evaluation.',
               'n_cells': len(np.unique(cell)), 'n_samples': len(truth),
               '25ah_n_fits_soc_5_to_50': len(pilot),
               '25ah_tau_quartiles_seconds': quartiles.tolist(), 'results': results}
    manifest = out / 'l9_download_manifest.json'
    if manifest.is_file():
        records = json.loads(manifest.read_text(encoding='utf-8'))['records']
        selected = np.isin(cell, [record['cell_id'] for record in records])
        if selected.sum():
            pilot_baseline = idwridge.lobo_cv(cell[selected], data['z'][selected], capacity[selected],
                                              soc[selected], truth[selected], use_soc=False)
            summary['selected_nine_baseline'] = {
                'n_cells': pilot_baseline['n_cells'], 'n_rows': pilot_baseline['n_samples'],
                'rmse_pp': pilot_baseline['rmse'] * 100, 'mae_pp': pilot_baseline['mae'] * 100,
            }
    (out / 'l9_tau_sensitivity.json').write_text(json.dumps(summary, indent=2) + '\n',
                                                 encoding='utf-8')


if __name__ == '__main__':
    main()
