from release_paths import release_root

class ValidationCatalogView:

    def __init__(self, parent, bounds):
        self.parent = parent
        self.bounds = bounds

    def __getitem__(self, unit):
        return self.bounds[unit]

    def __getattr__(self, name):
        return getattr(self.parent, name)
