"""Unpack a firmware image and audit it with fwsift and bootlint."""

import json
import sys

from hwntools import firmware

result = firmware.analyze(sys.argv[1])
print(result.report())
with open("triage.json", "w") as fh:
    json.dump(result.to_dict(), fh, indent=2)
