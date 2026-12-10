import sys

sys.path.insert(0, r"G:\Games-dev\_parallel_research\vendor\pyblish-base")
from pyblish import api, util


class Gather(api.Collector):
    order = 0

    def process(self, context):
        context.create_instance(
            "test_model",
            family="model",
            validated=False,
            extracted=False,
            integrated=False,
        )


class Check(api.Validator):
    order = 1
    families = ["model"]

    def process(self, instance):
        instance.data["validated"] = True


class Export(api.Extractor):
    order = 2
    families = ["model"]

    def process(self, instance):
        assert instance.data["validated"]
        instance.data["extracted"] = True


class Register(api.Integrator):
    order = 3
    families = ["model"]

    def process(self, instance):
        assert instance.data["extracted"]
        instance.data["integrated"] = True


ctx = api.Context()
util.publish(ctx, plugins=[Gather, Check, Export, Register])
inst = ctx[0]
assert inst.data["validated"] and inst.data["extracted"] and inst.data["integrated"]
print("Pyblish smoke: passed; phases=collect/validate/extract/integrate")
print("Plugin results:", len(ctx.data.get("results", [])))
