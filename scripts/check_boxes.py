"""Read-only lab diagnostic. No arm SDK connection or CAN writes."""
from contextlib import ExitStack
from pathlib import Path
import select
import socket
import struct
import sys
import time


def inspect_buses(master, slave):
    latest = {master: {}, slave: {}}
    with ExitStack() as stack:
        channels = {}
        for channel in latest:
            bus = stack.enter_context(socket.socket(socket.AF_CAN, socket.SOCK_RAW, socket.CAN_RAW))
            bus.bind((channel,))
            channels[bus] = channel
        end = time.monotonic() + 1.5
        while time.monotonic() < end:
            for bus in select.select(list(channels), [], [], 0.05)[0]:
                code, size, payload = struct.unpack("=IB3x8s", bus.recv(16))
                if size == 8:
                    latest[channels[bus]][code] = payload
    return latest


def report(master, slave, latest):
    feedback = latest[slave]
    print(f"主臂 {master} 收到 {len(latest[master])} 种报文，静止时可能没有新目标。")
    if not all(k in feedback for k in (0x2a1, 0x2a5, 0x2a6, 0x2a7, 0x2a8)):
        raise SystemExit("未收到完整从臂反馈，请核对主从接线及供电，暂不启动。")
    angles = [v / 1000 for k in (0x2a5, 0x2a6, 0x2a7)
              for v in struct.unpack(">ii", feedback[k])]
    status = feedback[0x2a1]
    print(f"从臂 {slave} 六轴（度）{angles}，状态字 {status.hex()}")
    if status[1] or any(status[6:]):
        raise SystemExit("控制器状态或错误码异常，暂不启动。")
    # Previously queried from the follower on 2026-12-13, in degrees.
    limits = [(-150,150), (0,180), (-170,0), (-89,89), (-89,89), (-180,180)]
    for j, (v, (lo, hi)) in enumerate(zip(angles, limits, strict=True), 1):
        if not lo <= v <= hi:
            raise SystemExit(f"J{j} 读数 {v}° 超出上次查询范围 [{lo}, {hi}]，请现场核实后再启动。")


def check_cameras(wrist, third):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "Teleop_Data_Collection/example/teleop"))
    from piper_master_slave_collect import D455Camera, select_camera_serials
    select_camera_serials(wrist, third)
    with ExitStack() as stack:
        cameras = []
        for serial in (wrist, third):
            camera = D455Camera(serial, 640, 480, 30)
            stack.callback(camera.stop)
            cameras.append(camera)
        for _ in range(30):
            for camera in cameras:
                rgb, _, _ = camera.get()
                if rgb.shape != (480, 640, 3):
                    raise RuntimeError(f"相机 {camera.serial} 返回错误尺寸 {rgb.shape}")
        print(f"双相机各读到 30 帧，配置为腕部 {wrist}、固定 {third}，请核对实际安装。")


if __name__ == "__main__":
    master, slave, wrist, third = sys.argv[1:]
    latest = inspect_buses(master, slave)
    check_cameras(wrist, third)
    report(master, slave, latest)
    print("已读到相机及从臂数据。未验证姿态对齐或物理停止。")
