"""Extract Tang's PDF images and audit separable marks in Fig. 5.1(a)."""

import csv
import hashlib
import json
import re
from io import BytesIO
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from tools.pdftext import (decompress_stream, expand_object_streams, find_objects,
                           order_pages, page_content, page_resources_src)

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'repro/out'
RAW = OUT / 'fig5_raw'
PDF = ROOT / 'paper.pdf'
AXES = {'x': [(116, .4), (230, .6), (345, .8), (460, 1.)],
        'y': [(360, .4), (279, .6), (198, .8), (117, 1.)]}


def save_json(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')


def export_images():
    pdf_bytes = PDF.read_bytes()
    objects = find_objects(pdf_bytes)
    expand_object_streams(objects)
    pages = order_pages(objects, [obj for obj in objects.values()
                                  if re.search(rb'/Type\s*/Page\b', obj.dict_src)])
    owners = {}
    for page_no, page in enumerate(pages, 1):
        resources = page_resources_src(objects, page) or b''
        content = page_content(objects, page) or b''
        for name, number in re.findall(rb'/(\w+)\s+(\d+)\s+\d+\s+R', resources):
            if re.search(rb'/' + name + rb'\s+Do\b', content):
                owners.setdefault(int(number), []).append(page_no)
    metadata, masks = [], {}
    for number, obj in objects.items():
        info = obj.dict_src
        if not re.search(rb'/Subtype\s*/Image\b', info):
            continue
        if match := re.search(rb'/SMask\s+(\d+)\s+0\s+R', info):
            masks[int(match[1])] = number
        w, h = (int(re.search(rb'/' + field + rb'\s+(\d+)', info)[1])
                for field in (b'Width', b'Height'))
        predictor = re.search(rb'/Predictor\s+(\d+)', info)
        if b'/DCTDecode' in info:
            suffix, encoding = 'jpg', 'DCTDecode'
            with Image.open(BytesIO(obj.stream)) as image:
                assert image.size == (w, h)
                image.verify()
            (RAW / f'obj{number}.{suffix}').write_bytes(obj.stream)
        elif b'/FlateDecode' in info:
            suffix, encoding = 'png', 'FlateDecode'
            mode = 'RGB' if b'DeviceRGB' in info else 'L'
            # All Flate streams in this particular PDF have no predictor.
            if predictor and int(predictor[1]) != 1:
                raise ValueError(f'Unexpected predictor in object {number}')
            data = decompress_stream(obj, objects)
            assert len(data) == w * h * len(mode), number
            Image.frombytes(mode, (w, h), data).save(RAW / f'obj{number}.{suffix}')
        else:
            raise ValueError(f'Unsupported image filter in object {number}')
        metadata.append(dict(object=number, width=w, height=h, filter=encoding,
                             stream_bytes=len(obj.stream), file=f'obj{number}.{suffix}',
                             pages=owners.get(number, [])))
    for entry in metadata:
        if entry['object'] in masks:
            parent = masks[entry['object']]
            entry.update(soft_mask_for=parent, pages=owners.get(parent, []))
    save_json(OUT / 'l7_fig51_images.json', dict(pdf_sha256=hashlib.sha256(pdf_bytes).hexdigest(),
                                                images=metadata,
                                                figure_panels={'a': 274, 'b': 275, 'c': 277}))


def calibration(ticks):
    pixels, values = np.array(ticks).T
    slope, offset = np.polyfit(pixels, values, 1)
    residuals = (slope * pixels + offset - values) / abs(slope)
    return dict(slope=float(slope), intercept=float(offset), ticks=ticks,
                residual_px=residuals.tolist(), rms_px=float(np.sqrt(np.mean(residuals**2))),
                max_abs_px=float(np.max(abs(residuals))))


def components(image, threshold):
    red, green, blue = np.asarray(image, dtype=np.int16).transpose(2, 0, 1)
    mask = ((blue - green) > threshold) & ((blue - red) > threshold / 2)
    # Plot data area with legend excluded. Purple legend swatch is above row 87.
    mask[:87] = mask[406:] = False
    mask[:, :47] = mask[:, 560:] = False
    pending = set(map(tuple, np.argwhere(mask)))
    neighbors = [(dy, dx) for dy in (-1, 0, 1) for dx in (-1, 0, 1) if dy or dx]
    groups = []
    while pending:
        group = [pending.pop()]
        for y, x in group:
            for dy, dx in neighbors:
                key = y + dy, x + dx
                if key in pending:
                    pending.remove(key)
                    group.append(key)
        if len(group) > 10:
            groups.append(np.array(group))
    return sorted(groups, key=lambda g: tuple(g.mean(axis=0)[::-1]))


def measure(groups, axes):
    points, clusters = [], []
    for group in groups:
        low, high = group.min(axis=0), group.max(axis=0)
        width_y, width_x = high - low + 1
        area = len(group)
        if not (35 <= area <= 85 and max(width_x, width_y) <= 12):
            clusters.append((area, [int(low[1]), int(low[0]), int(high[1]), int(high[0])]))
            continue
        y, x = group.mean(axis=0)
        observed = axes['x']['slope'] * x + axes['x']['intercept']
        estimate = axes['y']['slope'] * y + axes['y']['intercept']
        points.append(dict(pixel_x=float(x), pixel_y=float(y), true_soh=float(observed),
                           predicted_soh=float(estimate), error_soh=float(estimate-observed),
                           component_area_px=area))
    errors = np.array([p['error_soh'] * 100 for p in points])
    metrics = dict(n_points=len(points), rmse_pp=float(np.sqrt(np.mean(errors**2))),
                   mae_pp=float(np.mean(abs(errors))), median_signed_error_pp=float(np.median(errors)),
                   p95_abs_error_pp=float(np.percentile(abs(errors), 95)),
                   median_abs_error_pp=float(np.median(abs(errors))))
    return points, clusters, metrics


def annotate(image, points, clusters, axes):
    scale = 3
    im = image.resize((image.width * scale, image.height * scale), Image.Resampling.NEAREST)
    draw = ImageDraw.Draw(im)
    for axis, entry in axes.items():
        for px, _ in entry['ticks']:
            x, y = (px, 410) if axis == 'x' else (45, px)
            draw.rectangle((3*x-4, 3*y-4, 3*x+4, 3*y+4), outline='#14726e', width=2)
    for _, (l, t, r, b) in clusters:
        draw.rectangle((scale*(l-1), scale*(t-1), scale*(r+1), scale*(b+1)),
                       outline='#c77a00', width=2)
    for point in points:
        x, y = scale*point['pixel_x'], scale*point['pixel_y']
        draw.line((x-8, y, x+8, y), fill='#ed233d', width=2)
        draw.line((x, y-8, x, y+8), fill='#ed233d', width=2)
    im.save(RAW / 'fig51a_marked.png')


def peak_count(image, groups):
    """Count separated chroma maxima as a diagnostic, never as prediction rows."""
    _, green, blue = np.asarray(image, dtype=np.int16).transpose(2, 0, 1)
    score = (blue - green).astype(float)
    smooth = sum(np.roll(np.roll(score, dy, axis=0), dx, axis=1)
                 for dy in (-1, 0, 1) for dx in (-1, 0, 1)) / 9
    counts = {}
    for radius in (3, 4, 5):
        count = 0
        for group in groups:
            y, x = group.T
            peaks = np.ones(len(group), dtype=bool)
            for dy in range(-radius, radius + 1):
                for dx in range(-radius, radius + 1):
                    if 0 < dx*dx + dy*dy <= radius*radius:
                        peaks &= smooth[y, x] > smooth[y+dy, x+dx]
            count += int(peaks.sum())
        counts[str(radius)] = count
    return counts


def main():
    RAW.mkdir(parents=True, exist_ok=True)
    export_images()
    with Image.open(RAW / 'obj274.jpg') as source:
        image = source.convert('RGB')
    axes = {name: calibration(ticks) for name, ticks in AXES.items()}
    assert all(axis['max_abs_px'] < 1 for axis in axes.values())
    groups = components(image, 35)
    points, clusters, metrics = measure(groups, axes)
    with (OUT / 'l7_fig51_points.csv').open('w', encoding='utf-8', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=list(points[0]))
        writer.writeheader()
        writer.writerows(points)
    annotate(image, points, clusters, axes)
    areas = [a for a, _ in clusters]
    n = metrics['n_points']
    k = 95 - n
    scenario = dict(assumed_n_rows=95, assumed_one_row_per_resolved_marker=True,
                    remaining_rows=k,
                    remaining_rmse_pp_needed=float(np.sqrt((95*3.24**2-n*metrics['rmse_pp']**2)/k)),
                    remaining_mae_pp_needed=float((95*2.37-n*metrics['mae_pp'])/k))
    summary = dict(conclusion='无法判定', source_pdf_page=51, source_object=274,
                   chart_printed={'rmse_pp': 3.24, 'mae_pp': 2.37},
                   table_5_1={'rmse_pp': 3.24, 'mae_pp': 2.37},
                   calibration=axes, resolved_subset=metrics, n_color_components=len(groups),
                   unresolved_components=[dict(area_px=a,bbox=l) for a,l in clusters],
                   subset_sensitivity={str(t): measure(components(image,t),axes)[2]
                                       for t in (22,30,35,40,45,50)},
                   chroma_peaks_by_radius_px=peak_count(image, groups),
                   unresolved_area_fraction=sum(areas) / sum(map(len, groups)),
                   hypothetical_95_row_check=scenario,
                   review='Reviewed original tick glyphs and the annotation overlay as pixel grids. A rendered-image review was unavailable.',
                   scope='One row per separable visible marker. Overplot multiplicities and original predictions are unknown.')
    save_json(OUT / 'l7_fig51_summary.json', summary)
    print(json.dumps(metrics))


if __name__ == '__main__':
    main()
