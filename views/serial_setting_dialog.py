
from PyQt5.QtWidgets import *
from PyQt5.QtCore import *
from PyQt5.QtGui import *
import sys
sys.path.append("../")
from ui.Ui_serial_setting_dialog import Ui_SerialSettingDialog


# 串口参数设置对话框：
# 这个类本身不负责打开串口，只负责收集用户在弹窗里选择的串口参数，
# 然后把结果交回串口助手页面使用。


class SerialSettingDialog(QDialog):

    def __init__(self, parent=None):
        super().__init__(parent)
        self.ui = Ui_SerialSettingDialog()
        self.ui.setupUi(self)

        #self.setFixedSize(self.width(),self.height())
        self.initUi()

        self.baudrate = None
        self.data_bits = None

    # 预留的界面初始化入口。
    # 如果后面想补“默认值、参数联动、输入限制”，通常就在这里扩展。
    def initUi(self):
        pass

    # 点击“确定”时调用。
    # 先执行 QDialog 自己的 accept 流程，再把当前界面上选中的参数保存到成员变量中。
    def accept(self):
        super().accept()
        print("accept")
        #读取当前波特率的设置值
        self.baudrate = self.ui.cb_baud_rate.currentText()
        self.data_bits = self.ui.cb_data.currentText()

    # 点击“取消”时调用。
    # 当前没有额外清理逻辑，只保留一个明确的退出入口。
    def reject(self):
        super().reject()
        print("reject")

if __name__ == '__main__':
    app = QApplication(sys.argv)
    dialog = SerialSettingDialog()
    dialog.show()
    sys.exit(app.exec_())
