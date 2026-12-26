"""Many requests at the same moment must wait in line, not block each other."""

import asyncio

import httpx2


def test_a_crowd_does_not_freeze_the_server(live_url, new_client):
    headers = {"Authorization": new_client().headers["Authorization"]}

    async def crowd() -> list[int]:
        limits = httpx2.Limits(max_connections=100)
        async with httpx2.AsyncClient(headers=headers, timeout=20, limits=limits) as client:

            async def ask_three_times() -> list[int]:
                return [(await client.get(f"{live_url}/api/orders")).status_code for _ in range(3)]

            answers = await asyncio.gather(*(ask_three_times() for _ in range(100)))
        return [status for three in answers for status in three]

    assert set(asyncio.run(crowd())) == {200}
