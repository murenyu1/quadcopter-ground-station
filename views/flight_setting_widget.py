from PyQt5.QtWidgets import *
from PyQt5.QtCore import *
from PyQt5.QtGui import *
import sys

# 帮助我们直接运行此文件时，可以加载到上级目录的ui包
sys.path.append("../")

from ui.Ui_flight_setting_widget import Ui_FlightSettingWidget
from common import utils


# 飞控设置页面：
# 这个页面主要负责“把用户在界面上的配置动作，整理成结构化命令请求”。
# 它本身不直接发串口，而是通过 command_request_signal 把请求交给串口助手页面。
class FlightSettingWidget(QWidget):
    command_request_signal = pyqtSignal(dict)

    # 初始化页面基础数据，并依次搭建 PID、飞行模式、参数区三块内容。
    def __init__(self, parent=None):
        super().__init__(parent)
        self.ui = Ui_FlightSettingWidget()
        self.ui.setupUi(self)

        self.pid_names = [
            "ROL速度", "PIT速度", "YAW速度", "自稳ROL", "自稳PIT", "自稳YAW",
            "高度速度", "高度保持", "位置速度", "位置保持", "PID11", "PID12",
            "PID13", "PID14", "PID15", "PID16", "PID17", "PID18",
        ]
        self.pid_editors = []
        self.aux_controls = {}
        self.param_desc_map = {}

        self.init_ui()

    # 页面总初始化入口。
    # 这里负责把几个功能区都搭起来，并补上一些初始化提示信息。
    def init_ui(self):
        self.init_pid_table()
        self.init_aux_mode_area()
        self.init_param_area()
        self.init_button_slot()
        self.append_log("飞控设置界面已初始化")
        self.append_log("提示：官方 0x0A 飞行模式协议只覆盖 AUX1 到 AUX3，AUX4 当前作为上位机本地预设保留")

    # 动态创建 PID 参数编辑表。
    # 这里不是写死 18 组控件，而是通过循环批量生成，后面读写 PID 都依赖这些控件对象。
    def init_pid_table(self):
        self.ui.gridLayout_pid_table.setHorizontalSpacing(12)
        self.ui.gridLayout_pid_table.setVerticalSpacing(8)

        for block in range(3):
            column_offset = block * 5
            header_titles = ["序号", "名称", "P", "I", "D"]
            for column, title in enumerate(header_titles):
                label = QLabel(title, self.ui.widget_pid_table)
                label.setAlignment(Qt.AlignCenter)
                label.setStyleSheet("font-size: 18px; font-weight: bold;")
                self.ui.gridLayout_pid_table.addWidget(label, 0, column_offset + column, 1, 1)

        for index, name in enumerate(self.pid_names, start=1):
            row = ((index - 1) % 6) + 1
            block = (index - 1) // 6
            column_offset = block * 5

            lab_index = QLabel(str(index), self.ui.widget_pid_table)
            lab_index.setAlignment(Qt.AlignCenter)
            self.ui.gridLayout_pid_table.addWidget(lab_index, row, column_offset + 0, 1, 1)

            lab_name = QLabel(name, self.ui.widget_pid_table)
            lab_name.setMinimumWidth(96)
            self.ui.gridLayout_pid_table.addWidget(lab_name, row, column_offset + 1, 1, 1)

            sb_p = self.create_pid_spin_box()
            sb_i = self.create_pid_spin_box()
            sb_d = self.create_pid_spin_box()
            self.ui.gridLayout_pid_table.addWidget(sb_p, row, column_offset + 2, 1, 1)
            self.ui.gridLayout_pid_table.addWidget(sb_i, row, column_offset + 3, 1, 1)
            self.ui.gridLayout_pid_table.addWidget(sb_d, row, column_offset + 4, 1, 1)

            self.pid_editors.append({
                "index": index,
                "name": name,
                "p": sb_p,
                "i": sb_i,
                "d": sb_d,
            })

    # 创建一个统一风格的 PID 输入框。
    def create_pid_spin_box(self):
        spin_box = QDoubleSpinBox(self.ui.widget_pid_table)
        spin_box.setDecimals(3)
        spin_box.setRange(-999.999, 999.999)
        spin_box.setSingleStep(0.01)
        spin_box.setAlignment(Qt.AlignCenter)
        return spin_box

    # 初始化 AUX 飞行模式区。
    # 协议 0x0A 只覆盖 AUX1~AUX3，所以 AUX4 目前只作为上位机本地预设保留。
    def init_aux_mode_area(self):
        mode_options = utils.FLY_MODE_ITEMS
        for row in range(4):
            aux_name = f"AUX{row + 1}"
            protocol_supported = row < 3

            label = QLabel(aux_name, self.ui.widget_aux_mode)
            label.setStyleSheet("font-size: 18px; font-weight: bold;")
            self.ui.gridLayout_aux_mode.addWidget(label, row * 2, 0, 1, 1)

            slider = QSlider(Qt.Horizontal, self.ui.widget_aux_mode)
            slider.setRange(0, 100)
            slider.setValue(50)
            slider.setEnabled(False)
            self.ui.gridLayout_aux_mode.addWidget(slider, row * 2, 1, 1, 3)

            cb_mode_1 = QComboBox(self.ui.widget_aux_mode)
            cb_mode_2 = QComboBox(self.ui.widget_aux_mode)
            cb_mode_3 = QComboBox(self.ui.widget_aux_mode)
            for combo in (cb_mode_1, cb_mode_2, cb_mode_3):
                for text, value in mode_options:
                    combo.addItem(text, value)

            tooltip = "官方协议 0x0A 只支持 AUX1~AUX3 的飞行模式映射"
            if not protocol_supported:
                label.setText(f"{aux_name} 本地")
                label.setToolTip("AUX4 当前仅在上位机本地保存，等待后续协议扩展")
                slider.setToolTip("AUX4 当前仅在上位机本地保存，等待后续协议扩展")
                for combo in (cb_mode_1, cb_mode_2, cb_mode_3):
                    combo.setToolTip("AUX4 当前仅在上位机本地保存，写入飞控时不会下发")
                    combo.setStyleSheet("color: rgb(180, 110, 0);")
            else:
                label.setToolTip(tooltip)
                for combo in (cb_mode_1, cb_mode_2, cb_mode_3):
                    combo.setToolTip(tooltip)

            self.ui.gridLayout_aux_mode.addWidget(cb_mode_1, row * 2 + 1, 1, 1, 1)
            self.ui.gridLayout_aux_mode.addWidget(cb_mode_2, row * 2 + 1, 2, 1, 1)
            self.ui.gridLayout_aux_mode.addWidget(cb_mode_3, row * 2 + 1, 3, 1, 1)

            self.aux_controls[aux_name] = {
                "slider": slider,
                "modes": [cb_mode_1, cb_mode_2, cb_mode_3],
                "supported": protocol_supported,
            }

    # 初始化参数区。
    # 这里的 param_desc_map 本质上是“参数名称 -> 协议编号/缩放比例/说明”的映射表。
    def init_param_area(self):
        self.param_desc_map = {
            "起飞高度": {
                "index": 0x30,
                "value": 0.0,
                "scale": 100.0,
                "desc": "协议序号：0x30。单位：厘米。若飞控起飞时使用定高模式，此参数不为 0 时会自动上升到对应高度。",
            },
            "返航高度": {
                "index": 0x31,
                "value": 150.0,
                "scale": 1.0,
                "desc": "协议序号：0x31。单位：厘米。返航动作开始时，飞行器先上升到该高度。",
            },
            "失控保护时间": {
                "index": 0x32,
                "value": 2.0,
                "scale": 1.0,
                "desc": "协议序号：0x32。单位：秒。超过该时间未收到遥控数据则触发保护逻辑。",
            },
        }

        self.ui.cb_param_name.clear()
        self.ui.cb_param_name.addItems(list(self.param_desc_map.keys()))
        self.ui.cb_param_name.currentTextChanged.connect(self.on_param_name_changed)
        self.on_param_name_changed(self.ui.cb_param_name.currentText())

    # 绑定所有按钮的点击事件。
    # 大部分按钮最终都会发出一个带 action 的命令字典。
    def init_button_slot(self):
        self.ui.btn_read_pid.clicked.connect(self.on_read_pid_clicked)
        self.ui.btn_write_pid.clicked.connect(self.on_write_pid_clicked)
        self.ui.btn_reset_pid.clicked.connect(self.on_reset_pid_clicked)
        self.ui.btn_clear_pid.clicked.connect(self.on_clear_pid_clicked)
        self.ui.btn_save_pid.clicked.connect(self.on_save_pid_clicked)
        self.ui.btn_clear_pid.setToolTip("仅清空上位机界面中的 PID 参数，不向飞控发送命令")
        self.ui.btn_reset_pid.setToolTip("发送自定义重置命令，让飞控从 FLASH 读取已保存 PID 到运行变量")
        self.ui.btn_save_pid.setToolTip("发送自定义保存命令，让飞控将当前 PID 变量写入 FLASH")
        self.ui.btn_read_fly_mode.clicked.connect(self.on_read_fly_mode_clicked)
        self.ui.btn_write_fly_mode.clicked.connect(self.on_write_fly_mode_clicked)

        self.ui.btn_calib_gyro.clicked.connect(lambda: self.send_simple_command("calib_gyro", "发送陀螺仪校准请求"))
        self.ui.btn_calib_acc.clicked.connect(lambda: self.send_simple_command("calib_acc", "发送加速度校准请求"))
        self.ui.btn_calib_mag.clicked.connect(lambda: self.send_simple_command("calib_mag", "发送罗盘校准请求"))
        self.ui.btn_calib_level.clicked.connect(self.show_level_calibration_menu)
        self.ui.btn_calib_baro.clicked.connect(lambda: self.send_simple_command("calib_baro", "发送气压计校准请求"))
        self.ui.btn_calib_inertial.clicked.connect(lambda: self.send_simple_command("calib_inertial", "发送惯性校准请求"))

        self.ui.btn_read_param.clicked.connect(self.on_read_param_clicked)
        self.ui.btn_write_param.clicked.connect(self.on_write_param_clicked)

    # 往设置页日志框追加一条文本。
    def append_log(self, text):
        self.ui.edit_log.append(text)

    # 当参数名称切换时，同步刷新参数编号、默认值和说明文字。
    def on_param_name_changed(self, text):
        if text not in self.param_desc_map:
            return

        data = self.param_desc_map[text]
        self.ui.sb_param_index.setValue(data["index"])
        self.ui.sb_param_value.setValue(data["value"])
        self.ui.edit_param_desc.setPlainText(data["desc"])

    # 从界面读取当前 18 组 PID 输入框的值，整理成列表。
    def get_pid_values(self):
        values = []
        for item in self.pid_editors:
            values.append({
                "index": item["index"],
                "name": item["name"],
                "p": item["p"].value(),
                "i": item["i"].value(),
                "d": item["d"].value(),
            })
        return values

    # 通过参数编号反查参数的元信息。
    def get_param_meta_by_index(self, param_index):
        for name, data in self.param_desc_map.items():
            if data["index"] == param_index:
                return name, data
        return None, None

    # 把界面显示值转换成协议发送值。
    # 例如界面按米显示、协议按厘米发送时，这里就会做缩放。
    def get_param_protocol_value(self, param_index, display_value):
        _, data = self.get_param_meta_by_index(param_index)
        scale = data.get("scale", 1.0) if data else 1.0
        return round(float(display_value) * scale)

    # 把协议原始值转换成界面显示值。
    def get_param_display_value(self, param_index, raw_value):
        _, data = self.get_param_meta_by_index(param_index)
        scale = data.get("scale", 1.0) if data else 1.0
        if scale == 0:
            return float(raw_value)
        return float(raw_value) / scale

    # 把协议返回的 PID 数据回填到界面。
    def set_pid_values(self, values):
        index_map = {item["index"]: item for item in self.pid_editors}
        for value in values:
            pid_index = value.get("index")
            if pid_index not in index_map:
                continue
            target = index_map[pid_index]
            target["p"].setValue(value.get("p", 0.0))
            target["i"].setValue(value.get("i", 0.0))
            target["d"].setValue(value.get("d", 0.0))

    # 清空界面上的 PID 输入框。
    # 这里只清界面，不会改飞控内部变量。
    def clear_pid_values(self):
        for item in self.pid_editors:
            item["p"].setValue(0.0)
            item["i"].setValue(0.0)
            item["d"].setValue(0.0)

    # 读取 AUX1~AUX3 当前选择的飞行模式值，按协议 0x0A 需要的顺序返回。
    def get_fly_mode_values(self):
        values = []
        for aux_index in range(1, 4):
            controls = self.aux_controls.get(f"AUX{aux_index}")
            if not controls:
                continue
            for combo in controls["modes"]:
                values.append(combo.currentData() if combo.currentData() is not None else 0)
        return values

    # 把飞控回传的飞行模式配置回填到界面。
    def set_fly_mode_values(self, mode_values):
        values = list(mode_values[:9])
        while len(values) < 9:
            values.append(0)

        for aux_index in range(1, 4):
            controls = self.aux_controls.get(f"AUX{aux_index}")
            if not controls:
                continue
            base = (aux_index - 1) * 3
            for offset, combo in enumerate(controls["modes"]):
                value = values[base + offset]
                combo_index = combo.findData(value)
                combo.setCurrentIndex(combo_index if combo_index >= 0 else 0)

    # 读取某个 AUX 当前三个挡位显示的模式名称。
    def get_aux_mode_names(self, aux_name):
        controls = self.aux_controls.get(aux_name)
        if not controls:
            return []
        return [combo.currentText() for combo in controls["modes"]]

    # 弹出 6 面校准菜单。
    # 因为 6 面校准是分步骤协议，所以这里用菜单来选择“第几步 / 退出”。
    def show_level_calibration_menu(self):
        menu = QMenu(self)

        for step in range(1, 7):
            action = menu.addAction(f"第{step}步")
            action.triggered.connect(lambda checked=False, step=step: self.send_level_calibration_step(step))

        menu.addSeparator()
        exit_action = menu.addAction("退出校准")
        exit_action.triggered.connect(self.send_level_calibration_exit)
        menu.exec_(self.ui.btn_calib_level.mapToGlobal(QPoint(0, self.ui.btn_calib_level.height())))

    # 发送 6 面校准的某一步。
    def send_level_calibration_step(self, step):
        self.command_request_signal.emit({
            "action": "calib_level_step",
            "step": step,
        })
        self.append_log(f"发送 6 面校准第 {step} 步请求")

    # 发送退出 6 面校准命令。
    def send_level_calibration_exit(self):
        self.command_request_signal.emit({"action": "calib_level_exit"})
        self.append_log("发送退出 6 面校准请求")

    # 发送一个不带复杂参数的简单命令。
    # 例如各类校准命令都可以复用这个公共入口。
    def send_simple_command(self, action, message):
        self.command_request_signal.emit({"action": action})
        self.append_log(message)

    # 读 PID：让串口助手发送“读取 PID 请求帧”。
    def on_read_pid_clicked(self):
        self.command_request_signal.emit({"action": "read_pid"})
        self.append_log("发送读 PID 请求")

    # 写 PID：先从界面收集 PID 值，再发给串口助手组装成多帧协议。
    def on_write_pid_clicked(self):
        self.command_request_signal.emit({
            "action": "write_pid",
            "pid_values": self.get_pid_values(),
        })
        self.append_log("发送写 PID 请求")

    # 从飞控侧已保存的 FLASH 参数重新加载 PID。
    def on_reset_pid_clicked(self):
        self.command_request_signal.emit({"action": "reset_pid"})
        self.append_log(
            f"发送重置 PID 请求：命令字 0x{utils.CUSTOM_CMD_RELOAD_PID_FROM_FLASH:02X}，"
            "要求飞控从 FLASH 重载已保存 PID 到运行变量"
        )

    # 仅清空界面上的 PID 编辑框。
    def on_clear_pid_clicked(self):
        self.clear_pid_values()
        self.append_log("界面 PID 参数已清零，此操作不影响飞控中的 PID 变量")

    # 请求飞控把当前 PID 保存到 FLASH。
    def on_save_pid_clicked(self):
        self.command_request_signal.emit({"action": "save_pid"})
        self.append_log(
            f"发送保存 PID 请求：命令字 0x{utils.CUSTOM_CMD_SAVE_PID_TO_FLASH:02X}，"
            "要求飞控将当前 PID 变量保存到 FLASH"
        )

    # 读取飞行模式配置。
    def on_read_fly_mode_clicked(self):
        self.command_request_signal.emit({"action": "read_fly_mode"})
        self.append_log("发送读取飞行模式请求")
        self.append_log("说明：AUX4 为上位机本地预设，不参与官方协议回读")

    # 写入飞行模式配置。
    def on_write_fly_mode_clicked(self):
        self.command_request_signal.emit({
            "action": "write_fly_mode",
            "mode_values": self.get_fly_mode_values(),
        })
        self.append_log("发送写入飞行模式请求")
        aux4_modes = " / ".join(self.get_aux_mode_names("AUX4"))
        self.append_log(f"AUX4 本地预设保留为：{aux4_modes}，当前不会下发到飞控")

    # 读取单个参数。
    def on_read_param_clicked(self):
        payload = {
            "action": "read_param",
            "param_name": self.ui.cb_param_name.currentText(),
            "param_index": self.ui.sb_param_index.value(),
        }
        self.command_request_signal.emit(payload)
        self.append_log(
            f"发送读取参数请求：{payload['param_name']} (序号 0x{payload['param_index']:02X} / {payload['param_index']})"
        )

    # 写入单个参数。
    def on_write_param_clicked(self):
        param_index = self.ui.sb_param_index.value()
        param_value = self.get_param_protocol_value(param_index, self.ui.sb_param_value.value())
        payload = {
            "action": "write_param",
            "param_name": self.ui.cb_param_name.currentText(),
            "param_index": param_index,
            "param_value": param_value,
        }
        self.command_request_signal.emit(payload)
        self.append_log(
            f"发送写参数请求：{payload['param_name']} "
            f"(序号 0x{payload['param_index']:02X} / {payload['param_index']}), 协议值 {payload['param_value']}"
        )

    # 接收串口助手解析后的协议数据，并按类型回填到页面。
    # 这个函数是设置页“收协议数据 -> 刷新界面”的主入口。
    def update_protocol_data(self, data):
        data_type = data.get("type")

        if data_type == "pid":
            group = data.get("group", 0)
            pid_values = data.get("pid_values", [])
            base_index = (group - 1) * 3 + 1
            result = []
            for offset, value in enumerate(pid_values):
                result.append({
                    "index": base_index + offset,
                    "p": value.get("kp", 0.0),
                    "i": value.get("ki", 0.0),
                    "d": value.get("kd", 0.0),
                })

            self.set_pid_values(result)
            self.append_log(f"已更新第 {group} 组 PID 到界面")
            return

        if data_type == "parameter":
            param_index = data.get("parameter_index", 0)
            raw_value = data.get("parameter_value_raw", 0)
            display_value = self.get_param_display_value(param_index, raw_value)
            param_name, _ = self.get_param_meta_by_index(param_index)
            if param_name:
                self.ui.cb_param_name.setCurrentText(param_name)
            self.ui.sb_param_index.setValue(param_index)
            self.ui.sb_param_value.setValue(display_value)
            self.append_log(f"已读取参数：序号 0x{param_index:02X} / {param_index}，原始值 {raw_value}")
            return

        if data_type == "fly_mode":
            mode_values = data.get("mode_values", [
                data.get("aux1_low_model", 0),
                data.get("aux1_mid_model", 0),
                data.get("aux1_high_model", 0),
                data.get("aux2_low_model", 0),
                data.get("aux2_mid_model", 0),
                data.get("aux2_high_model", 0),
                data.get("aux3_low_model", 0),
                data.get("aux3_mid_model", 0),
                data.get("aux3_high_model", 0),
            ])
            self.set_fly_mode_values(mode_values)
            self.append_log(data.get("message", "已更新飞行模式配置到界面"))
            self.append_log("AUX4 本地预设保持不变")
            return

        if data_type in ("msg", "check", "version"):
            self.append_log(data.get("message", ""))


if __name__ == '__main__':
    app = QApplication(sys.argv)

    window = FlightSettingWidget()
    window.show()

    sys.exit(app.exec_())
