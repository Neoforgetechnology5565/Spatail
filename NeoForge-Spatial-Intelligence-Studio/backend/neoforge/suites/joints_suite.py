from . import vision_suite as _v

KIND = _v.KIND
SCENARIOS = _v.JOINT_SCENARIOS


def run_all(ids=None):
    return _v.run_all("joints", ids)
