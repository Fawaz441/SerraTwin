"""COAP side of the simulator"""

import asyncio
import json

import aiocoap
from aiocoap import resource

JSON = aiocoap.numbers.ContentFormat.JSON


def reply(body: dict, code=aiocoap.CONTENT) -> aiocoap.Message:
    return aiocoap.Message(
        code=code, payload=json.dumps(body).encode(), content_format=JSON
    )


class SoilProbe(resource.ObservableResource):
    """GET or Observe /<zone>/soil"""

    def __init__(self, read, interval_s: float = 5.0):
        super().__init__()
        self.read = read
        self.interval_s = interval_s
        self.battery = 100.0
        self.seq = 0
        self.dead = False

    async def run(self) -> None:
        while True:
            await asyncio.sleep(self.interval_s)
            if self.dead:
                continue
            self.seq += 1
            self.battery = max(0, self.battery - 0.002)
            self.updated_state()

    async def render_get(self, request) -> aiocoap.Message:
        if self.dead:
            raise aiocoap.error.ServiceUnavailable()
        return reply(
            {**self.read(), "battery": round(self.battery, 1), "seq": self.seq}
        )


class ProbeConfig(resource.Resource):
    """GET or PUT /<zone>/config"""

    def __init__(self, probe: SoilProbe):
        super().__init__()
        self.probe = probe

    async def render_get(self, request) -> aiocoap.Message:
        return reply({"interval_s": self.probe.interval_s})

    async def render_put(self, request) -> aiocoap.Message:
        try:
            interval = float(json.loads(request.payload)["interval_s"])

        except (ValueError, KeyError, TypeError):
            return reply(
                {"error": 'expected {"interval_s": number}'}, aiocoap.BAD_REQUEST
            )
        self.probe.interval_s = min(60, max(0.5, interval))
        return reply({"interval_s": self.probe.interval_s}, aiocoap.CHANGED)


async def serve(probes: dict[str, SoilProbe]) -> None:
    """Publish every probe on UDP port 5683 and keep them running"""

    site = resource.Site()
    site.add_resource(
        [".well-known", "core"],
        resource.WKCResource(site.get_resources_as_linkheader),
    )
    for path, probe in probes.items():
        site.add_resource([path, "soil"], probe)
        site.add_resource([path, "config"], ProbeConfig(probe))
    await aiocoap.Context.create_server_context(site, bind=("0.0.0.0", 5683))
    await asyncio.gather(*(probe.run() for probe in probes.values()))
