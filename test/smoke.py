#!/usr/bin/env python3
"""Offline integration checks; writes temporary files and never contacts a printer."""
import importlib.machinery
import importlib.util
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'filter'))


def main():
    with tempfile.TemporaryDirectory(prefix='labeldrucker-test-') as directory:
        work = Path(directory)
        env = dict(os.environ, ETIKETTEN_AUSRICHTUNG=str(work / 'versatz.json'))
        pdf = work / 'bogen.pdf'
        subprocess.run([sys.executable, str(ROOT / 'filter/etikettensatz.py'),
                        '--aus', str(pdf), 'Werkzeug', 'Kabel'], check=True, env=env)
        result = subprocess.run([sys.executable, str(ROOT / 'filter/pdftotspl'),
                                 '1', 'test', 'synthetic', '1', 'Skalierung=seite', str(pdf)],
                                check=True, capture_output=True, env=env)
        match = re.search(rb'BITMAP 0,0,(\d+),(\d+),0,', result.stdout)
        assert match, 'PDF filter produced no bitmap'
        width_bytes, height = map(int, match.groups())
        bitmap = result.stdout[match.end():match.end() + width_bytes * height]
        image = Image.frombytes('1', (width_bytes * 8, height), bitmap)
        assert 790 <= image.width <= 810 and 1190 <= image.height <= 1210, image.size
        dark = sum(value == 0 for value in image.getdata())
        assert 0 < dark < image.width * image.height // 2, 'Expected readable text on white'
        assert result.stdout.endswith(b'\r\nPRINT 1,1\r\n')
        tspl = work / 'bogen.tspl'
        tspl.write_bytes(result.stdout)
        png = work / 'bogen.png'
        subprocess.run([sys.executable, str(ROOT / 'test/tspl_vorschau.py'), str(tspl), str(png)],
                       check=True, env=env)
        assert Image.open(png).tobytes() == image.tobytes(), 'Preview differs from TSPL bitmap'
        print('PASS: generated labels -> PDF -> TSPL -> exact PNG preview')

        # A blank PDF must not consume an empty label.
        blank = work / 'blank.pdf'
        Image.new('L', (800, 1200), 255).save(blank, 'PDF', resolution=203)
        result = subprocess.run([sys.executable, str(ROOT / 'filter/pdftotspl'),
                                 '2', 'test', 'blank', '1', '', str(blank)],
                                check=True, capture_output=True, env=env)
        assert b'PRINT ' not in result.stdout, 'Blank page would consume a label'
        print('PASS: blank PDF emits no print command')

        # The persisted correction is shared by web labels and the PDF filter.
        os.environ['ETIKETTEN_AUSRICHTUNG'] = str(work / 'versatz.json')
        import ausrichtung
        ausrichtung.speichern(100, 3, 1.02)
        assert ausrichtung.lesen(100) == 3
        assert abs(ausrichtung.faktor(100) - 1.02) < 1e-9
        print('PASS: calibration persists without using production state')
    print('3 offline integration checks passed; no printer contacted.')


if __name__ == '__main__':
    main()
