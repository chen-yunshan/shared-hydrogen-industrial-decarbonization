from release_paths import release_root
import time
from lazy_network import LazyNetwork
from memory_catalog import MemoryCatalog
from certified_batch_engine import module
from validation_catalog_view import ValidationCatalogView

class CertifiedNetwork(LazyNetwork):

    def prepare_bound_cache(self):
        if not hasattr(self, 'i10_bound_cache'):
            started = time.monotonic()
            self.i10_bound_cache = MemoryCatalog(self.catalog, self.guard)
            self.bound_preparation_seconds = time.monotonic() - started
            self.catalog = ValidationCatalogView(self.catalog, self.i10_bound_cache)
        return self.i10_bound_cache

    def solve(self, receipt=lambda x: None):
        catalog = self.prepare_bound_cache()
        preparation = self.bound_preparation_seconds
        result, priced = module().run(self.S, self.D, self.land, catalog, self, initial={}, guard=self.guard, receipt=receipt)
        result['engineering_master_cache'] = dict(preparation_seconds=preparation, branch_bound_units=catalog.units, exact_hull_cache_hits=catalog.hits, exact_hull_cache_misses=catalog.misses, no_real_candidate_deleted=True, final_original_independent_verifier_required=True)
        return (result, priced)
