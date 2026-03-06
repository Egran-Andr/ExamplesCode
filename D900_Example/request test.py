#Пример

import asyncio
from asyncua import Client

async def run_client():
    url = 'opc.tcp://192.168.100.15:4840/Server/VisionSystem/Spreadsheet'

    # Используем context manager, он сам подключится и отключится
    async with Client(url=url) as client:
        # Получаем узел
        node = client.get_node('ns=2;s=Tasks.InspectionTask.Spreadsheet.Output')

        # Читаем значение один раз
        value = await node.read_value()
        print(value)
        return value

if __name__ == "__main__":
    asyncio.run(run_client())
