"""Pipeline-cost and distance perturbations for the reference-cost search."""
from copy import copy, deepcopy
from types import MethodType
import pipeline_sensitivity as parameters


class ReferencePipelineOverlay:
    def __init__(self, original, policy):
        from pipeline_chain_v6 import evaluate_pipeline
        from nh3_asu import AssemblyOverlay
        pipe_fn=parameters.clone(evaluate_pipeline,
                    evaluate_pipe_body=lambda q,distance:parameters.pipe_body(policy,q,distance))

        def pipe(**kwargs):
            result=pipe_fn(**kwargs)
            if 'context' in result:
                result['context']['pipeline_sensitivity']=parameters.dependencies(policy)
                result['input_key']=parameters.digest(result['context'])
            return result

        self.__dict__.update(original.__dict__)
        for name,sea in [('carrier',False),('sea',True)]:
            old=getattr(original,name).base
            obj=copy(old)
            obj.dependencies=dict(deepcopy(old.dependencies),pipeline_sensitivity=parameters.dependencies(policy))
            obj.evaluate=MethodType(parameters.clone(old.evaluate.__func__,evaluate_pipeline=pipe),obj)
            setattr(self,name,AssemblyOverlay(obj,sea=sea))
        self.dependencies=dict(deepcopy(original.dependencies),
                               pipeline_sensitivity=parameters.dependencies(policy),
                               carrier_road=self.carrier.dependencies,sea=self.sea.dependencies)
        self.dependency_hash=parameters.digest(self.dependencies)
        self._call_fn=parameters.clone(type(original).__call__,evaluate_pipeline=pipe)

    def __call__(self,context,candidate):
        return self._call_fn(self,context,candidate)


def apply_pipeline_case(domain,original,policy):
    from access_bound import AccessLowerBounds
    raw=ReferencePipelineOverlay(original,policy)
    for name in ['native','v1','raw']:
        if getattr(original.sea.base,name) is not getattr(raw.sea.base,name):
            raise ValueError('Marine core components changed')
    bounds=AccessLowerBounds(raw)
    fn=parameters.clone(AccessLowerBounds.annual_floor,
             evaluate_pipe_body=lambda q,distance:parameters.pipe_body(policy,q,distance))
    bounds.annual_floor=MethodType(fn,bounds)
    return parameters.adapt_domain(domain,policy),raw,bounds
