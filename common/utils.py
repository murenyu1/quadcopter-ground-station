from __future__ import annotations  # 启用未来版本的类型注解功能，使得在当前版本中也可以使用更先进的类型注解语法。

# =========================
# 协议中会反复使用的枚举表
# =========================

# 飞行模式映射表，包含模式名称和对应的协议值。√
# 这些值直接对应匿名科创协议“数据定义”工作表里的飞行模式定义。
FLY_MODE_ITEMS = [
    ("无", 0x00),
    ("姿态", 0x01),
    ("定高", 0x02),
    ("定点", 0x03),
    ("航线", 0x11),
    ("降落", 0x20),
    ("返航", 0x21),
]

# 把上面的列表整理成“协议值 -> 中文名称”的字典，便于后续解析回传数据时查表。√
FLY_MODE_NAME_MAP = {value: name for name, value in FLY_MODE_ITEMS}

# GPS 定位状态在当前公开协议表中只明确写为 uint8，未给出具体枚举值定义。  ps：这也没找到啊，不管了
GPS_POSITION_STATE_MAP = {}

# 自定义扩展命令：
# 老师要求“写 PID”“保存 PID”“重置 PID”三者语义分离。
# 当前匿名科创公开协议没有单独定义“保存 PID 到 FLASH”和“从 FLASH 重载 PID”命令，
# 因此这里扩展两个 CMD2 常量，要求与分工一的下位机实现保持一致。
CUSTOM_CMD_SAVE_PID_TO_FLASH = 0xA2
CUSTOM_CMD_RELOAD_PID_FROM_FLASH = 0xA3


# =========================
# 基础工具函数：负责字节和数字之间的转换
# =========================

# 普通串口文本解码函数。√
# 如果收到的不是标准匿名协议帧，而是普通文本，也尽量把它显示出来。都失败时，用 utf-8 容错解码，至少不让程序崩。
def decode_data(bytes_arr: bytes) -> str:
    for encoding in ("utf-8", "gbk", "latin-1"):
        try:
            return bytes_arr.decode(encoding)
        except UnicodeDecodeError:
            continue
    return bytes_arr.decode("utf-8", errors="replace")


# 把字节流转成十六进制字符串，每个字节用两位十六进制表示，字节之间用空格分隔。√
# 例如 b'\xAA\xAF\x01' 会变成 "AA AF 01"。
def bytes_to_hex(data: bytes) -> str:
    return " ".join(f"{byte:02X}" for byte in data)


# 把两个字节的高低位组合成一个 16 位有符号整数。√
# 匿名协议中很多字段都是 int16，例如 ROL/PIT/YAW、ACC/GYRO/MAG、PID 参数等。
def _to_int16(high: int, low: int) -> int:
    value = (high << 8) | low
    if value & 0x8000:
        value -= 0x10000  # 如果最高位是 1，说明它原本表示负数，需要按补码还原。
    return value


# 把两个字节组合成一个 16 位无符号整数。√
# 常用于参数序号、电压、电流等不带正负号的数据。
def _to_uint16(high: int, low: int) -> int:
    return (high << 8) | low


# 把四个字节组合成一个 32 位有符号整数。√
# 协议中的高度、经纬度等较大范围字段会用到这个函数。
def _to_int32(b0: int, b1: int, b2: int, b3: int) -> int:
    value = (b0 << 24) | (b1 << 16) | (b2 << 8) | b3
    if value & 0x80000000:
        value -= 0x100000000  # 最高位为 1 时，同样按补码规则还原负数。
    return value


# 把四个字节组合成一个 32 位无符号整数。
# 常用于协议中的经纬度原始值、波特率等只表示正数的大整数。
def _to_uint32(b0: int, b1: int, b2: int, b3: int) -> int:
    return (b0 << 24) | (b1 << 16) | (b2 << 8) | b3


# 把一个字节还原成 8 位有符号整数。√
# 协议里的 OF_DX/OF_DY、DEVIATION_X/Y/Z 等 int8 字段会用到。
def _to_int8(value: int) -> int:
    value = int(value) & 0xFF
    return value - 0x100 if value & 0x80 else value


# 把整数重新拆成两个字节，主要用于发送需要 int16 格式的协议字段。√
# 写 PID 时，P/I/D 会先乘 1000，再通过这个函数拆成高字节和低字节。
def _pack_int16(value: int) -> tuple[int, int]:
    value = max(-32768, min(32767, int(value)))  # 先限制在 int16 合法范围内，避免溢出。
    if value < 0:
        value += 0x10000  # 负数转成 16 位补码形式后再拆字节。
    return (value >> 8) & 0xFF, value & 0xFF


# 把飞行模式协议值翻译成中文模式名。√
# 如果没有对应定义，则直接返回 0x?? 形式，方便继续排查未知模式。
def get_fly_mode_name(mode_value: int) -> str:
    mode_value = int(mode_value) & 0xFF
    return FLY_MODE_NAME_MAP.get(mode_value, f"0x{mode_value:02X}")


# 把 GPS 定位状态的协议值翻译成可读文本。√
# 由于当前公开协议表没有给出具体状态枚举，这里按原始十六进制值显示，避免做额外假设。
def get_gps_position_state_name(state_value: int) -> str:
    state_value = int(state_value) & 0xFF
    return GPS_POSITION_STATE_MAP.get(state_value, f"0x{state_value:02X}")


# =========================
# 组帧函数：把界面动作翻译成匿名协议帧
# =========================

# 统一构造匿名科创下发帧。√
# 协议格式固定为：AA AF + 功能字 + 长度 + 数据区 + SUM。
def build_ano_frame(frame_type: int, payload: list[int] | bytes) -> bytes:
    if isinstance(payload, bytes):
        payload_bytes = payload
    else:
        payload_bytes = bytes(payload)

    frame = bytearray()  # 使用可变字节数组，便于逐个拼接协议字段。
    frame.append(0xAA)  # 帧头第 1 个字节。
    frame.append(0xAF)  # 帧头第 2 个字节。AA AF 表示“上位机发给飞控”的帧。
    frame.append(frame_type & 0xFF)  # 功能字，决定这帧表示什么命令。
    frame.append(len(payload_bytes) & 0xFF)  # 长度字段，只统计数据区 payload 的字节数。
    frame.extend(payload_bytes)  # 追加数据区。
    frame.append(sum(frame) & 0xFF)  # SUM 从帧头开始累加，只保留低 8 位。
    return bytes(frame)


