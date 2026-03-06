#Программа работы камеры Cognex D200(маленькая, использует другой софт без таблиц) и робота RC5
#Т.к на камере отсутствует программная передача переменных , их чтение было реализованно в потоковую запись в csv файл и отслеживание его изменения через библиотеку OBSERVER
# ВАЖНО: для камеры d900 подобный метод отслеживания не нужен, он поддерживает передачу переменных через OPC
# Пример показывает отрисовку зафиксированного обьекта и его радиуса, полученного с камеры

import csv
import time
from dataclasses import dataclass
from pathlib import Path
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler
import math
from typing import List, Tuple

# API управления роботом
from API.rc_api import RobotApi


# ==========================================================
# Структура TCP-позы
# ==========================================================
@dataclass(frozen=True)
class TcpPose:
    """
    Класс описывает позицию TCP (Tool Center Point) робота.

    x,y,z — координаты инструмента в пространстве (метры)
    rx,ry,rz — ориентация инструмента (градусы)
    """

    x:float
    y:float
    z:float
    rx:float
    ry:float
    rz:float

    def as_tuple(self):
        """
        Преобразование объекта в tuple,
        формат который ожидает API робота
        """
        return (self.x,self.y,self.z,self.rx,self.ry,self.rz)


# ==========================================================
# НАСТРОЙКИ СИСТЕМЫ
# ==========================================================

# Домашняя позиция TCP (куда робот возвращается после выполнения)
TCP_HOME_POSE = (0.310, 0.315, 0.29, -180, 0, 0)

# Путь к CSV файлу, который генерирует система компьютерного зрения
CSV_PATH = Path(r"D:\cameraImages\Coords-info.csv")

# IP робота
ROBOT_IP = "192.168.0.14"


# ----------------------------------------------------------
# Калибровка камеры относительно базы робота
# ----------------------------------------------------------
# Эти параметры задают фиксированне смещение системы координат камеры
# относительно координатной системы робота

BASE_TCP_X = 0.310     # смещение по X (м)
BASE_TCP_Y = 0.315     # смещение по Y (м)

CONST_Z    = 0.29      # фиксированная высота движения робота


# ----------------------------------------------------------
# Ориентация инструмента
# ----------------------------------------------------------

TCP_RX, TCP_RY, TCP_RZ = -180, 0, 0


# ----------------------------------------------------------
# Параметры движения
# ----------------------------------------------------------

LINEAR_SPEED = 0.25
LINEAR_ACCEL = 0.05


# ----------------------------------------------------------
# Конвертация сантиметров в метры
# ----------------------------------------------------------

CM_TO_M = 0.01


# ==========================================================
# ЧТЕНИЕ CSV
# ==========================================================

def read_last_csv_row():
    """
    Читает последнюю строку CSV файла.

    CSV файл содержит:
        x центра
        y центра
        радиус окружности

    значения записаны в сантиметрах.
    """

    if not CSV_PATH.exists():
        return None

    with CSV_PATH.open(newline="", encoding="utf-8") as f:
        reader =csv.reader(f,delimiter=';')
        rows = list(reader)

        # возвращается последняя строка файла
        return rows[-1] if rows else None


# ==========================================================
# ГЕНЕРАЦИЯ ТОЧЕК ОКРУЖНОСТИ (ОТ КАМЕРЫ)
# ==========================================================

def generate_circle_points(
    x_center_cm: float,
    y_center_cm: float,
    radius_cm: float,
    num_points: int = 100
) -> list[TcpPose]:

    """
    Генерирует точки окружности.

    Вход:
        центр окружности (см)
        радиус (см)

    Координаты камеры переводятся
    в систему координат робота.
    """

    points: list[TcpPose] = []

    for i in range(num_points):

        # угол текущей точки
        angle = 2 * math.pi * i / num_points

        # координаты окружности в системе камеры
        x_cm = x_center_cm + radius_cm * math.cos(angle)
        y_cm = y_center_cm + radius_cm * math.sin(angle)

        # перевод в координаты робота
        pose = TcpPose(
            x=BASE_TCP_X + x_cm * CM_TO_M,
            y=BASE_TCP_Y - y_cm* CM_TO_M,
            z=CONST_Z,
            rx=TCP_RX,
            ry=TCP_RY,
            rz=TCP_RZ
        )

        points.append(pose)

    return points


# ==========================================================
# ГЕНЕРАЦИЯ ОКРУЖНОСТИ ОТНОСИТЕЛЬНО TCP ПОЗЫ
# ==========================================================

