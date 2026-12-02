def build_verified():
    from transport_model import build_transport_executor
    from components.conditioning_low_power_v1.binding import build
    return build(build_transport_executor())