# 构造“读取 PID”请求帧。√
# 对应匿名协议“飞控收 -> ACK(0x02) -> CMD2=0x01”，协议要求返回 AAAA 10~15 数据帧。
# 回传解析代码位置：parse_ano_frame() 中 common/utils.py 第 935 行起。
def build_read_pid_frame() -> bytes:
    return build_ano_frame(0x02, [0x01])


# 构造“读取版本信息”请求帧。√
# 对应匿名协议“飞控收 -> ACK(0x02) -> CMD2=0xA0”，协议要求返回 AAAA 00 数据帧。
# 回传解析代码位置：parse_ano_frame() 中 common/utils.py 第 364 行起。
def build_read_version_frame() -> bytes:
    return build_ano_frame(0x02, [0xA0])


# 构造“恢复默认参数”请求帧。√
# 对应匿名协议“飞控收 -> ACK(0x02) -> CMD2=0xA1”。
def build_restore_default_frame() -> bytes:
    return build_ano_frame(0x02, [0xA1])


# 构造“保存 PID 到 FLASH”请求帧。
# 这是在官方 ACK(0x02) 命令集合上的项目自定义扩展，CMD2=0xA2。
def build_save_pid_frame() -> bytes:
    return build_ano_frame(0x02, [CUSTOM_CMD_SAVE_PID_TO_FLASH])


# 构造“从 FLASH 重载 PID 到运行变量”请求帧。
# 这是在官方 ACK(0x02) 命令集合上的项目自定义扩展，CMD2=0xA3。
def build_reload_pid_from_flash_frame() -> bytes:
    return build_ano_frame(0x02, [CUSTOM_CMD_RELOAD_PID_FROM_FLASH])


# 构造“读取飞行模式设置”请求帧。√
# 对应匿名协议“飞控收 -> ACK(0x02) -> CMD2=0x02”，协议要求返回 AAAA 0A 数据帧。
# 回传解析代码位置：parse_ano_frame() 中 common/utils.py 第 899 行起。
def build_read_fly_mode_frame() -> bytes:
    return build_ano_frame(0x02, [0x02])


# 构造“读取飞控内航点数量”请求帧。√
# 对应匿名协议“飞控收 -> ACK(0x02) -> CMD2=0x21”，协议要求返回 AAAA 20 数据帧。
# 回传解析代码位置：parse_ano_frame() 中 common/utils.py 第 522 行起。
def build_read_waypoint_count_frame() -> bytes:
    return build_ano_frame(0x02, [0x21])


# 构造“写入飞行模式”请求帧。√
# 对应匿名协议“飞控收 -> FLY MODEL(0x0A)”。
# 数据区固定为 9 个字节，依次表示 AUX1~AUX3 的低/中/高三个挡位模式。
def build_write_fly_mode_frame(mode_values: list[int] | tuple[int, ...]) -> bytes:
    payload = [int(value) & 0xFF for value in list(mode_values)[:9]]
    while len(payload) < 9:
        payload.append(0)  # 如果不足 9 个模式值，就按协议要求补 0。
    return build_ano_frame(0x0A, payload)


# 构造“加速度校准”命令帧。ACC校准√
# 对应匿名协议“飞控收 -> CONMAND(0x01) -> CMD1=0x01”。
def build_acc_calibration_frame() -> bytes:
    return build_ano_frame(0x01, [0x01])


# 构造“陀螺仪校准”命令帧。GYRO校准√
# 对应匿名协议“飞控收 -> CONMAND(0x01) -> CMD1=0x02”。
def build_gyro_calibration_frame() -> bytes:
    return build_ano_frame(0x01, [0x02])


# 构造“高度校准”命令帧。ALT高度校准√
# 对应匿名协议“飞控收 -> CONMAND(0x01) -> CMD1=0x03”。
# 协议文档说明该命令主要给光流模块使用。
def build_alt_calibration_frame() -> bytes:
    return build_ano_frame(0x01, [0x03])


# 构造“罗盘校准”命令帧。MAG校准√
# 对应匿名协议“飞控收 -> CONMAND(0x01) -> CMD1=0x04”。
def build_mag_calibration_frame() -> bytes:
    return build_ano_frame(0x01, [0x04])


# 构造“气压计校准”命令帧。BARO校准√
# 对应匿名协议“飞控收 -> CONMAND(0x01) -> CMD1=0x05”。
def build_baro_calibration_frame() -> bytes:
    return build_ano_frame(0x01, [0x05])


# 构造“惯性校准”命令帧。√
# 对应匿名协议“飞控收 -> CONMAND(0x01) -> CMD1=0x10”。
# 这里按协议修正为 0x10，不能误发成 0x03。
def build_acc_gyro_calibration_frame() -> bytes:
    return build_ano_frame(0x01, [0x10])


# 构造“退出 6 面校准”命令帧。√
# 对应匿名协议“飞控收 -> CONMAND(0x01) -> CMD1=0x20”。
def build_exit_level_calibration_frame() -> bytes:
    return build_ano_frame(0x01, [0x20])


# 构造“6 面校准第 N 步”命令帧。√
# 协议中第 1~6 步分别是 0x21~0x26，因此这里使用 0x20 + step 来计算。
def build_level_calibration_step_frame(step: int) -> bytes:
    step = max(1, min(6, int(step)))  # 保证步数不会超出协议规定范围。
    return build_ano_frame(0x01, [0x20 + step])


# 构造“读取参数”请求帧。√
# 对应匿名协议“飞控收 -> READ PARAMETER(0x08)”。
# 数据区格式：uint16 PARAMETER。
def build_read_parameter_frame(parameter_index: int) -> bytes:
    index = int(parameter_index) & 0xFFFF
    return build_ano_frame(0x08, [(index >> 8) & 0xFF, index & 0xFF])


