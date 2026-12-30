from PyQt5.QtWidgets import *
from PyQt5.QtCore import *
from PyQt5.QtGui import *
import sys
import threading

sys.path.append("../")

from ui.Ui_serial_assist_widget import Ui_SerialAssistWidget
from drivers.driver_serial import *
from views.serial_setting_dialog import SerialSettingDialog
from common import utils


# 串口助手页面：
# 这个类既是“串口通信界面”，也是整个项目的“通信中转站”。
# 其他页面不会直接操作串口，而是把命令请求发到这里；
# 这里再负责组帧、发送、接收、解析，并把解析后的协议数据广播出去。
class SerialAssistWidget(QWidget):
    recv_text_signal = pyqtSignal(str)
    data_parsed_signal = pyqtSignal(dict)
    command_feedback_signal = pyqtSignal(str)
    connect_state_signal = pyqtSignal(bool)

    # 初始化页面、串口设备对象和匿名协议流解析器。
    def __init__(self, parent=None):
        super().__init__(parent)
        self.ui = Ui_SerialAssistWidget()
        self.ui.setupUi(self)
        self.devices = []
        self.sd: SerialDevice = None
        self.ano_parser = utils.AnoStreamParser()

        self.init_ui()
        self.refresh_devices()

    # 扫描本机串口设备，并刷新到设备下拉框。
    def refresh_devices(self):
        print("扫描设备")
        self.devices = scan_serial_ports()
        print(self.devices)

        self.ui.cb_device.clear()
        for device, description in self.devices:
            text = device if not description else f"{device} - {description}"
            self.ui.cb_device.addItem(text, device)

    # 打开串口设置对话框。
    # 当前主要使用它返回的波特率设置。
    def show_setting_dialog(self):
        dialog = SerialSettingDialog()
        rst = dialog.exec_()
        if rst == QDialog.Accepted:
            self.ui.cb_baud.setCurrentIndex(self.ui.cb_baud.findText(dialog.baudrate))

    # 处理“手动发送”按钮。
    # 这个入口主要用于调试：支持普通文本发送，也支持按 HEX 字节发送。
    def on_send_clicked(self):
        if self.sd is None:
            QMessageBox.warning(self, "警告", "请先连接设备")
            return

        text = self.ui.edit_send.toPlainText()
        if text == "":
            QMessageBox.warning(self, "警告", "请先输入要发送的内容")
            return

        if self.ui.checkBox_3.isChecked():
            data = self._parse_hex_text(text)
            if data is None:
                QMessageBox.warning(self, "警告", "HEX发送格式错误，请输入例如 AA AA 01 0C")
                return
        else:
            if self.ui.checkBox_4.isChecked():
                text += "\r\n"
            data = text.encode("gbk", errors="replace")

        try:
            self.sd.write(data)
        except Exception as e:
            QMessageBox.warning(self, "警告", f"发送失败：{e}")

    # 绑定界面按钮、输入框和信号槽。
    def init_ui(self):
        self.ui.btn_refresh.clicked.connect(self.refresh_devices)
        self.ui.btn_setting.clicked.connect(self.show_setting_dialog)
        self.ui.btn_connect.clicked.connect(self.on_connect_clicked)
        self.ui.btn_send.clicked.connect(self.on_send_clicked)
        self.ui.pushButton_3.clicked.connect(self.ui.edit_recv.clear)
        self.ui.pushButton_4.clicked.connect(self.ui.edit_send.clear)
        self.recv_text_signal.connect(self.ui.edit_recv.append)
        self.connect_state_signal.connect(self.update_connect_ui)

    # 根据当前串口连接状态刷新“连接设备”按钮文字。
    def update_connect_ui(self, connected=None):
        if connected is None:
            connected = self.sd is not None and self.sd.is_open()

        if connected:
            self.ui.btn_connect.setText("断开连接(已连接)")
        else:
            self.ui.btn_connect.setText("连接设备")

    # 往接收区追加一条消息。
    # 如果勾选了时间戳，就在前面加上接收时间。
    def _append_recv_message(self, message: str):
        if self.ui.checkBox_2.isChecked():
            timestamp = QDateTime.currentDateTime().toString("HH:mm:ss.zzz")
            message = f"[{timestamp}] {message}"
        self.recv_text_signal.emit(message)

    # 给其他页面广播“命令发送反馈”消息。
    def _append_feedback_message(self, message: str):
        self.command_feedback_signal.emit(message)

    # 把用户输入的“AA AF 01 02”这种文本转成真正的字节流。
    def _parse_hex_text(self, text: str):
        cleaned = text.replace("\n", " ").replace("\r", " ").strip()
        if not cleaned:
            return b""
        try:
            return bytes(int(item, 16) for item in cleaned.split())
        except ValueError:
            return None

    # 格式化未被协议解析器识别的原始串口数据。
    # 可按 HEX 显示，也可尝试按文本解码显示。
    def _format_raw_data(self, data: bytes) -> str:
        if self.ui.checkBox.isChecked():
            return utils.bytes_to_hex(data)

        msg = utils.decode_data(data)
        msg = msg.replace("\r\n", "\n").replace("\r", "\n").strip()
        return msg if msg else utils.bytes_to_hex(data)

    # 统一发送一帧或多帧协议数据。
    # 这是所有“命令动作”真正落到串口写入前的最后一道公共入口。
    def send_frames(self, frames, action_name):
        if self.sd is None or not self.sd.is_open():
            message = f"{action_name}失败：串口未连接"
            self._append_feedback_message(message)
            QMessageBox.warning(self, "警告", message)
            return False

        try:
            for frame in frames:
                written = self.sd.write(frame)
                if written is None or written <= 0:
                    raise RuntimeError("串口写入失败")
            self._append_feedback_message(f"{action_name}已发送，共 {len(frames)} 帧")
            return True
        except Exception as e:
            message = f"{action_name}失败：{e}"
            self._append_feedback_message(message)
            QMessageBox.warning(self, "警告", message)
            return False

    # 处理其他页面发来的命令请求。
    # 这里相当于“业务动作 -> 协议帧”的分发中心：
    # 不同 action 会被翻译成不同的匿名协议帧，再交给 send_frames() 统一发送。
    def handle_command_request(self, command: dict):
        action = command.get("action")

        if action == "read_pid":
            self.send_frames([utils.build_read_pid_frame()], "读 PID")
            return

        if action == "read_fly_mode":
            self.send_frames([utils.build_read_fly_mode_frame()], "读取飞行模式")
            return

        if action == "read_waypoint_count":
            self.send_frames([utils.build_read_waypoint_count_frame()], "读取航点数量")
            return

        if action == "write_fly_mode":
            frame = utils.build_write_fly_mode_frame(command.get("mode_values", []))
            self.send_frames([frame], "写入飞行模式")
            return

        if action == "write_pid":
            frames = utils.build_pid_write_frames(command.get("pid_values", []))
            if not frames:
                self._append_feedback_message("PID 操作失败：没有可发送的 PID 数据")
                return
            self.send_frames(frames, "写 PID")
            return

        if action == "save_pid":
            self.send_frames(
                [utils.build_save_pid_frame()],
                f"保存 PID 到 FLASH(0x{utils.CUSTOM_CMD_SAVE_PID_TO_FLASH:02X})",
            )
            return

        if action == "calib_gyro":
            self.send_frames([utils.build_gyro_calibration_frame()], "陀螺仪校准")
            return

        if action == "calib_acc":
            self.send_frames([utils.build_acc_calibration_frame()], "加速度校准")
            return

        if action == "calib_mag":
            self.send_frames([utils.build_mag_calibration_frame()], "罗盘校准")
            return

        if action == "calib_baro":
            self.send_frames([utils.build_baro_calibration_frame()], "气压计校准")
            return

        if action == "calib_inertial":
            self.send_frames([utils.build_acc_gyro_calibration_frame()], "惯性校准")
            return

        if action == "reset_pid":
            if self.send_frames(
                [utils.build_reload_pid_from_flash_frame()],
                f"从 FLASH 重载 PID(0x{utils.CUSTOM_CMD_RELOAD_PID_FROM_FLASH:02X})",
            ):
                self._append_feedback_message("已发送 PID 重置命令，将在 150 ms 后自动回读 PID")
                QTimer.singleShot(
                    150,
                    lambda: self.send_frames([utils.build_read_pid_frame()], "读取重置后的 PID"),
                )
            return

        if action == "read_param":
            frame = utils.build_read_parameter_frame(command.get("param_index", 0))
            self.send_frames([frame], "读取参数")
            return

        if action == "write_param":
            frame = utils.build_write_parameter_frame(
                command.get("param_index", 0),
                command.get("param_value", 0),
            )
            self.send_frames([frame], "写入参数")
            return

        if action == "read_version":
            self.send_frames([utils.build_read_version_frame()], "读取版本")
            return

        if action == "restore_default":
            self.send_frames([utils.build_restore_default_frame()], "恢复默认参数")
            return

        if action == "self_check":
            frames = [
                utils.build_read_version_frame(),
                utils.build_read_fly_mode_frame(),
                utils.build_read_pid_frame(),
            ]
            self.send_frames(frames, "基础自检")
            return

        if action == "calib_level_step":
            step = int(command.get("step", 1))
            self.send_frames([utils.build_level_calibration_step_frame(step)], f"6面校准第{step}步")
            return

        if action == "calib_level_exit":
            self.send_frames([utils.build_exit_level_calibration_frame()], "退出6面校准")
            return

        unsupported_actions = {
            "calib_level": "请在 6 面校准菜单里按第 1 到第 6 步依次执行，完成后再发送退出校准",
        }

        if action in unsupported_actions:
            self._append_feedback_message(unsupported_actions[action])
            return

        self._append_feedback_message(f"未知命令：{action}")

    # 串口线程主循环。
    # 负责打开串口、持续收包、喂给匿名协议流解析器，
    # 再把解析结果通过信号发给状态页和设置页。
    def run_serial_assist(self, port, baud_rate):
        self.sd = SerialDevice(port, baud_rate=baud_rate, timeout=0.2)
        self.ano_parser = utils.AnoStreamParser()

        success, message = self.sd.open()
        if not success:
            print("连接失败")
            print(message)
            self.sd = None
            self.connect_state_signal.emit(False)
            return

        print("连接成功, 等待接收数据")
        self.connect_state_signal.emit(True)

        try:
            while True:
                data = self.sd.read_bytes()
                if data:
                    parsed_packets = self.ano_parser.feed(data)
                    if parsed_packets:
                        for packet in parsed_packets:
                            self._append_recv_message(packet["message"])
                            self.data_parsed_signal.emit(packet)
                    else:
                        raw_message = self._format_raw_data(data)
                        if raw_message:
                            self._append_recv_message(raw_message)
                elif self.sd is None or not self.sd.is_open():
                    break
        except Exception as e:
            print(e)
        finally:
            if self.sd is not None:
                self.sd.close()
            self.sd = None
            self.connect_state_signal.emit(False)

    # 处理“连接设备 / 断开连接”按钮。
    # 点击后会根据当前状态选择：断开已有串口，或新建线程去跑 run_serial_assist()。
    def on_connect_clicked(self):
        if self.sd is not None:
            self.sd.close()
            self.sd = None
            self.update_connect_ui(False)
            return

        if not self.devices:
            QMessageBox.warning(self, "警告", "未扫描到串口设备")
            return

        device = self.devices[self.ui.cb_device.currentIndex()]
        print("connect:", device)
        port = device[0]
        baud_rate = int(self.ui.cb_baud.currentText())
        thread = threading.Thread(target=self.run_serial_assist, args=(port, baud_rate), daemon=True)
        thread.start()


if __name__ == "__main__":
    app = QApplication(sys.argv)

    window = SerialAssistWidget()
    window.show()

    sys.exit(app.exec_())
