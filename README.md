# 基于 PyQt5 的四轴无人机地面站与串口调参工具

面向小型四轴无人机飞控系统的上位机地面站工具，基于 **PyQt5** 与 **pyserial** 构建，兼容匿名通信协议（ANO），集成了串口调试助手、实时飞行姿态与波形监控、18 组飞控 PID 参数在线读写三大功能模块。

---

## 核心功能

- **串口助手（`views/serial_assist_widget.py`）**：串口自动扫描、波特率/校验位/停止位参数配置、收发字节统计、Hex/文本双模式收发，内置匿名二进制协议流式拆包与校验和校验。
- **飞控状态监控（`views/flight_status_widget.py`）**：基于 `QPainter` 自绘 3D 姿态球/水平仪、电子罗盘、多通道实时数据波形图及遥控通道/传感器数值面板。
- **飞控参数设置（`views/flight_setting_widget.py`）**：支持 18 组 PID 参数（滚转/俯仰/偏航角速度与角度环、高度/位置环等）在线读取、写入、恢复默认及飞行模式映射，并通过日志窗口实时反馈飞控 ACK 状态。
- **解耦架构**：采用 Qt 信号槽连接串口驱动、协议解析与三个子视图（主接线位于 `main.py` 的 `init_ui()`），界面文件与业务逻辑分离。

---

## 目录结构

```text
├── main.py                                           # 应用入口与多页信号槽总装
├── drivers/
│   └── driver_serial.py                              # pyserial 串口扫描与收发驱动封装
├── common/
│   └── utils.py                                      # 匿名协议帧解析/组包与校验工具
├── views/
│   ├── serial_assist_widget.py                       # 串口助手与协议分发视图
│   ├── flight_status_widget.py                       # 飞控状态、自绘姿态/罗盘与实时波形视图
│   ├── flight_setting_widget.py                      # 18 组 PID 读写与模式设置视图
│   └── serial_setting_dialog.py                      # 串口参数配置弹窗
├── ui/                                               # Qt Designer 界面文件（.ui 与 Ui_*.py）
├── docs/
│   └── 匿名科创地面站、遥控器及飞控板间通信协议.xlsx     # 通信协议参考表
└── requirements.txt
```

---

## 快速开始

```bash
pip install -r requirements.txt
python main.py
```
