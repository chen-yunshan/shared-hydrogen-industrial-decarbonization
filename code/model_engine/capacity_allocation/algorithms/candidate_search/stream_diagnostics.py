from release_paths import release_root
from stream_master import run, groups
from i10_diagnostics import gross, DECISION

class InterventionCatalog:

    def __init__(self, parent, source, factor):
        self.parent = parent
        self.source = source
        self.factor = factor

    def change(self, u, c):
        return dict(c, **{'production_floor' if self.factor == 'production' else 'transport_floor': 0.0}) if u[0] == self.source else c

    def __getitem__(self, u):
        return self.change(u, self.parent[u])

    def iter_groups(self):
        for pair, items in groups(self.parent):
            yield (pair, [(u, self.change(u, c)) for u, c in items])

def diagnose_one(source, factor, S, D, land, certificates, original_oracle, components, *, initial=None, guard=lambda: None):
    if factor not in ('production', 'transport'):
        raise ValueError('UNREGISTERED_I10_FACTOR')

    def change(c):
        if c['supply_id'] != source:
            return c
        value = components(c['key'])['transport' if factor == 'production' else 'production']
        if value < 0:
            raise ValueError('NEGATIVE_I10_COMPONENT')
        return dict(c, cost=value)

    class Oracle:

        def prefetch(self, units):
            if hasattr(original_oracle, 'prefetch'):
                original_oracle.prefetch(units)

        def __call__(self, u):
            return [change(c) for c in original_oracle(u)]
    result, priced = run(S, D, [change(c) for c in land], InterventionCatalog(certificates, source, factor), Oracle(), initial={u: [change(c) for c in cc] for u, cc in (initial or {}).items()}, guard=guard)
    result.update(intervention=dict(supply_id=source, factor=factor, ports_selected_with_original_costs=True, new_full_domain_certificate=True), formal_global_result=False)
    return (result, priced)

def diagnose(source, network, baseline, guard=lambda: None):
    base = baseline['gross_by_supply_kg_y'].get(source, 0.0)
    experiments = []
    for factor in ('production', 'transport'):
        result, _ = diagnose_one(source, factor, network.S, network.D, network.land, network.catalog, network, network.components, initial=network.real, guard=guard)
        p = result['proxy']
        if p['branch'] != baseline['branch']:
            raise ValueError('I10_DIAGNOSTIC_CHANGED_SHORT_SIDE')
        used = gross(result['proof_columns'], p['flows']).get(source, 0.0)
        experiments.append(dict(factor=factor, utilized_kg_y=used, change_kg_y=used - base, positive_response=used > base + 1.0, proxy=p, complete_lazy_certificate=result, losses_capacities_candidates_ports_unchanged=True))
    changed = any((r['positive_response'] for r in experiments))
    return dict(status='PASS_CERTIFIED_SINGLE_FACTOR_DIAGNOSTIC', supply_id=source, user_decision=DECISION, baseline_gross_kg_y=base, experiments=experiments, classification_changed=changed, reviewed_classification='cost_priority_substitution_or_capacity_competition' if changed else 'mixed_or_unresolved', interpretation='Fixed alpha1 priced ports, independently bounded whole candidate domain; not causal or unrestricted RAW', formal_result=False)