def generate_circle_points_from_pose(
    center_pose: tuple[float, float, float, float, float, float],
    radius_m: float,
    num_points: int = 36
) -> list[TcpPose]:

    """
    Генерирует точки окружности
    вокруг заданной TCP позиции.

    Используется если центр окружности
    уже известен в координатах робота.
    """

    cx, cy, cz, rx, ry, rz = center_pose

    points: list[TcpPose] = []

    for i in range(num_points):

        angle = 2 * math.pi * i / num_points

        x = cx + radius_m*CM_TO_M * math.cos(angle)
        y = cy + radius_m *CM_TO_M* math.sin(angle)

        pose = TcpPose(
            x=x,
            y=y,
            z=CONST_Z,
            rx=TCP_RX,
            ry=TCP_RY,
            rz=TCP_RZ
        )

        points.append(pose)

    return points


# ==========================================================
# ВЫПОЛНЕНИЕ ДВИЖЕНИЯ ПО КРУГУ
# ==========================================================

def execute_full_circle(robot: RobotApi, cx_cm: float, cy_cm: float, r_cm: float):

    """
    Основная функция движения.

    Робот:
        1. очищает предыдущую траекторию
        2. перемещается к стартовой точке
        3. проходит окружность
        4. возвращается домой
    """

    print(f"Старт круга: центр=({cx_cm},{cy_cm}) см, R={r_cm} см")

    # очистка предыдущего пути
    robot.motion.mode.set("hold")

    # первая точка движения
    robot.motion.linear.add_new_waypoint(
            tcp_pose=(0.324,0.144,0.289,-180,0,0),
            speed=LINEAR_SPEED,
            accel=LINEAR_ACCEL,
            orientation_units="deg"
        )

    # генерация окружности вокруг заданной точки
    circle_path = generate_circle_points_from_pose(
        (0.324,0.144,0.289,-180,0,0),
        r_cm
    )

    # добавление всех точек окружности
    for pose in circle_path:

        robot.motion.linear.add_new_waypoint(
            tcp_pose=pose.as_tuple(),
            speed=LINEAR_SPEED,
            accel=LINEAR_ACCEL,
            orientation_units="deg",

            # сглаживание перехода между точками
            blend=0.1
        )

    # возврат в домашнюю позицию
    robot.motion.linear.add_new_waypoint(
        tcp_pose=TCP_HOME_POSE,
        speed=LINEAR_SPEED,
        accel=LINEAR_ACCEL,
        orientation_units="deg"
    )

    # запуск движения
    robot.motion.mode.set("move")

    # ожидание завершения
    robot.motion.wait_waypoint_completion()

    print("Круг завершён")


# ==========================================================
# WATCHDOG — ОБРАБОТКА ИЗМЕНЕНИЙ CSV
# ==========================================================

class CsvHandler(FileSystemEventHandler):

    """
    Класс отслеживает изменения CSV файла.

    Когда файл изменяется:
        читается последняя строка
        извлекаются координаты
        запускается движение робота.
    """

    def __init__(self, robot: RobotApi):

        self.robot = robot
        self.last_row = None     # последняя обработанная строка
        self.busy = False        # флаг занятости робота


    def on_modified(self, event):

        # игнорировать изменения других файлов
        if Path(event.src_path) != CSV_PATH:
            return

        # если робот занят — игнорируем событие
        if self.busy:
            return

        # небольшая задержка чтобы файл успел записаться
        time.sleep(0.2)

        row = read_last_csv_row()

        # если строка не изменилась — ничего не делать
        if not row or row == self.last_row:
            return

        try:
            # преобразование значений
            x_cm, y_cm, r_cm = map(float, row)

        except ValueError:
            print("Ошибка CSV:", row)
            return

        self.busy = True

        try:

            # запуск движения робота
            execute_full_circle(self.robot, x_cm, y_cm, r_cm)

            # запомнить обработанную строку
            self.last_row = row

        finally:
            self.busy = False


# ==========================================================
# MAIN — ЗАПУСК СИСТЕМЫ
# ==========================================================

def main():

    # подключение к роботу
    robot = RobotApi(ROBOT_IP, show_std_traceback=True)

    # перезапуск контроллера
    robot.controller_state.set("off")

    # установка массы инструмента
    robot.payload.set(0, (0, 0, 0))

    # запуск контроллера
    robot.controller_state.set("run", await_sec=60)


    # создание наблюдателя файловой системы
    observer = Observer()

    observer.schedule(
        CsvHandler(robot),
        path=str(CSV_PATH.parent),
        recursive=False
    )

    observer.start()

    print("Ожидание обновления CSV...")


    # бесконечный цикл ожидания событий
    try:
        while True:
            time.sleep(1)

    except KeyboardInterrupt:
        observer.stop()

    observer.join()


# ==========================================================
# ТОЧКА ВХОДА
# ==========================================================

if __name__ == "__main__":
    main()