# 构造“写参数”请求帧。√
# 对应匿名协议“飞控收 -> PARAMETER SET(0x09)”。
# 数据区格式：uint16 PARAMETER + uint32 VALUE。
def build_write_parameter_frame(parameter_index: int, parameter_value: float | int) -> bytes:
    index = int(parameter_index) & 0xFFFF
    value = int(round(float(parameter_value)))  # 协议最终按整数发送，界面上的浮点值需要先转成整数。
    value &= 0xFFFFFFFF  # 限制到 32 位无符号整数范围。
    return build_ano_frame(0x09, [
        (index >> 8) & 0xFF,
        index & 0xFF,
        (value >> 24) & 0xFF,
        (value >> 16) & 0xFF,
        (value >> 8) & 0xFF,
        value & 0xFF,
    ])


# 构造写 PID 的 6 组数据帧。√
# 对应匿名协议“飞控收 -> PID1~PID6(0x10~0x15)”。
# 协议规定：每 3 组 PID 构成一帧，每个 P/I/D 按 int16 发送，发送前需乘 1000。
def build_pid_write_frames(pid_values: list[dict]) -> list[bytes]:
    frames = []
    ordered = sorted(pid_values, key=lambda item: item.get("index", 0))  # 先按 PID 序号排序，保证发包顺序正确。

    for group in range(6):
        start = group * 3
        group_values = ordered[start:start + 3]
        if len(group_values) < 3:
            break  # 不足 3 组就无法组成完整一帧，直接停止。

        payload = []
        for item in group_values:
            for key in ("p", "i", "d"):
                packed = _pack_int16(round(float(item.get(key, 0.0)) * 1000))
                payload.extend(packed)  # 每个参数会拆成两个字节依次放进数据区。

        frames.append(build_ano_frame(0x10 + group, payload))  # 第 1 帧是 0x10，第 2 帧是 0x11，依次递增。

    return frames


# =========================
# 串口流式拆包器：把连续字节流切成完整协议帧
# =========================

# 串口收到的是连续字节流，不会天然帮你分好“第 1 帧、第 2 帧”。
# 这个类的任务就是：根据匿名协议的帧头、长度字段，把数据一帧一帧切出来。
class AnoStreamParser:
    def __init__(self):
        self._buffer = bytearray()  # 缓冲区中可能同时存在半帧、整帧、甚至多帧数据。

    # 向解析器喂入一批新字节，并返回本次成功解析出的所有帧。
    def feed(self, data: bytes) -> list[dict]:
        messages = []
        if not data:
            return messages

        self._buffer.extend(data)  # 新数据先接到缓冲区后面。

        while True:
            frame = self._pop_frame()
            if frame is None:
                break  # 当前还凑不出完整帧时，等下一批串口数据再继续。

            parsed = parse_ano_frame(frame)  # 每切出一帧，就交给真正的协议解析函数去解释含义。
            messages.append(parsed if parsed else {
                "type": "unknown",
                "message": bytes_to_hex(frame),
                "frame": frame,
            })

        return messages

    # 尝试从缓冲区前面弹出一帧完整协议帧。
    def _pop_frame(self) -> bytes | None:
        if len(self._buffer) < 5:
            return None  # 最短协议帧也要有：帧头2 + 功能字1 + 长度1 + 校验1。

        start = self._find_header()  # 先找帧头位置。
        if start < 0:
            self._buffer.clear()  # 一个帧头都找不到，说明当前缓冲区基本都是无效数据。
            return None

        if start > 0:
            del self._buffer[:start]  # 把帧头之前的垃圾字节删掉。

        if len(self._buffer) < 5:
            return None

        data_len = self._buffer[3]  # 第 4 个字节是长度字段，表示数据区有多少字节。
        frame_len = data_len + 5  # 总长度 = 帧头2 + 功能字1 + 长度1 + 数据区N + 校验1。
        if len(self._buffer) < frame_len:
            return None  # 数据还没收完整，继续等下一批字节。

        frame = bytes(self._buffer[:frame_len])
        del self._buffer[:frame_len]
        return frame

    # 在缓冲区中查找帧头。
    # 匿名协议常见帧头有两种：AA AA（飞控发）和 AA AF（上位机发）。
    def _find_header(self) -> int:
        for index in range(len(self._buffer) - 1):
            if self._buffer[index] == 0xAA and self._buffer[index + 1] in (0xAA, 0xAF):
                return index
        return -1


# =========================
# 协议解析函数：把一帧完整字节翻译成结构化数据
# =========================

