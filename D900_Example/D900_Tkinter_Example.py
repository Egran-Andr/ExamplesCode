# Простой пример вывода полученной переменной с камеры d900 на графический интерфейс
# Чтение данных ВСЕГДА должно быть в ассинхронном режиме

import tkinter as tk                 # библиотека для создания GUI
from tkinter import messagebox       # всплывающие сообщения
import asyncio                       # асинхронная работа с сетью
import threading                     # запуск отдельного потока
from asyncua import Client, ua      # OPC UA клиент


# ==========================================================
# ОБРАБОТЧИК СОБЫТИЙ OPC UA
# ==========================================================

class SubHandler:
    """
    Subscription Handler.

    Класс принимает данные от OPC UA сервера.
    Когда значение переменной меняется, OPC UA вызывает
    метод datachange_notification().
    """

    def __init__(self, update_callback):
        # callback функция для обновления GUI
        self.update_callback = update_callback

    def datachange_notification(self, node, val, data):
        """
        Автоматически вызывается библиотекой asyncua
        при изменении значения переменной на сервере.
        """

        # передаём значение в GUI
        self.update_callback(val)


# ==========================================================
# GUI ПРИЛОЖЕНИЕ
# ==========================================================

class CognexOPCViewer:

    def __init__(self, root):

        # основное окно Tkinter
        self.root = root
        self.root.title("Cognex In-Sight OPC Monitor")
        self.root.geometry("600x400")

        # --------------------------------------------------
        # Состояние приложения
        # --------------------------------------------------

        self.is_connected = False    # флаг соединения
        self.loop = None             # asyncio event loop
        self.client = None           # OPC UA client
        self.thread = None           # поток для asyncio

        # ==================================================
        # UI ЭЛЕМЕНТЫ
        # ==================================================

        # --------------------------------------------------
        # Поле ввода IP камеры
        # --------------------------------------------------

        tk.Label(root, text="Camera IP Address:").pack(pady=(10, 0))

        self.ip_entry = tk.Entry(root, width=30)
        self.ip_entry.insert(0, "192.168.100.15")  # адрес камеры по умолчанию
        self.ip_entry.pack(pady=5)

        # --------------------------------------------------
        # Поле ввода Node ID
        # --------------------------------------------------

        tk.Label(root, text="Node ID (Tag or Cell):").pack(pady=(10, 0))

        self.node_entry = tk.Entry(root, width=50)
        self.node_entry.insert(0, "ns=2;s=Tasks.InspectionTask.Spreadsheet.Output") # для собственной переменной поменять Output на название своей опубликованной("Publish") переменной, остальное остается без изменений
        self.node_entry.pack(pady=5)

        # --------------------------------------------------
        # Кнопка подключения
        # --------------------------------------------------

        self.btn_connect = tk.Button(
            root,
            text="Connect",
            command=self.toggle_connection,
            bg="#dddddd"
        )

        self.btn_connect.pack(pady=15)

        # --------------------------------------------------
        # Статус соединения
        # --------------------------------------------------

        self.lbl_status = tk.Label(root, text="Status: Disconnected", fg="red")
        self.lbl_status.pack(pady=5)

        # --------------------------------------------------
        # Отображение значения OPC
        # --------------------------------------------------

        tk.Label(root, text="Current Value:", font=("Arial", 12)).pack(pady=(20, 5))

        self.lbl_value = tk.Label(
            root,
            text="---",
            font=("Arial", 24, "bold"),
            fg="blue"
        )

        self.lbl_value.pack(pady=10)


    # ======================================================
    # ПЕРЕКЛЮЧЕНИЕ CONNECT / DISCONNECT
    # ======================================================

    def toggle_connection(self):

        if not self.is_connected:
            self.start_connection()
        else:
            self.stop_connection()


    # ======================================================
    # НАЧАЛО ПОДКЛЮЧЕНИЯ
    # ======================================================

    def start_connection(self):

        # получение IP и NodeID из GUI
        ip = self.ip_entry.get().strip()
        node_id = self.node_entry.get().strip()

        # формирование OPC UA URL
        url = f'opc.tcp://{ip}:4840/Server/VisionSystem/Spreadsheet'

        # обновление UI
        self.btn_connect.config(state="disabled", text="Connecting...")
        self.update_status("Connecting...", "orange")

        # запуск asyncio в отдельном потоке
        self.thread = threading.Thread(
            target=self.run_async_loop,
            args=(url, node_id),
            daemon=True
        )

        self.thread.start()


    # ======================================================
    # ОТКЛЮЧЕНИЕ
    # ======================================================

    def stop_connection(self):

        # если asyncio loop работает
        if self.loop and self.loop.is_running():

            asyncio.run_coroutine_threadsafe(
                self.close_client(),
                self.loop
            )


    # ======================================================
    # ЗАПУСК ASYNCIO LOOP
    # ======================================================

    def run_async_loop(self, url, node_id):

        # создаём отдельный event loop
        self.loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self.loop)

        try:
            self.loop.run_until_complete(
                self.async_main(url, node_id)
            )

        except Exception as e:

            self.update_status(f"Loop Error: {e}", "red")
            self.reset_ui()

        finally:

            self.loop.close()


    # ======================================================
    # ОСНОВНАЯ ASYNC ФУНКЦИЯ
    # ======================================================

    async def async_main(self, url, node_id):

        # создание OPC UA клиента
        self.client = Client(url=url)

        try:

            # подключение к серверу
            await self.client.connect()

            self.is_connected = True

            # обновление GUI
            self.update_status("Connected", "green")

            self.root.after(
                0,
                lambda: self.btn_connect.config(
                    text="Disconnect",
                    state="normal",
                    bg="#ffcccc"
                )
            )

            # получение OPC node
            node = self.client.get_node(node_id)

            # --------------------------------------------------
            # создание подписки
            # --------------------------------------------------

            handler = SubHandler(self.update_gui_value)

            sub = await self.client.create_subscription(
                100,      # период опроса (ms)
                handler
            )

            handle = await sub.subscribe_data_change(node)

            # --------------------------------------------------
            # поддержание соединения
            # --------------------------------------------------

            while self.is_connected:
                await asyncio.sleep(1)

        except Exception as e:

            self.update_status(f"Connection Failed: {e}", "red")
            self.reset_ui()

        finally:

            # отключение клиента
            if self.is_connected:
                try:
                    await self.client.disconnect()
                except:
                    pass


    # ======================================================
    # ЗАКРЫТИЕ КЛИЕНТА
    # ======================================================

    async def close_client(self):

        self.is_connected = False


    # ======================================================
    # ОБНОВЛЕНИЕ ЗНАЧЕНИЯ В GUI
    # ======================================================

    def update_gui_value(self, value):

        # Tkinter можно обновлять только из главного потока
        self.root.after(
            0,
            lambda: self.lbl_value.config(text=str(value))
        )


    # ======================================================
    # ОБНОВЛЕНИЕ СТАТУСА
    # ======================================================

    def update_status(self, text, color):

        self.root.after(
            0,
            lambda: self.lbl_status.config(
                text=f"Status: {text}",
                fg=color
            )
        )


    # ======================================================
    # СБРОС UI
    # ======================================================

    def reset_ui(self):

        self.is_connected = False

        self.root.after(
            0,
            lambda: self.btn_connect.config(
                text="Connect",
                state="normal",
                bg="#dddddd"
            )
        )


# ==========================================================
# ТОЧКА ВХОДА В ПРОГРАММУ
# ==========================================================

if __name__ == "__main__":

    # создание окна
    root = tk.Tk()

    # запуск приложения
    app = CognexOPCViewer(root)

    # ------------------------------------------------------
    # обработчик закрытия окна
    # ------------------------------------------------------

    def on_closing():

        app.stop_connection()
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", on_closing)

    # запуск GUI цикла
    root.mainloop()