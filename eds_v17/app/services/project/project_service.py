import json
from dataclasses import asdict


class ProjectService:
    @staticmethod
    def export_manifest(summaries, out_path):
        payload = [asdict(item) for item in summaries]
        with open(out_path, 'w', encoding='utf-8') as handle:
            json.dump(payload, handle, indent=2, ensure_ascii=False)
        return out_path
