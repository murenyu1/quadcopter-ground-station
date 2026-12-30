"""
PyQt5图形界面工具
"""


from PyQt5.QtWidgets import *   #导入 PyQt5 的所有组件，包含 QApplication、QMainWindow、QWidget 等常用组件。
from ui.Ui_main_window import Ui_MainWindow #导入 Qt Designer 生成的界面类。
import sys

from views.serial_assist_widget import SerialAssistWidget   #串口助手
from views.flight_status_widget import FlightStatusWidget   #飞控状态
from views.flight_setting_widget import FlightSettingWidget  #飞控设置


class MainWindow(QMainWindow):  # 定义一个 MainWindow 类，继承自 QMainWindow，这是 PyQt5 中的主窗口类。

    def __init__(self):
        super().__init__()  #调用父类 QMainWindow 的初始化代码
        # 创建对象
        self.ui = Ui_MainWindow()   #创建 Ui_MainWindow 类的实例，并将其赋值给 self.ui
        # 初始化内容
        self.ui.setupUi(self)   #调用 Ui_MainWindow 类的 setupUi 方法，传入 self 作为参数，这将设置主窗口的界面布局和组件。
        #子界面
        self.serial_assist_widget = SerialAssistWidget(self)    #串口助手
        self.flight_status_widget = FlightStatusWidget(self)    #飞控状态
        self.flight_setting_widget = FlightSettingWidget(self)  #飞控设置

        # 初始化ui
        self.init_ui()

    def init_ui(self):
        self.serial_assist_widget.data_parsed_signal.connect(self.flight_status_widget.update_protocol_data)    #将串口助手的 data_parsed_signal 信号连接到飞控状态的 update_protocol_data 槽函数
        self.serial_assist_widget.data_parsed_signal.connect(self.flight_setting_widget.update_protocol_data)   #将串口助手的 data_parsed_signal 信号连接到飞控设置的 update_protocol_data 槽函数
        self.flight_status_widget.command_request_signal.connect(self.serial_assist_widget.handle_command_request)  #将飞控状态的 command_request_signal 信号连接到串口助手的 handle_command_request 槽函数
        self.flight_setting_widget.command_request_signal.connect(self.serial_assist_widget.handle_command_request) #将飞控设置的 command_request_signal 信号连接到串口助手的 handle_command_request 槽函数
        self.serial_assist_widget.command_feedback_signal.connect(self.flight_status_widget.set_wave_message)   #将串口助手的 command_feedback_signal 信号连接到飞控状态的 set_wave_message 槽函数
        self.serial_assist_widget.command_feedback_signal.connect(self.flight_setting_widget.append_log)    #将串口助手的 command_feedback_signal 信号连接到飞控设置的 append_log 槽函数

        self.ui.tabWidget.addTab(self.serial_assist_widget, "串口助手") #将串口助手添加到主窗口的 tabWidget 中，并设置标签为 "串口助手"
        self.ui.tabWidget.addTab(self.flight_status_widget, "飞控状态") #将飞控状态添加到主窗口的 tabWidget 中，并设置标签为 "飞控状态"
        self.ui.tabWidget.addTab(self.flight_setting_widget, "飞控设置")    #将飞控设置添加到主窗口的 tabWidget 中，并设置标签为 "飞控设置"

        self.ui.tabWidget.setCurrentIndex(0)  # 默认打开的页面


def main():
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec_())   #进入应用程序的主事件循环，等待用户操作，直到退出应用程序时返回一个退出状态码。


if __name__ == '__main__':
    main()