# 这个函数基本对应匿名科创协议文档“飞控发”工作表里的各类回传帧定义。√
# 它负责把原始字节解释成 Python 字典，便于界面层直接使用。
def parse_ano_frame(frame: bytes) -> dict | None:
    if len(frame) < 5:
        return None
    if frame[0] != 0xAA or frame[1] not in (0xAA, 0xAF):
        return None

    # 先做 SUM 校验，校验失败时直接返回 invalid，便于界面提示问题。
    if (sum(frame[:-1]) & 0xFF) != frame[-1]:
        return {
            "type": "invalid",
            "message": f"[校验失败] {bytes_to_hex(frame)}",
            "frame": frame,
        }

    frame_type = frame[2]  # 功能字，决定这帧数据应该按什么格式解析。
    payload = frame[4:-1]  # 去掉帧头、功能字、长度、校验，只保留真正的数据区。

    # 如果第二个字节是 0xAF，说明这是一帧“上位机下发帧”被当作原始数据捕获到了。√
    # 这里把它按命令帧展示出来，主要用于调试串口发送过程。
    if frame[1] == 0xAF:
        return {
            "type": "command",
            "command_type": frame_type,
            "payload_hex": bytes_to_hex(payload),
            "message": f"[下发命令] 类型 0x{frame_type:02X}, 数据 {bytes_to_hex(payload)}",
            "frame": frame,
        }
        
        
    # 解析版本信息帧，对应协议“飞控发 -> VER(0x00)”。√
    # 文档里版本号字段按 *100 传输，所以这里要除以 100 还原实际显示值。
    if frame_type == 0x00 and len(payload) >= 9:
        hardware_type = payload[0]
        hardware_ver = _to_uint16(payload[1], payload[2]) / 100.0
        software_ver = _to_uint16(payload[3], payload[4]) / 100.0
        protocol_ver = _to_uint16(payload[5], payload[6]) / 100.0
        bootloader_ver = _to_uint16(payload[7], payload[8]) / 100.0
        return {
            "type": "version",
            "hardware_type": hardware_type,
            "hardware_ver": hardware_ver,
            "software_ver": software_ver,
            "protocol_ver": protocol_ver,
            "bootloader_ver": bootloader_ver,
            "message": (
                f"[版本] 硬件类型 {hardware_type}, 硬件版本 {hardware_ver:.2f}, "
                f"软件版本 {software_ver:.2f}, 协议版本 {protocol_ver:.2f}, Bootloader {bootloader_ver:.2f}"
            ),
            "frame": frame,
        }

    # 解析状态帧，对应协议“飞控发 -> STATUS(0x01)”。√
    # 数据区顺序和文档完全一致：ROL、PIT、YAW、ALT_USE、FLY_MODEL、ARMED。宽松判定：len(payload) >= 10
    if frame_type == 0x01 and len(payload) >= 12:
        roll = _to_int16(payload[0], payload[1]) / 100.0
        pitch = _to_int16(payload[2], payload[3]) / 100.0
        yaw = _to_int16(payload[4], payload[5]) / 100.0
        altitude = _to_int32(payload[6], payload[7], payload[8], payload[9])
        fly_mode = payload[10] if len(payload) > 10 else 0
        fly_mode_name = get_fly_mode_name(fly_mode)
        armed = payload[11] if len(payload) > 11 else 0
        armed_text = "解锁" if armed else "锁定"
        return {
            "type": "status",
            "roll": roll,
            "pitch": pitch,
            "yaw": yaw,
            "altitude": altitude,
            "fly_mode": fly_mode,
            "fly_mode_name": fly_mode_name,
            "armed": armed,
            "armed_text": armed_text,
            "message": (
                f"[飞控状态] 滚转角 {roll:.2f} 度, 俯仰角 {pitch:.2f} 度, "
                f"偏航角 {yaw:.2f} 度, 高度 {altitude}, 模式 {fly_mode_name}, {armed_text}"
            ),
            "frame": frame,
        }

    # 解析传感器帧，对应协议“飞控发 -> SENSER(0x02)”。√
    if frame_type == 0x02 and len(payload) >= 18:
        acc_x = _to_int16(payload[0], payload[1])
        acc_y = _to_int16(payload[2], payload[3])
        acc_z = _to_int16(payload[4], payload[5])
        gyr_x = _to_int16(payload[6], payload[7])
        gyr_y = _to_int16(payload[8], payload[9])
        gyr_z = _to_int16(payload[10], payload[11])
        mag_x = _to_int16(payload[12], payload[13])
        mag_y = _to_int16(payload[14], payload[15])
        mag_z = _to_int16(payload[16], payload[17])
        return {
            "type": "sensor",
            "acc_x": acc_x,
            "acc_y": acc_y,
            "acc_z": acc_z,
            "gyr_x": gyr_x,
            "gyr_y": gyr_y,
            "gyr_z": gyr_z,
            "mag_x": mag_x,
            "mag_y": mag_y,
            "mag_z": mag_z,
            "message": (
                f"[传感器] ACC({acc_x}, {acc_y}, {acc_z}), "
                f"GYR({gyr_x}, {gyr_y}, {gyr_z}), MAG({mag_x}, {mag_y}, {mag_z})"
            ),
            "frame": frame,
        }

    # 解析遥控通道帧，对应协议“飞控发 -> RCDATA(0x03)”。√
    # 这里把 10 个通道依次拆出来，同时生成一条更适合日志显示的 message。
    if frame_type == 0x03 and len(payload) >= 20:
        names = ("thr", "yaw", "roll", "pitch", "aux1", "aux2", "aux3", "aux4", "aux5", "aux6")
        values = {}
        message_parts = []
        for index, name in enumerate(names):
            value = _to_int16(payload[index * 2], payload[index * 2 + 1])
            values[name] = value
            message_parts.append(f"{name.upper()}={value}")
        return {
            "type": "rcdata",
            **values,
            "message": "[遥控通道] " + ", ".join(message_parts),
            "frame": frame,
        }

    # 解析 GPS 信息帧，对应协议“飞控发 -> GPSDATA(0x04)”。√
    # 经纬度按文档要求除以 10000000，回航角按文档要求除以 10。
    if frame_type == 0x04 and len(payload) >= 12:
        position_state = payload[0]
        satellite_count = payload[1]
        longitude = _to_int32(payload[2], payload[3], payload[4], payload[5]) / 10000000.0
        latitude = _to_int32(payload[6], payload[7], payload[8], payload[9]) / 10000000.0
        home_yaw = _to_int16(payload[10], payload[11]) / 10.0
        position_state_name = get_gps_position_state_name(position_state)
        return {
            "type": "gps",
            "position_state": position_state,
            "position_state_name": position_state_name,
            "satellite_count": satellite_count,
            "longitude": longitude,
            "latitude": latitude,
            "home_yaw": home_yaw,
            "message": (
                f"[GPS] {position_state_name}, 星数 {satellite_count}, "
                f"经度 {longitude:.7f}, 纬度 {latitude:.7f}, 回航角 {home_yaw:.1f}°"
            ),
            "frame": frame,
        }

    # 解析电源帧，对应协议“飞控发 -> POWER(0x05)”。√
    # 电压和电流都按 *100 发送，所以这里要除以 100 恢复真实值。
    if frame_type == 0x05 and len(payload) >= 4:
        voltage = _to_uint16(payload[0], payload[1]) / 100.0
        current = _to_uint16(payload[2], payload[3]) / 100.0
        return {
            "type": "power",
            "voltage": voltage,
            "current": current,
            "message": f"[电源] 电压 {voltage:.2f} V, 电流 {current:.2f} A",
            "frame": frame,
        }

    # 解析高度扩展帧，对应协议“飞控发 -> SENSER2(0x07)”。√
    # 按协议字面保留原始单位：ALT_BAR 和 ALT_CSB 都按 cm 解释。
    if frame_type == 0x07 and len(payload) >= 6:
        baro = _to_int32(payload[0], payload[1], payload[2], payload[3])
        ultra = _to_uint16(payload[4], payload[5])
        return {
            "type": "sensor2",
            "baro": baro,
            "ultra": ultra,
            "message": f"[高度] 气压高度 {baro} cm, 超声高度 {ultra} cm",
            "frame": frame,
        }

    # 解析参数返回帧，对应协议“飞控发 -> PARAMETER SET(0x09)”。√
    if frame_type == 0x09 and len(payload) >= 6:
        parameter_index = _to_uint16(payload[0], payload[1])
        parameter_value = ((payload[2] << 24) | (payload[3] << 16) | (payload[4] << 8) | payload[5]) & 0xFFFFFFFF
        return {
            "type": "parameter",
            "parameter_index": parameter_index,
            "parameter_value_raw": parameter_value,
            "message": f"[参数] 序号 {parameter_index}, 原始值 {parameter_value}",
            "frame": frame,
        }

    # 解析航点数量返回帧，对应协议“飞控发 -> FP_NUM(0x20)”。√
    # 数据区至少包含一个 uint16 FP_NUM，表示飞控当前存储的航点数量。
    if frame_type == 0x20 and len(payload) >= 2:
        waypoint_count = _to_uint16(payload[0], payload[1])
        return {
            "type": "waypoint_count",
            "waypoint_count": waypoint_count,
            "message": f"[航点数量] 飞控当前共有 {waypoint_count} 个航点",
            "frame": frame,
        }

    # 解析航点信息返回帧，对应协议“飞控发 -> FP(0x21)”。√
    # 字段格式来自“数据定义 -> 航点信息”，总长度为 25 字节。
    if frame_type == 0x21 and len(payload) >= 25:
        waypoint_index = _to_uint16(payload[0], payload[1])
        longitude_raw = _to_uint32(payload[2], payload[3], payload[4], payload[5])
        latitude_raw = _to_uint32(payload[6], payload[7], payload[8], payload[9])
        altitude = _to_int32(payload[10], payload[11], payload[12], payload[13])
        action = payload[14]
        action_param_1 = payload[15]
        action_param_2 = payload[16]
        action_param_3 = payload[17]
        action_param_4 = payload[18]
        horizontal_speed = _to_uint16(payload[19], payload[20])
        vertical_speed = _to_uint16(payload[21], payload[22])
        heading = _to_uint16(payload[23], payload[24]) / 10.0
        return {
            "type": "waypoint",
            "waypoint_index": waypoint_index,
            "longitude_raw": longitude_raw,
            "latitude_raw": latitude_raw,
            "altitude": altitude,
            "action": action,
            "action_param_1": action_param_1,
            "action_param_2": action_param_2,
            "action_param_3": action_param_3,
            "action_param_4": action_param_4,
            "horizontal_speed": horizontal_speed,
            "vertical_speed": vertical_speed,
            "heading": heading,
            "message": (
                f"[航点信息] 序号 {waypoint_index}, 经度原始值 {longitude_raw}, 纬度原始值 {latitude_raw}, "
                f"高度 {altitude} cm, 动作 {action}, 水平速度 {horizontal_speed} cm/s, "
                f"垂直速度 {vertical_speed} cm/s, 朝向 {heading:.1f}°"
            ),
            "frame": frame,
        }

    # 解析速度帧，对应协议“飞控发 -> 0x0B”。√
    # 按协议字面保留原始字段名和单位：SPEED_ROL / SPEED_PIT / SPEED_Z（cm）。
    if frame_type == 0x0B and len(payload) >= 6:
        speed_rol = _to_int16(payload[0], payload[1])
        speed_pit = _to_int16(payload[2], payload[3])
        speed_z = _to_int16(payload[4], payload[5])
        return {
            "type": "speed",
            "speed_rol": speed_rol,
            "speed_pit": speed_pit,
            "speed_z": speed_z,
            "message": f"[速度] ROL {speed_rol} cm, PIT {speed_pit} cm, Z {speed_z} cm",
            "frame": frame,
        }

    # 解析无线定位测距数据帧，对应协议“飞控发 -> Distances(0x30)”。√
    if frame_type == 0x30 and len(payload) >= 13:
        group = payload[0]
        dist_fl = _to_uint16(payload[1], payload[2])
        dist_fr = _to_uint16(payload[3], payload[4])
        dist_bl = _to_uint16(payload[5], payload[6])
        dist_br = _to_uint16(payload[7], payload[8])
        alt_l_1 = _to_uint16(payload[9], payload[10])
        alt_l_2 = _to_uint16(payload[11], payload[12])
        return {
            "type": "distance",
            "group": group,
            "dist_fl": dist_fl,
            "dist_fr": dist_fr,
            "dist_bl": dist_bl,
            "dist_br": dist_br,
            "alt_l_1": alt_l_1,
            "alt_l_2": alt_l_2,
            "message": (
                f"[测距数据] 组 {group}, FL {dist_fl} cm, FR {dist_fr} cm, "
                f"BL {dist_bl} cm, BR {dist_br} cm, ALT1 {alt_l_1} cm, ALT2 {alt_l_2} cm"
            ),
            "frame": frame,
        }

    # 解析无线定位测距差分帧，对应协议“飞控发 -> D_Distances(0x31)”。√
    if frame_type == 0x31 and len(payload) >= 13:
        group = payload[0]
        dist_fl_d = _to_int16(payload[1], payload[2])
        dist_fr_d = _to_int16(payload[3], payload[4])
        dist_bl_d = _to_int16(payload[5], payload[6])
        dist_br_d = _to_int16(payload[7], payload[8])
        alt_l_1_d = _to_int16(payload[9], payload[10])
        alt_l_2_d = _to_int16(payload[11], payload[12])
        return {
            "type": "distance_diff",
            "group": group,
            "dist_fl_d": dist_fl_d,
            "dist_fr_d": dist_fr_d,
            "dist_bl_d": dist_bl_d,
            "dist_br_d": dist_br_d,
            "alt_l_1_d": alt_l_1_d,
            "alt_l_2_d": alt_l_2_d,
            "message": (
                f"[测距差分] 组 {group}, FL {dist_fl_d} cm, FR {dist_fr_d} cm, "
                f"BL {dist_bl_d} cm, BR {dist_br_d} cm, ALT1 {alt_l_1_d} cm, ALT2 {alt_l_2_d} cm"
            ),
            "frame": frame,
        }

    # 解析无线定位位置数据帧，对应协议“飞控发 -> Location(0x32)”。√
    if frame_type == 0x32 and len(payload) >= 7:
        tag_num = payload[0]
        loc_x = _to_int16(payload[1], payload[2])
        loc_y = _to_int16(payload[3], payload[4])
        loc_z = _to_int16(payload[5], payload[6])
        return {
            "type": "location",
            "tag_num": tag_num,
            "loc_x": loc_x,
            "loc_y": loc_y,
            "loc_z": loc_z,
            "message": f"[位置数据] TAG {tag_num}, X {loc_x} cm, Y {loc_y} cm, Z {loc_z} cm",
            "frame": frame,
        }

    # 解析无线定位位置差分帧，对应协议“飞控发 -> D_Location(0x33)”。√
    if frame_type == 0x33 and len(payload) >= 7:
        tag_num = payload[0]
        loc_x_d = _to_int16(payload[1], payload[2])
        loc_y_d = _to_int16(payload[3], payload[4])
        loc_z_d = _to_int16(payload[5], payload[6])
        return {
            "type": "location_diff",
            "tag_num": tag_num,
            "loc_x_d": loc_x_d,
            "loc_y_d": loc_y_d,
            "loc_z_d": loc_z_d,
            "message": f"[位置差分] TAG {tag_num}, X {loc_x_d} cm, Y {loc_y_d} cm, Z {loc_z_d} cm",
            "frame": frame,
        }

    # 解析无线定位模块设置帧，对应协议“飞控发 -> Location Set(0x3A)”。√
    if frame_type == 0x3A and len(payload) >= 21:
        width_raw = _to_uint16(payload[6], payload[7])
        length_raw = _to_uint16(payload[8], payload[9])
        height_raw = _to_uint16(payload[10], payload[11])
        a_delay_raw = _to_uint16(payload[13], payload[14])
        uart_baud = _to_uint32(payload[15], payload[16], payload[17], payload[18])
        return {
            "type": "location_set",
            "mode": payload[0],
            "anchor_num": payload[1],
            "anchor_cnt": payload[2],
            "tag_num": payload[3],
            "tag_cnt": payload[4],
            "rf_mode": payload[5],
            "width_raw": width_raw,
            "width": width_raw / 100.0,
            "length_raw": length_raw,
            "length": length_raw / 100.0,
            "height_raw": height_raw,
            "height": height_raw / 100.0,
            "filter_set": payload[12],
            "a_delay_raw": a_delay_raw,
            "a_delay": a_delay_raw / 100.0,
            "uart_baud": uart_baud,
            "enable_ins": payload[19],
            "out_select": payload[20],
            "message": (
                f"[无线定位设置] MODE {payload[0]}, ANCHOR_NUM {payload[1]}, ANCHOR_CNT {payload[2]}, "
                f"TAG_NUM {payload[3]}, TAG_CNT {payload[4]}, RF_MODE {payload[5]}, "
                f"WIDTH {width_raw / 100.0:.2f}, LENGTH {length_raw / 100.0:.2f}, HEIGHT {height_raw / 100.0:.2f}, "
                f"FILTER {payload[12]}, A_DELAY {a_delay_raw / 100.0:.2f}, UART {uart_baud}, "
                f"ENABLE_INS {payload[19]}, OUT_SELECT {payload[20]}"
            ),
            "frame": frame,
        }

    # 解析无线定位模块校准参数帧，对应协议“飞控发 -> Location Set2(0x3B)”。√
    if frame_type == 0x3B and len(payload) >= 12:
        cal_values_raw = [
            _to_int16(payload[0], payload[1]),
            _to_int16(payload[2], payload[3]),
            _to_int16(payload[4], payload[5]),
            _to_int16(payload[6], payload[7]),
            _to_int16(payload[8], payload[9]),
            _to_int16(payload[10], payload[11]),
        ]
        return {
            "type": "location_set2",
            "cal_anc_raw": cal_values_raw,
            "cal_anc": [value / 100.0 for value in cal_values_raw],
            "message": "[无线定位设置2] " + ", ".join(
                f"CAL_ANC{i + 1} {value / 100.0:.2f}" for i, value in enumerate(cal_values_raw)
            ),
            "frame": frame,
        }

    # 解析数传模块设置帧，对应协议“飞控发 -> RadioLink Set(0x40)”。√
    if frame_type == 0x40 and len(payload) >= 15:
        rl_uart_baud = _to_uint32(payload[2], payload[3], payload[4], payload[5])
        return {
            "type": "radio_link_set",
            "rl_run_mode": payload[0],
            "rl_enable_uart": payload[1],
            "rl_uart_baud": rl_uart_baud,
            "rl_air_speed": payload[6],
            "rl_local_addr": [payload[7], payload[8], payload[9]],
            "rl_remote_addr": [payload[10], payload[11], payload[12]],
            "rl_ch": payload[13],
            "rl_arc": payload[14],
            "message": (
                f"[数传设置] RUN_MODE {payload[0]}, ENABLE_UART {payload[1]}, UART {rl_uart_baud}, "
                f"AIR_SPEED {payload[6]}, LOCAL {payload[7]:02X}-{payload[8]:02X}-{payload[9]:02X}, "
                f"REMOTE {payload[10]:02X}-{payload[11]:02X}-{payload[12]:02X}, CH {payload[13]}, ARC {payload[14]}"
            ),
            "frame": frame,
        }

    # 解析光流模块设置帧，对应协议“飞控发 -> Optical Flow Set(0x50)”。√
    if frame_type == 0x50 and len(payload) >= 19:
        uart_baud = _to_uint32(payload[0], payload[1], payload[2], payload[3])
        return {
            "type": "optical_flow_set",
            "uart_baud": uart_baud,
            "of_data_mode": payload[4],
            "of_data_fset": payload[5],
            "alt_data_mode": payload[6],
            "alt_data_fset": payload[7],
            "mpu_data_mode": payload[8],
            "mpu_data_fset": payload[9],
            "mpu_data_rate_raw": payload[10],
            "mpu_data_rate": payload[10] / 100.0,
            "att_data_mode": payload[11],
            "att_data_fset": payload[12],
            "att_data_rate_raw": payload[13],
            "att_data_rate": payload[13] / 100.0,
            "ctl_data_mode": payload[14],
            "ctl_data_rate_raw": payload[15],
            "ctl_data_rate": payload[15] / 100.0,
            "deviation_x": _to_int8(payload[16]),
            "deviation_y": _to_int8(payload[17]),
            "deviation_z": _to_int8(payload[18]),
            "message": (
                f"[光流设置] UART {uart_baud}, OF_MODE {payload[4]}, OF_FSET {payload[5]}, "
                f"ALT_MODE {payload[6]}, ALT_FSET {payload[7]}, MPU_MODE {payload[8]}, MPU_FSET {payload[9]}, "
                f"MPU_RATE {payload[10] / 100.0:.2f}, ATT_MODE {payload[11]}, ATT_FSET {payload[12]}, "
                f"ATT_RATE {payload[13] / 100.0:.2f}, CTL_MODE {payload[14]}, CTL_RATE {payload[15] / 100.0:.2f}, "
                f"DEV ({_to_int8(payload[16])}, {_to_int8(payload[17])}, {_to_int8(payload[18])})"
            ),
            "frame": frame,
        }

    # 解析匿名光流光流数据帧，对应协议“飞控发 -> Optical Flow(0x51)”。√
    if frame_type == 0x51 and len(payload) >= 5:
        mode = payload[0]
        of_quality = payload[1]
        if mode == 0 and len(payload) >= 5:
            of_dx = _to_int8(payload[2])
            of_dy = _to_int8(payload[3])
            of_lightness = payload[4]
            return {
                "type": "optical_flow_data",
                "mode": mode,
                "of_quality": of_quality,
                "of_dx": of_dx,
                "of_dy": of_dy,
                "of_lightness": of_lightness,
                "message": f"[光流数据] MODE 0, QUALITY {of_quality}, DX {of_dx}, DY {of_dy}, LIGHT {of_lightness}",
                "frame": frame,
            }
        if mode == 1 and len(payload) >= 11:
            of_dx2 = _to_int16(payload[2], payload[3])
            of_dy2 = _to_int16(payload[4], payload[5])
            of_dx2fix = _to_int16(payload[6], payload[7])
            of_dy2fix = _to_int16(payload[8], payload[9])
            of_lightness = payload[10]
            return {
                "type": "optical_flow_data",
                "mode": mode,
                "of_quality": of_quality,
                "of_dx2": of_dx2,
                "of_dy2": of_dy2,
                "of_dx2fix": of_dx2fix,
                "of_dy2fix": of_dy2fix,
                "of_lightness": of_lightness,
                "message": (
                    f"[光流数据] MODE 1, QUALITY {of_quality}, DX2 {of_dx2}, DY2 {of_dy2}, "
                    f"DX2FIX {of_dx2fix}, DY2FIX {of_dy2fix}, LIGHT {of_lightness}"
                ),
                "frame": frame,
            }

    # 解析匿名光流高度数据帧，对应协议“飞控发 -> Optical Flow Alt(0x52)”。√
    if frame_type == 0x52 and len(payload) >= 3:
        mode = payload[0]
        of_alt_raw = _to_uint16(payload[1], payload[2])
        return {
            "type": "optical_flow_alt",
            "mode": mode,
            "of_alt_raw": of_alt_raw,
            "of_alt": of_alt_raw / 100.0,
            "message": f"[光流高度] MODE {mode}, ALT {of_alt_raw / 100.0:.2f} m",
            "frame": frame,
        }

    # 解析匿名光流惯性数据帧，对应协议“飞控发 -> Optical Flow MPU(0x53)”。√
    if frame_type == 0x53 and len(payload) >= 13:
        mode = payload[0]
        gyr_x = _to_int16(payload[1], payload[2])
        gyr_y = _to_int16(payload[3], payload[4])
        gyr_z = _to_int16(payload[5], payload[6])
        acc_x = _to_int16(payload[7], payload[8])
        acc_y = _to_int16(payload[9], payload[10])
        acc_z = _to_int16(payload[11], payload[12])
        return {
            "type": "optical_flow_mpu",
            "mode": mode,
            "gyr_x": gyr_x,
            "gyr_y": gyr_y,
            "gyr_z": gyr_z,
            "acc_x": acc_x,
            "acc_y": acc_y,
            "acc_z": acc_z,
            "message": (
                f"[光流惯性] MODE {mode}, GYR({gyr_x}, {gyr_y}, {gyr_z}), "
                f"ACC({acc_x}, {acc_y}, {acc_z})"
            ),
            "frame": frame,
        }

    # 解析匿名光流姿态数据帧，对应协议“飞控发 -> Optical Flow ATT(0x54)”。√
    if frame_type == 0x54 and len(payload) >= 7:
        mode = payload[0]
        if mode == 0 and len(payload) >= 7:
            rol = _to_int16(payload[1], payload[2]) / 100.0
            pit = _to_int16(payload[3], payload[4]) / 100.0
            yaw = _to_int16(payload[5], payload[6]) / 100.0
            return {
                "type": "optical_flow_att",
                "mode": mode,
                "rol": rol,
                "pit": pit,
                "yaw": yaw,
                "message": f"[光流姿态] MODE 0, ROL {rol:.2f}°, PIT {pit:.2f}°, YAW {yaw:.2f}°",
                "frame": frame,
            }
        if mode == 1 and len(payload) >= 9:
            s1 = _to_int16(payload[1], payload[2]) / 10000.0
            s2 = _to_int16(payload[3], payload[4]) / 10000.0
            s3 = _to_int16(payload[5], payload[6]) / 10000.0
            s4 = _to_int16(payload[7], payload[8]) / 10000.0
            return {
                "type": "optical_flow_att",
                "mode": mode,
                "s1": s1,
                "s2": s2,
                "s3": s3,
                "s4": s4,
                "message": f"[光流姿态] MODE 1, S({s1:.4f}, {s2:.4f}, {s3:.4f}, {s4:.4f})",
                "frame": frame,
            }

    # 解析匿名光流控制数据帧，对应协议“飞控发 -> Optical Flow CTL(0x55)”。√
    if frame_type == 0x55 and len(payload) >= 4:
        pwm_values = [int(byte) & 0xFF for byte in payload]
        return {
            "type": "optical_flow_ctl",
            "pwm_values": pwm_values,
            "message": "[光流控制] PWM " + ", ".join(str(value) for value in pwm_values),
            "frame": frame,
        }

    # 解析飞行模式配置帧，对应协议“飞控发 -> FLY MODEL(0x0A)”。√
    # 9 个字节依次表示 AUX1~AUX3 的低/中/高三个挡位模式。
    if frame_type == 0x0A and len(payload) >= 9:
        values = [int(byte) for byte in payload[:9]]
        aux_text = []
        for aux_index in range(3):
            base = aux_index * 3
            names = [get_fly_mode_name(value) for value in values[base:base + 3]]
            aux_text.append(f"AUX{aux_index + 1}[{' / '.join(names)}]")
        return {
            "type": "fly_mode",
            "aux1_low_model": values[0],
            "aux1_mid_model": values[1],
            "aux1_high_model": values[2],
            "aux2_low_model": values[3],
            "aux2_mid_model": values[4],
            "aux2_high_model": values[5],
            "aux3_low_model": values[6],
            "aux3_mid_model": values[7],
            "aux3_high_model": values[8],
            "mode_values": values,
            "message": "[飞行模式] " + ", ".join(aux_text),
            "frame": frame,
        }

    # 解析电机 PWM 帧，对应协议“飞控发 -> MOTO(0x06)”。√
    # 当前按协议表字面定义处理：LEN=2，数据区只有一个 uint16 PWM_MOTO12345678。
    if frame_type == 0x06 and len(payload) >= 2:
        motor_pwm_raw = _to_uint16(payload[0], payload[1])
        return {
            "type": "motor_pwm",
            "motor_pwm_raw": motor_pwm_raw,
            "message": f"[电机PWM] 原始值 {motor_pwm_raw}",
            "frame": frame,
        }

    # 解析 PID 返回帧，对应协议“飞控发 -> PID1~PID6(0x10~0x15)”。√
    # 每 6 个字节是一组 PID，依次对应 Kp、Ki、Kd，协议里按 *1000 传输。
    if 0x10 <= frame_type <= 0x15 and len(payload) >= 18:
        pid_values = []
        for index in range(3):
            base = index * 6
            kp = _to_int16(payload[base], payload[base + 1]) / 1000.0
            ki = _to_int16(payload[base + 2], payload[base + 3]) / 1000.0
            kd = _to_int16(payload[base + 4], payload[base + 5]) / 1000.0
            pid_values.append({"kp": kp, "ki": ki, "kd": kd})
        return {
            "type": "pid",
            "group": frame_type - 0x0F,
            "pid_values": pid_values,
            "message": (
                f"[PID组 {frame_type - 0x0F}] "
                f"第一组 PID({pid_values[0]['kp']:.3f}, {pid_values[0]['ki']:.3f}, {pid_values[0]['kd']:.3f}), "
                f"第二组 PID({pid_values[1]['kp']:.3f}, {pid_values[1]['ki']:.3f}, {pid_values[1]['kd']:.3f}), "
                f"第三组 PID({pid_values[2]['kp']:.3f}, {pid_values[2]['ki']:.3f}, {pid_values[2]['kd']:.3f})"
            ),
            "frame": frame,
        }



    # 解析消息帧，对应协议“飞控发 -> MSG(0xEE)”。√
    # 这类帧常用于提示“校准成功”“校准失败”“恢复默认成功”等结果。
    if frame_type == 0xEE and len(payload) >= 2:
        msg_id = payload[0]
        msg_data = payload[1]
        msg_name_map = {
            0x01: "加速度",
            0x02: "陀螺仪",
            0x03: "罗盘",
            0x30: "无线定位模块",
            0x40: "匿名数传",
        }
        msg_data_map = {
            0x01: "校准成功",
            0x31: "设置成功",
            0x32: "设置成功2",
            0xA1: "恢复默认成功",
            0xE1: "校准失败",
        }
        msg_name = msg_name_map.get(msg_id, f"0x{msg_id:02X}")
        msg_text = msg_data_map.get(msg_data, f"0x{msg_data:02X}")
        return {
            "type": "msg",
            "msg_id": msg_id,
            "msg_data": msg_data,
            "message": f"[消息] {msg_name}: {msg_text}",
            "frame": frame,
        }

    # 解析校验返回帧，对应协议“飞控发 -> CHECK(0xEF)”。√
    # 一些需要返回校验的命令，飞控收到后会回一帧 EF 告诉你它校验通过了。
    if frame_type == 0xEF and len(payload) >= 2:
        checked_frame = payload[0]
        checked_sum = payload[1]
        return {
            "type": "check",
            "checked_frame": checked_frame,
            "checked_sum": checked_sum,
            "message": f"[校验返回] 功能字 0x{checked_frame:02X}, 校验和 0x{checked_sum:02X}",
            "frame": frame,
        }

    # 解析 F0 帧。√
    # 协议表当前未进一步说明数据结构，这里只保留原始数据区。
    if frame_type == 0xF0:
        return {
            "type": "f0",
            "payload_hex": bytes_to_hex(payload),
            "message": f"[F0] 数据 {bytes_to_hex(payload)}",
            "frame": frame,
        }

    # 解析用户数据帧，对应协议“飞控发 -> USER_DATA(0xF1~0xF4)”。√
    # 协议表仅说明为“自定义”，因此这里保留原始数据区。
    if 0xF1 <= frame_type <= 0xF4:
        return {
            "type": "user_data",
            "user_data_type": frame_type,
            "payload_hex": bytes_to_hex(payload),
            "message": f"[用户数据 0x{frame_type:02X}] {bytes_to_hex(payload)}",
            "frame": frame,
        }

    # 如果功能字不在当前已支持范围内，就按“未知帧”保留原始数据，避免信息直接丢失。
    return {
        "type": "unknown",
        "frame_type": frame_type,
        "payload_hex": bytes_to_hex(payload),
        "message": f"[未识别帧] 类型 0x{frame_type:02X}, 数据 {bytes_to_hex(payload)}",
        "frame": frame,
    }
