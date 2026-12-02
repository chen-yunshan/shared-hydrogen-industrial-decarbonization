from release_paths import release_root
from contextlib import contextmanager
from reference_run_store_v6 import ReferenceStore, StoreError
from reference_scale_search_v6 import Context, fingerprint

class BufferedReferenceStore(ReferenceStore):

    @contextmanager
    def primitive_transaction(self):
        if self.db.in_transaction:
            raise StoreError('NESTED_CACHE_TRANSACTION_FORBIDDEN')
        self.db.execute('BEGIN IMMEDIATE')
        try:
            yield self
            self.db.execute('COMMIT')
        except BaseException:
            if self.db.in_transaction:
                self.db.execute('ROLLBACK')
            raise

    def commit_batch(self, key, input_hash, ordered_records):
        if self.db.in_transaction:
            raise StoreError('CACHE_MUST_COMMIT_BEFORE_SCIENTIFIC_PUBLICATION')
        return super().commit_batch(key, input_hash, ordered_records)

def stage1_context(*, scenario, boundary, demand_id, q_ref_net_kg_y, raw_dependency_hash, production_catalog, distance_identity, c0_policy_hash):
    options = {'S1-ALK-imputation': 'ALK', 'S1-PEM-imputation': 'PEM'}
    if scenario not in options:
        raise ValueError('UNREGISTERED_STAGE1_IMPUTATION_SCENARIO')
    records = [r for (s, sc), r in sorted(production_catalog.records.items()) if sc == scenario]
    if len(records) != 143 or len({r['source_id'] for r in records}) != len(records):
        raise ValueError('SCENARIO_COMPLETE_PRODUCTION_DOMAIN_REQUIRED')
    power_hash = fingerprint([{'supply_id': r['source_id'], 'power': r['power']} for r in records])
    return Context(1, scenario, options[scenario], boundary, demand_id, q_ref_net_kg_y, raw_dependency_hash, production_catalog.catalog_hash, power_hash, fingerprint(distance_identity), c0_policy_hash)
