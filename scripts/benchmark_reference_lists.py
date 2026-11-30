"""Read-only catalogue timing on this installation; never imports the AI server."""
import json
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
import reference_gallery
import spare_parts


def main():
    result = {}
    for name, function in [('tools', reference_gallery.get_tools_reference), ('spares', spare_parts.list_spares)]:
        samples = []
        for _ in range(5):
            start = time.perf_counter()
            value = function()
            samples.append(round((time.perf_counter() - start) * 1000, 2))
        result[name] = {'samples_ms': samples, 'median_ms': statistics.median(samples),
                        'json_bytes': len(json.dumps(value).encode('utf-8'))}
    print(json.dumps({'measurement': 'backend service reads; excludes HTTP, network and browser', 'results': result}, indent=2))


if __name__ == '__main__':
    main()
