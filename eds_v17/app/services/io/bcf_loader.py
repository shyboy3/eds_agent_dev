from app.services.io.hyperspy_loader import HyperSpyLoader


class BCFLoader(HyperSpyLoader):
    def scan(self, path):
        summaries = super().scan(path)
        for item in summaries:
            item.companion_group_id = 'bcf:group0'
        return summaries
