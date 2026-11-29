#!/usr/bin/env python3
"""Regenerate German search data from pinned Unicode CLDR 48 sources."""
from pathlib import Path
import hashlib
import json
import urllib.request
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
SOURCES = {'https://raw.githubusercontent.com/unicode-org/cldr/release-48/common/annotations/de.xml': '12eb92612539223d4dcfaec3c45437a31a82022b1c59160873fa4d4439dd7d07', 'https://raw.githubusercontent.com/unicode-org/cldr/release-48/common/annotationsDerived/de.xml': 'c7511229fdfa1471cecba195ff4a094d70507a320e5364e0edc8ca5c72eeae09'}

def main():
    names, keywords = {}, {}
    for url, checksum in SOURCES.items():
        with urllib.request.urlopen(url, timeout=30) as response:
            data = response.read()
        if hashlib.sha256(data).hexdigest() != checksum:
            raise ValueError('CLDR source checksum mismatch: ' + url)
        for item in ET.fromstring(data).iter('annotation'):
            key = item.attrib['cp'].replace('\ufe0f', '')
            if item.attrib.get('type') == 'tts':
                names[key] = item.text.lower()
            else:
                keywords[key] = item.text.lower().replace(' | ', ' ')
    outputs = {}
    for filename, lookup in [('emoji_voll.json', names), ('emoji_de.json', keywords)]:
        path = ROOT / 'web' / filename
        keys = json.loads(path.read_text(encoding='utf-8'))
        outputs[path] = {key: lookup.get(key.replace('\ufe0f', ''),
                        names[key.replace('\ufe0f', '')]) for key in keys}
    for path, result in outputs.items():
        path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n',
                        encoding='utf-8')
        print(path.name, len(result))

if __name__ == '__main__':
    main()
