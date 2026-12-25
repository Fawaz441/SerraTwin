"""A small CoAP client that observes a probe"""

"""python -m simulator.watch zone1"""

import asyncio
import sys

import aiocoap


async def main(zone: str):
    client = await aiocoap.Context.create_client_context()
    question = aiocoap.Message(
        code=aiocoap.GET, uri=f"coap://simulator/{zone}/soil", observe=0
    )
    request = client.request(question)
    print("Answer : ", (await request.response).payload.decode(), flush=True)
    async for notification in request.observation:
        print("notification:", notification.payload.decode(), flush=True)


if __name__ == "__main__":
    try:
        asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else "zone1"))
    except KeyboardInterrupt:
        pass
