from PyQt5.QtWidgets import *
from PyQt5.QtCore import *
from PyQt5.QtGui import *
import math
import sys

# 帮助我们直接运行此文件时，可以加载到上级目录的ui包
sys.path.append("../")

from ui.Ui_flight_status_widget import Ui_FlightStatusWidget
from common import utils

MODEL_YAW_OFFSET = 0.0

# 3D 姿态显示控件：
# 用来把飞控 STATUS 帧里的 roll / pitch / yaw 画成立体无人机模型。

class AttitudeDisplayWidget(QWidget):

    def __init__(self, parent=None):
        super().__init__(parent)
        self.roll = 0.0
        self.pitch = 0.0
        self.yaw = 0.0
        self.front_points_inward = True
        self.default_view_yaw = 0.0
        self.default_view_pitch = -10.0
        self.default_zoom = 1.0
        self.view_yaw = self.default_view_yaw
        self.view_pitch = self.default_view_pitch
        self.zoom = self.default_zoom
        self.last_mouse_pos = QPoint()
        self.setMinimumSize(520, 300)
        self.setMouseTracking(True)

    # 更新姿态角，并触发重绘。
    def set_attitude(self, roll, pitch, yaw):
        self.roll = float(roll)
        self.pitch = float(pitch)
        self.yaw = float(yaw)
        self.update()

    # 恢复默认观察视角。
    def reset_view_state(self):
        self.view_yaw = self.default_view_yaw
        self.view_pitch = self.default_view_pitch
        self.zoom = self.default_zoom
        self.update()

    # 切换机头朝向的显示方向。
    def toggle_front_back_direction(self):
        self.front_points_inward = not self.front_points_inward
        self.update()

    # 返回当前机头朝向对应的按钮文字。
    def get_front_back_button_text(self):
        if self.front_points_inward:
            return "机头朝向：屏幕里"
        return "机头朝向：屏幕外"

    # 记录鼠标按下位置，供拖拽旋转视角使用。
    def mousePressEvent(self, event):
        self.last_mouse_pos = event.pos()
        super().mousePressEvent(event)

    # 鼠标拖拽时改变 3D 观察视角。
    def mouseMoveEvent(self, event):
        if event.buttons() & (Qt.LeftButton | Qt.RightButton):
            delta = event.pos() - self.last_mouse_pos
            self.view_yaw += delta.x() * 0.45
            self.view_pitch -= delta.y() * 0.28
            self.view_pitch = max(-50.0, min(55.0, self.view_pitch))
            self.last_mouse_pos = event.pos()
            self.update()
        super().mouseMoveEvent(event)

    # 鼠标滚轮缩放 3D 视图。
    def wheelEvent(self, event):
        delta = event.angleDelta().y()
        if delta:
            self.zoom *= 1.0 + delta / 2400.0
            self.zoom = max(0.65, min(1.8, self.zoom))
            self.update()
        super().wheelEvent(event)

    # 基础几何工具：点绕 X 轴旋转。
    def _rotate_x(self, point, angle_deg):
        x, y, z = point
        rad = math.radians(angle_deg)
        cos_a = math.cos(rad)
        sin_a = math.sin(rad)
        return (x, y * cos_a - z * sin_a, y * sin_a + z * cos_a)

    # 基础几何工具：点绕 Y 轴旋转。
    def _rotate_y(self, point, angle_deg):
        x, y, z = point
        rad = math.radians(angle_deg)
        cos_a = math.cos(rad)
        sin_a = math.sin(rad)
        return (x * cos_a + z * sin_a, y, -x * sin_a + z * cos_a)

    # 基础几何工具：点绕 Z 轴旋转。
    def _rotate_z(self, point, angle_deg):
        x, y, z = point
        rad = math.radians(angle_deg)
        cos_a = math.cos(rad)
        sin_a = math.sin(rad)
        return (x * cos_a - y * sin_a, x * sin_a + y * cos_a, z)

    # 把模型局部坐标里的点，按照当前姿态角转换成真实朝向。
    # 这里是 3D 模型与飞控姿态定义对齐的关键函数。
    def _transform_model_point(self, point):
        # 当前模型位于 X-Z 平面，Y 轴为竖直方向：
        # - roll 绕机体前后轴（这里对应 Z 轴）
        # - pitch 绕机体左右轴（这里对应 X 轴）
        # - yaw 绕竖直轴（这里对应 Y 轴）
        # STATUS 帧中的 roll / pitch / yaw 已经是飞控输出的姿态角，
        # 这里要让 3D 模型的正负方向与状态页/罗盘保持一致：
        # - 正 roll：机体右倾，屏幕上右侧机臂应下沉
        # - 正 pitch：机头上仰，屏幕上机头应抬起
        # - 正 yaw：航向顺时针增加，机头应向屏幕右侧偏转
        # 只校准 3D 模型机头方向，不影响罗盘和其他航向显示。
        model_yaw = self.yaw + MODEL_YAW_OFFSET
        point = self._rotate_z(point, -self.roll)
        point = self._rotate_x(point, -self.pitch)
        point = self._rotate_y(point, model_yaw)
        return point

    # 把模型点继续变换到当前相机视角下。
    def _camera_transform(self, point):
        point = self._rotate_y(point, self.view_yaw)
        point = self._rotate_x(point, self.view_pitch)
        return point

    # 把 3D 点投影到 2D 屏幕平面。
    def _project_point(self, point, center, scale, camera_distance):
        x, y, z = point
        depth = z + camera_distance
        if depth < 20:
            depth = 20
        factor = camera_distance / depth
        screen_x = center.x() + x * factor * scale
        screen_y = center.y() - y * factor * scale
        return QPointF(screen_x, screen_y), depth

    # 根据深度给颜色做简单明暗变化，增强立体感。
    def _color_with_depth(self, color, depth):
        shade = max(0.58, min(1.08, 1.2 - depth / 900.0))
        return QColor(
            min(255, max(0, int(color.red() * shade))),
            min(255, max(0, int(color.green() * shade))),
            min(255, max(0, int(color.blue() * shade))),
            255,
        )

    # 绘制 3D 背景网格和参考框。
    def _draw_grid_box(self, painter, center, scale, camera_distance):
        painter.save()
        grid_color = QColor(214, 220, 228)
        axis_color = QColor(162, 172, 186)
        extent = 220
        step = 20
        height = 200

        def draw_line(p1, p2, pen):
            cam_p1 = self._camera_transform(p1)
            cam_p2 = self._camera_transform(p2)
            point1, _ = self._project_point(cam_p1, center, scale, camera_distance)
            point2, _ = self._project_point(cam_p2, center, scale, camera_distance)
            painter.setPen(pen)
            painter.drawLine(point1, point2)

        thin_pen = QPen(grid_color, 1)
        axis_pen = QPen(axis_color, 1.5)

        for value in range(-extent, extent + step, step):
            pen = axis_pen if value == 0 else thin_pen
            draw_line((value, 0, -extent), (value, 0, extent), pen)
            draw_line((-extent, 0, value), (extent, 0, value), pen)

            draw_line((-extent, value, -extent), (extent, value, -extent), thin_pen)
            draw_line((value, -height, -extent), (value, height, -extent), thin_pen)

            draw_line((-extent, value, extent), (extent, value, extent), thin_pen)
            draw_line((value, -height, extent), (value, height, extent), thin_pen)

            draw_line((-extent, value, -extent), (-extent, value, extent), thin_pen)
            draw_line((-extent, -height, value), (-extent, height, value), thin_pen)

        corner_pen = QPen(QColor(175, 182, 194), 1.6)
        corners = [
            ((-extent, 0, -extent), (extent, 0, -extent)),
            ((extent, 0, -extent), (extent, 0, extent)),
            ((extent, 0, extent), (-extent, 0, extent)),
            ((-extent, 0, extent), (-extent, 0, -extent)),
            ((-extent, -height, -extent), (-extent, height, -extent)),
            ((-extent, -height, extent), (-extent, height, extent)),
            ((extent, -height, -extent), (extent, height, -extent)),
            ((extent, -height, extent), (extent, height, extent)),
        ]
        for start, end in corners:
            draw_line(start, end, corner_pen)

        painter.restore()

    # 生成无人机模型各个面的多边形数据。
    # 后面的 paintEvent 会按深度排序，再逐面绘制。
    def _collect_drone_polygons(self, center, scale, camera_distance):
        polygons = []
        model_offset = (0.0, 64.0, 0.0)

        def add_polygon(points, fill_color, edge_color, pen_width=1.0):
            transformed = []
            for point in points:
                tx, ty, tz = self._transform_model_point(point)
                tx += model_offset[0]
                ty += model_offset[1]
                tz += model_offset[2]
                transformed.append(self._camera_transform((tx, ty, tz)))
            if max(point[2] for point in transformed) < -camera_distance + 5:
                return
            screen_points = [self._project_point(point, center, scale, camera_distance)[0] for point in transformed]
            avg_depth = sum(point[2] for point in transformed) / len(transformed)
            polygons.append({
                "points": screen_points,
                "fill": self._color_with_depth(fill_color, avg_depth),
                "edge": self._color_with_depth(edge_color, avg_depth),
                "pen_width": pen_width,
                "depth": avg_depth,
            })

        def transform_local(point, rotate_x=0.0, rotate_y=0.0, rotate_z=0.0, translate=(0.0, 0.0, 0.0)):
            point = self._rotate_x(point, rotate_x)
            point = self._rotate_y(point, rotate_y)
            point = self._rotate_z(point, rotate_z)
            return (
                point[0] + translate[0],
                point[1] + translate[1],
                point[2] + translate[2],
            )

        def add_box(center_point, size_xyz, color, rotate_x=0.0, rotate_y=0.0, rotate_z=0.0, edge_color=None):
            half_x = size_xyz[0] / 2.0
            half_y = size_xyz[1] / 2.0
            half_z = size_xyz[2] / 2.0
            vertices = [
                (-half_x, -half_y, -half_z),
                (half_x, -half_y, -half_z),
                (half_x, half_y, -half_z),
                (-half_x, half_y, -half_z),
                (-half_x, -half_y, half_z),
                (half_x, -half_y, half_z),
                (half_x, half_y, half_z),
                (-half_x, half_y, half_z),
            ]
            vertices = [
                transform_local(
                    vertex,
                    rotate_x=rotate_x,
                    rotate_y=rotate_y,
                    rotate_z=rotate_z,
                    translate=center_point,
                )
                for vertex in vertices
            ]

            edge = edge_color if edge_color else color.darker(220)
            top_color = color.lighter(108)
            side_color_1 = color.darker(118)
            side_color_2 = color.darker(140)
            bottom_color = color.darker(168)

            faces = [
                ((3, 2, 6, 7), top_color),
                ((0, 1, 2, 3), side_color_1),
                ((1, 5, 6, 2), side_color_2),
                ((5, 4, 7, 6), side_color_1),
                ((4, 0, 3, 7), side_color_2),
                ((0, 4, 5, 1), bottom_color),
            ]
            for index_group, face_color in faces:
                add_polygon([vertices[index] for index in index_group], face_color, edge, 0.9)

        def add_blade(center_point, size_xyz, color, rotate_y=0.0):
            add_box(
                center_point=center_point,
                size_xyz=size_xyz,
                color=color,
                rotate_y=rotate_y,
                edge_color=QColor(56, 56, 60),
            )

        add_box((0, 10, 0), (156, 10, 14), QColor(72, 72, 78), rotate_y=45)
        add_box((0, 10, 0), (156, 10, 14), QColor(84, 84, 90), rotate_y=-45)

        motor_positions = [
            (78, 12, 78),
            (-78, 12, 78),
            (78, 12, -78),
            (-78, 12, -78),
        ]
        for motor_x, motor_y, motor_z in motor_positions:
            add_box((motor_x, motor_y, motor_z), (18, 14, 18), QColor(182, 186, 192), edge_color=QColor(92, 96, 102))

        front_prop_color = QColor(255, 145, 0)
        rear_prop_color = QColor(160, 0, 255)
        if self.front_points_inward:
            blade_specs = [
                ((78, 24, 78), front_prop_color),
                ((-78, 24, 78), front_prop_color),
                ((78, 24, -78), rear_prop_color),
                ((-78, 24, -78), rear_prop_color),
            ]
        else:
            blade_specs = [
                ((78, 24, -78), front_prop_color),
                ((-78, 24, -78), front_prop_color),
                ((78, 24, 78), rear_prop_color),
                ((-78, 24, 78), rear_prop_color),
            ]
        for center_point, color in blade_specs:
            add_blade(center_point, (54, 2.6, 6), color, rotate_y=0.0)
            add_blade(center_point, (54, 2.6, 6), color, rotate_y=90.0)

        return polygons

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        gradient = QLinearGradient(0, 0, 0, self.height())
        gradient.setColorAt(0.0, QColor(252, 253, 255))
        gradient.setColorAt(1.0, QColor(237, 241, 246))
        painter.fillRect(self.rect(), gradient)

        frame_rect = self.rect().adjusted(10, 10, -10, -10)
        painter.setPen(QPen(QColor(205, 212, 222), 1))
        painter.setBrush(QColor(255, 255, 255))
        painter.drawRoundedRect(frame_rect, 10, 10)

        center = QPointF(self.width() * 0.5, self.height() * 0.58)
        scale = min(self.width(), self.height()) * 0.0046 * self.zoom
        camera_distance = 640.0

        self._draw_grid_box(painter, center, scale, camera_distance)

        polygons = self._collect_drone_polygons(center, scale, camera_distance)
        # 先画远处面，再画近处面，避免近处物体被后面的面错误覆盖
        polygons.sort(key=lambda item: item["depth"], reverse=True)
        for polygon in polygons:
            qpolygon = QPolygonF(polygon["points"])
            painter.setPen(QPen(polygon["edge"], polygon["pen_width"]))
            painter.setBrush(polygon["fill"])
            painter.drawPolygon(qpolygon)

        info_font = painter.font()
        info_font.setPointSize(10)
        info_font.setBold(False)
        painter.setFont(info_font)
        painter.setPen(QColor(86, 96, 110))
        painter.drawText(
            QRectF(18, self.height() - 58, self.width() - 36, 20),
            Qt.AlignLeft | Qt.AlignVCenter,
            "鼠标拖拽旋转视角，滚轮缩放",
        )
        painter.drawText(
            QRectF(0, self.height() - 34, self.width(), 24),
            Qt.AlignCenter,
            f"ROL {self.roll:.1f}°    PIT {self.pitch:.1f}°    YAW {self.yaw:.1f}°",
        )


# 罗盘 / 姿态仪显示控件：
# 用来显示航向角、横滚角、俯仰角的综合效果。
class CompassDisplayWidget(QWidget):

    # 初始化姿态角、观察视角和缩放状态。
    # 初始化罗盘显示使用的姿态角。
    def __init__(self, parent=None):
        super().__init__(parent)
        self.roll = 0.0
        self.pitch = 0.0
        self.yaw = 0.0
        self.setMinimumSize(300, 300)

    # 更新姿态数据并触发重绘。
    def set_pose(self, roll, pitch, yaw):
        self.roll = float(roll)
        self.pitch = float(pitch)
        self.yaw = float(yaw)
        self.update()

    # 3D 模型主绘制入口。
    # 罗盘 / 姿态仪的主绘制入口。
    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.fillRect(self.rect(), QColor(248, 250, 252))

        margin = 18
        size = min(self.width(), self.height()) - margin * 2
        center = QPointF(self.width() / 2, self.height() / 2)
        radius = size / 2.0
        outer_rect = QRectF(center.x() - radius, center.y() - radius, size, size)
        inner_radius = radius * 0.72
        inner_rect = QRectF(center.x() - inner_radius, center.y() - inner_radius, inner_radius * 2, inner_radius * 2)

        painter.setPen(QPen(QColor(220, 225, 230), 1))
        painter.setBrush(QColor(255, 255, 255))
        painter.drawEllipse(outer_rect)

        ring_width = radius - inner_radius
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(22, 110, 214))
        painter.drawPie(outer_rect, 0, 180 * 16)
        painter.setBrush(QColor(88, 176, 26))
        painter.drawPie(outer_rect, 180 * 16, 180 * 16)

        clip_path = QPainterPath()
        clip_path.addEllipse(inner_rect)
        painter.save()
        painter.setClipPath(clip_path)
        painter.translate(center)
        painter.rotate(-self.roll)

        pitch_offset = max(-45.0, min(45.0, self.pitch)) * (inner_radius / 18.0)
        painter.fillRect(
            QRectF(-inner_radius * 1.6, -inner_radius * 1.6 + pitch_offset, inner_radius * 3.2, inner_radius * 1.6),
            QColor(168, 118, 242),
        )
        painter.fillRect(
            QRectF(-inner_radius * 1.6, pitch_offset, inner_radius * 3.2, inner_radius * 1.6),
            QColor(86, 176, 28),
        )

        painter.setPen(QPen(QColor(66, 255, 255), 2.2))
        painter.drawLine(QPointF(-inner_radius * 0.45, pitch_offset), QPointF(inner_radius * 0.45, pitch_offset))

        painter.setPen(QPen(QColor(255, 255, 255), 2))
        painter.drawLine(QPointF(0, -inner_radius * 0.9), QPointF(0, inner_radius * 0.9))

        painter.setPen(QPen(QColor(255, 255, 255), 1.5))
        for mark in range(-15, 16, 5):
            y = pitch_offset - (mark * inner_radius / 18.0)
            tick_half = inner_radius * (0.10 if mark % 10 else 0.16)
            painter.drawLine(QPointF(-tick_half, y), QPointF(tick_half, y))
            if mark != 0:
                painter.drawText(QRectF(10, y - 10, 30, 20), Qt.AlignLeft | Qt.AlignVCenter, f"{mark}")

        painter.restore()

        painter.setPen(QPen(QColor(255, 255, 255), 2))
        painter.setBrush(Qt.NoBrush)
        painter.drawEllipse(inner_rect)

        painter.save()
        painter.translate(center)
        for degree in range(0, 360, 5):
            painter.save()
            painter.rotate(degree - self.yaw)
            if degree % 45 == 0:
                painter.setPen(QPen(QColor(255, 255, 255), 3))
                line_len = ring_width * 0.70
            elif degree % 15 == 0:
                painter.setPen(QPen(QColor(220, 232, 250), 1.5))
                line_len = ring_width * 0.46
            else:
                painter.setPen(QPen(QColor(210, 225, 245), 1))
                line_len = ring_width * 0.22
            painter.drawLine(QPointF(0, -radius + 8), QPointF(0, -radius + 8 + line_len))
            painter.restore()

        painter.setPen(QPen(QColor(255, 255, 255), 1))
        font = painter.font()
        font.setPointSize(13)
        font.setBold(True)
        painter.setFont(font)
        directions = {
            "N": 0,
            "NE": 45,
            "E": 90,
            "SE": 135,
            "S": 180,
            "SW": 225,
            "W": 270,
            "NW": 315,
        }
        for text, degree in directions.items():
            painter.save()
            painter.rotate(degree - self.yaw)
            painter.drawText(QRectF(-26, -radius + 22, 52, 24), Qt.AlignCenter, text)
            painter.restore()
        painter.restore()

        arrow_path = QPainterPath()
        arrow_path.moveTo(center.x(), center.y() - radius + 12)
        arrow_path.lineTo(center.x() - 10, center.y() - radius + 38)
        arrow_path.lineTo(center.x() + 10, center.y() - radius + 38)
        arrow_path.closeSubpath()
        painter.fillPath(arrow_path, QColor(255, 145, 0))

        painter.setPen(QPen(QColor(48, 52, 60), 2))
        painter.setBrush(QColor(255, 255, 255))
        painter.drawEllipse(center, 7, 7)

        painter.setPen(QPen(QColor(66, 255, 255), 3))
        wing_y = center.y() + inner_radius * 0.02
        painter.drawLine(
            QPointF(center.x() - inner_radius * 0.34, wing_y),
            QPointF(center.x() - inner_radius * 0.08, wing_y),
        )
        painter.drawLine(
            QPointF(center.x() + inner_radius * 0.08, wing_y),
            QPointF(center.x() + inner_radius * 0.34, wing_y),
        )

        def draw_value_box(rect, title, value, value_color):
            painter.setPen(QPen(QColor(255, 255, 255), 1))
            painter.setBrush(QColor(250, 250, 250, 235))
            painter.drawRoundedRect(rect, 6, 6)
            painter.setPen(QColor(48, 52, 60))
            title_font = QFont(painter.font())
            title_font.setPointSize(10)
            title_font.setBold(True)
            painter.setFont(title_font)
            painter.drawText(QRectF(rect.left(), rect.top() + 4, rect.width(), 18), Qt.AlignCenter, title)
            painter.setBrush(QColor(90, 90, 90))
            painter.setPen(Qt.NoPen)
            value_rect = QRectF(rect.left() + 8, rect.top() + 24, rect.width() - 16, 22)
            painter.drawRoundedRect(value_rect, 3, 3)
            value_font = QFont(painter.font())
            value_font.setPointSize(11)
            value_font.setBold(True)
            painter.setFont(value_font)
            painter.setPen(value_color)
            painter.drawText(value_rect, Qt.AlignCenter, f"{value:.2f}")

        box_w = radius * 0.26
        box_h = radius * 0.22
        draw_value_box(QRectF(center.x() - radius * 1.03, center.y() - 18, box_w, box_h), "YAW", self.yaw, QColor(255, 190, 0))
        draw_value_box(QRectF(center.x() + radius * 0.77, center.y() - 44, box_w, box_h), "PIT", self.pitch, QColor(0, 222, 222))
        draw_value_box(QRectF(center.x() + radius * 0.77, center.y() + 8, box_w, box_h), "ROL", self.roll, QColor(120, 190, 0))

        painter.setPen(QPen(QColor(40, 40, 40), 1))
        text_rect = QRectF(0, self.height() - 28, self.width(), 20)
        painter.drawText(text_rect, Qt.AlignCenter, f"航向角 {self.yaw:.1f}°")


# 状态波形控件：
# 用来持续显示 roll / pitch / yaw / altitude 的历史变化曲线。
class StatusWaveWidget(QWidget):

    # 初始化波形通道配置、采样缓存和显示参数。
    def __init__(self, parent=None):
        super().__init__(parent)
        self.max_samples = 160
        self.channels = [
            {"key": "roll", "label": "ROL", "color": QColor(0, 210, 110), "range": (-90.0, 90.0), "dynamic": False},
            {"key": "pitch", "label": "PIT", "color": QColor(235, 90, 70), "range": (-90.0, 90.0), "dynamic": False},
            {"key": "yaw", "label": "YAW", "color": QColor(120, 190, 0), "range": (-180.0, 180.0), "dynamic": False},
            {"key": "altitude", "label": "ALT", "color": QColor(255, 145, 0), "range": (0.0, 100.0), "dynamic": True},
        ]
        self.history = {channel["key"]: [] for channel in self.channels}
        self.latest_values = {channel["key"]: 0.0 for channel in self.channels}
        self.setMinimumHeight(240)

    # 清空所有通道的历史采样。
    def reset_history(self):
        for key in self.history:
            self.history[key].clear()
            self.latest_values[key] = 0.0
        self.update()

    # 追加一组新的状态采样点。
    def append_sample(self, **values):
        for channel in self.channels:
            key = channel["key"]
            value = float(values.get(key, self.latest_values[key]))
            self.latest_values[key] = value
            history = self.history[key]
            history.append(value)
            if len(history) > self.max_samples:
                del history[0]
        self.update()

    # 根据历史数据动态计算当前通道的纵轴范围。
    def _get_value_range(self, channel):
        if not channel["dynamic"]:
            return channel["range"]

        history = self.history[channel["key"]]
        if not history:
            return channel["range"]

        min_value = min(min(history), 0.0)
        max_value = max(max(history), 0.0)
        if abs(max_value - min_value) < 1.0:
            max_value += 0.5
            min_value -= 0.5
        return min_value, max_value

    # 把某个数值映射到波形区域里的 y 坐标。
    def _value_to_y(self, value, min_value, max_value, top, height):
        usable_height = max(8.0, height - 14.0)
        if max_value <= min_value:
            return top + height / 2.0
        ratio = (value - min_value) / (max_value - min_value)
        ratio = max(0.0, min(1.0, ratio))
        return top + 7.0 + (1.0 - ratio) * usable_height

    # 波形控件主绘制入口。
    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.fillRect(self.rect(), QColor(250, 252, 255))

        panel_rect = self.rect().adjusted(6, 6, -6, -6)
        painter.setPen(QPen(QColor(218, 224, 232), 1))
        painter.setBrush(QColor(255, 255, 255))
        painter.drawRoundedRect(panel_rect, 8, 8)

        plot_rect = panel_rect.adjusted(38, 10, -10, -10)
        channel_count = len(self.channels)
        if channel_count <= 0 or plot_rect.height() <= 0:
            return

        lane_height = plot_rect.height() / channel_count

        painter.setPen(QPen(QColor(230, 235, 242), 1))
        for grid_index in range(1, 6):
            x = plot_rect.left() + plot_rect.width() * grid_index / 6.0
            painter.drawLine(QPointF(x, plot_rect.top()), QPointF(x, plot_rect.bottom()))

        for channel_index, channel in enumerate(self.channels):
            lane_top = plot_rect.top() + lane_height * channel_index
            lane_bottom = lane_top + lane_height
            min_value, max_value = self._get_value_range(channel)

            painter.setPen(QPen(QColor(232, 236, 242), 1))
            painter.drawLine(QPointF(plot_rect.left(), lane_bottom), QPointF(plot_rect.right(), lane_bottom))

            if min_value < 0.0 < max_value:
                zero_y = self._value_to_y(0.0, min_value, max_value, lane_top, lane_height)
                painter.setPen(QPen(QColor(220, 226, 234), 1, Qt.DashLine))
                painter.drawLine(QPointF(plot_rect.left(), zero_y), QPointF(plot_rect.right(), zero_y))

            painter.setPen(channel["color"])
            label_rect = QRectF(panel_rect.left() + 6, lane_top, 28, 18)
            painter.drawText(label_rect, Qt.AlignLeft | Qt.AlignVCenter, channel["label"])

            painter.setPen(QColor(92, 100, 112))
            value_rect = QRectF(plot_rect.right() - 78, lane_top, 76, 18)
            painter.drawText(value_rect, Qt.AlignRight | Qt.AlignVCenter, f"{self.latest_values[channel['key']]:.1f}")

            history = self.history[channel["key"]]
            if len(history) < 2:
                continue

            step_x = plot_rect.width() / max(1, self.max_samples - 1)
            path = QPainterPath()
            for sample_index, value in enumerate(history):
                x = plot_rect.left() + sample_index * step_x
                y = self._value_to_y(value, min_value, max_value, lane_top, lane_height)
                if sample_index == 0:
                    path.moveTo(x, y)
                else:
                    path.lineTo(x, y)

            painter.setPen(QPen(channel["color"], 2))
            painter.drawPath(path)


# 飞控状态页面：
# 负责把串口助手解析出的协议数据，分别显示成：
# 3D 姿态、罗盘、状态波形、接收机通道、传感器数值和 GPS 信息。
class FlightStatusWidget(QWidget):
    command_request_signal = pyqtSignal(dict)

    # 初始化状态页和各类缓存数据。
    def __init__(self, parent=None):
        super().__init__(parent)
        self.ui = Ui_FlightStatusWidget()
        self.ui.setupUi(self)

        self.status_data = {}
        self.receiver_data = {}
        self.sensor_data = {}
        self.gps_data = {}

        self.init_ui()

    # 页面总初始化入口。
    # 这里会搭建自定义显示控件，并准备默认显示数据。
    def init_ui(self):
        self.init_custom_display()
        self.init_label_style()
        self.init_receiver_bars()
        self.status_data = {
            "flight_mode": "未知",
            "lock_state": "锁定",
            "gps_state": "未知",
            "altitude": 0.0,
            "h_speed": 0.0,
            "v_speed": 0.0,
            "roll": 0.0,
            "pitch": 0.0,
            "yaw": 0.0,
        }
        self.receiver_data = {
            "thr": 0,
            "yaw": 0,
            "roll": 0,
            "pitch": 0,
            "aux1": 0,
            "aux2": 0,
            "aux3": 0,
            "aux4": 0,
            "aux5": 0,
            "aux6": 0,
        }
        self.sensor_data = {
            "acc_x": 0,
            "acc_y": 0,
            "acc_z": 0,
            "gyr_x": 0,
            "gyr_y": 0,
            "gyr_z": 0,
            "mag_x": 0,
            "mag_y": 0,
            "mag_z": 0,
            "baro": 0,
            "ultra": 0,
            "speed_rol": 0,
            "speed_pit": 0,
            "speed_z": 0,
            "voltage": 0.0,
            "current": 0.0,
        }
        self.gps_data = {
            "longitude": 0.0,
            "latitude": 0.0,
            "position_state": "未知",
            "satellite_count": 0,
            "home_yaw": 0.0,
        }

        self.refresh_view()
        self.wave_widget.reset_history()
        self.wave_widget.append_sample(
            roll=self.status_data["roll"],
            pitch=self.status_data["pitch"],
            yaw=self.status_data["yaw"],
            altitude=self.status_data["altitude"],
        )
        self.set_wave_message("状态波形已启动，当前显示 ROL / PIT / YAW / ALT")

    # 创建并嵌入 3D、罗盘、波形这几个自定义控件。
    def init_custom_display(self):
        self.attitude_widget = AttitudeDisplayWidget(self)
        self.compass_widget = CompassDisplayWidget(self)
        self.wave_widget = StatusWaveWidget(self)
        self.btn_self_check = QPushButton("一键自检", self.ui.group_wave)
        self.btn_self_check.setMinimumHeight(28)
        self.btn_self_check.clicked.connect(self.on_self_check_clicked)
        self.btn_read_version = QPushButton("读取版本", self.ui.group_wave)
        self.btn_read_version.setMinimumHeight(28)
        self.btn_read_version.clicked.connect(self.on_read_version_clicked)
        self.btn_clear_wave = QPushButton("清空波形", self.ui.group_wave)
        self.btn_clear_wave.setMinimumHeight(28)
        self.btn_clear_wave.clicked.connect(self.on_clear_wave_clicked)
        self.lab_version_info = QLabel("版本信息：未读取", self.ui.group_wave)
        self.lab_version_info.setWordWrap(True)
        self.lab_version_info.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.lab_version_info.setStyleSheet("color: rgb(55, 75, 105); padding: 2px 6px;")
        self.wave_info_label = QLabel(self.ui.group_wave)
        self.wave_info_label.setWordWrap(True)
        self.wave_info_label.setMinimumHeight(36)
        self.wave_info_label.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.wave_info_label.setStyleSheet("color: rgb(90, 100, 112); padding: 2px 6px;")
        self.btn_reset_3d = QPushButton("恢复默认状态", self.ui.group_3d)
        self.btn_reset_3d.setMinimumHeight(30)
        self.btn_reset_3d.clicked.connect(self.on_reset_3d_clicked)
        self.btn_flip_3d = QPushButton(self.attitude_widget.get_front_back_button_text(), self.ui.group_3d)
        self.btn_flip_3d.setMinimumHeight(30)
        self.btn_flip_3d.clicked.connect(self.on_flip_3d_clicked)

        self.ui.verticalLayout_3d.replaceWidget(self.ui.lab_3d_placeholder, self.attitude_widget)
        self.ui.lab_3d_placeholder.hide()
        self.ui.lab_3d_placeholder.deleteLater()
        self.ui.verticalLayout_3d.addWidget(self.btn_reset_3d, 0, Qt.AlignRight)
        self.ui.verticalLayout_3d.addWidget(self.btn_flip_3d, 0, Qt.AlignRight)

        self.ui.group_compass.setTitle("罗盘显示")
        self.ui.verticalLayout_compass.replaceWidget(self.ui.lab_compass_placeholder, self.compass_widget)
        self.ui.lab_compass_placeholder.hide()
        self.ui.lab_compass_placeholder.deleteLater()

        self.ui.verticalLayout_wave.replaceWidget(self.ui.edit_wave_log, self.wave_widget)
        self.ui.edit_wave_log.hide()
        self.ui.edit_wave_log.deleteLater()
        toolbar_layout = QHBoxLayout()
        toolbar_layout.setContentsMargins(0, 0, 0, 0)
        toolbar_layout.addWidget(self.btn_self_check, 0)
        toolbar_layout.addWidget(self.btn_read_version, 0)
        toolbar_layout.addWidget(self.btn_clear_wave, 0)
        toolbar_layout.addWidget(self.lab_version_info, 1)
        self.ui.verticalLayout_wave.insertLayout(0, toolbar_layout)
        self.ui.verticalLayout_wave.addWidget(self.wave_info_label)

    # 初始化状态值标签的颜色和字体风格。
    def init_label_style(self):
        value_labels = [
            self.ui.lab_flight_mode_value,
            self.ui.lab_lock_state_value,
            self.ui.lab_gps_state_value,
            self.ui.lab_altitude_value,
            self.ui.lab_h_speed_value,
            self.ui.lab_v_speed_value,
            self.ui.lab_roll_value,
            self.ui.lab_pitch_value,
            self.ui.lab_yaw_value,
        ]

        for label in value_labels:
            label.setAlignment(Qt.AlignCenter)
            label.setStyleSheet("font-size: 22px; font-weight: bold;")

        self.ui.lab_flight_mode_value.setStyleSheet("font-size: 22px; font-weight: bold; color: rgb(255, 90, 90);")
        self.ui.lab_lock_state_value.setStyleSheet("font-size: 22px; font-weight: bold; color: rgb(0, 210, 230);")
        self.ui.lab_gps_state_value.setStyleSheet("font-size: 22px; font-weight: bold; color: rgb(170, 110, 255);")
        self.ui.lab_altitude_value.setStyleSheet("font-size: 22px; font-weight: bold; color: rgb(255, 145, 0);")
        self.ui.lab_h_speed_value.setStyleSheet("font-size: 22px; font-weight: bold; color: rgb(120, 145, 220);")
        self.ui.lab_v_speed_value.setStyleSheet("font-size: 22px; font-weight: bold; color: rgb(170, 0, 170);")
        self.ui.lab_roll_value.setStyleSheet("font-size: 22px; font-weight: bold; color: rgb(0, 210, 110);")
        self.ui.lab_pitch_value.setStyleSheet("font-size: 22px; font-weight: bold; color: rgb(235, 90, 70);")
        self.ui.lab_yaw_value.setStyleSheet("font-size: 22px; font-weight: bold; color: rgb(120, 190, 0);")

    # 初始化接收机通道进度条。
    def init_receiver_bars(self):
        bars = [
            self.ui.bar_thr,
            self.ui.bar_yaw,
            self.ui.bar_roll,
            self.ui.bar_pitch,
            self.ui.bar_aux1,
            self.ui.bar_aux2,
            self.ui.bar_aux3,
            self.ui.bar_aux4,
            self.ui.bar_aux5,
            self.ui.bar_aux6,
        ]

        for bar in bars:
            bar.setRange(0, 2000)
            bar.setValue(0)
            bar.setTextVisible(False)

    # 更新波形区底部的提示文字。
    def set_wave_message(self, text):
        self.wave_info_label.setText(text)

    # 显示飞控版本信息。
    def set_version_info(self, hardware_type=0, hardware_ver=0, software_ver=0, protocol_ver=0, bootloader_ver=0):
        self.lab_version_info.setText(
            f"版本信息：硬件类型 {hardware_type}，硬件 {hardware_ver:.2f}，软件 {software_ver:.2f}，"
            f"协议 {protocol_ver:.2f}，Boot {bootloader_ver:.2f}"
        )

    # 请求读取飞控版本。
    def on_read_version_clicked(self):
        self.command_request_signal.emit({"action": "read_version"})
        self.set_wave_message("已发送读取版本请求")

    # 触发基础自检：版本 / 飞行模式 / PID。
    def on_self_check_clicked(self):
        self.command_request_signal.emit({"action": "self_check"})
        self.set_wave_message("已发送基础自检请求：版本 / 飞行模式 / PID")

    # 清空波形历史，并重新从当前状态开始记录。
    def on_clear_wave_clicked(self):
        self.wave_widget.reset_history()
        self.wave_widget.append_sample(
            roll=self.status_data["roll"],
            pitch=self.status_data["pitch"],
            yaw=self.status_data["yaw"],
            altitude=self.status_data["altitude"],
        )
        self.set_wave_message("状态波形已清空并重新开始记录")

    # 切换 3D 模型机头朝向显示方式。
    def on_flip_3d_clicked(self):
        self.attitude_widget.toggle_front_back_direction()
        self.btn_flip_3d.setText(self.attitude_widget.get_front_back_button_text())
        self.set_wave_message(f"3D 机头方向已切换：{self.attitude_widget.get_front_back_button_text()}")

    # 恢复 3D 默认观察状态，并重置当前姿态显示。
    def on_reset_3d_clicked(self):
        self.attitude_widget.reset_view_state()
        self.status_data["roll"] = 0.0
        self.status_data["pitch"] = 0.0
        self.status_data["yaw"] = 0.0
        self.set_status_data(**self.status_data)
        self.set_wave_message("已恢复默认视角，并将当前姿态显示重置为 0")

    # 用当前缓存的数据整体刷新一次界面。
    def refresh_view(self):
        self.set_status_data(**self.status_data)
        self.set_receiver_data(**self.receiver_data)
        self.set_sensor_data(**self.sensor_data)
        self.set_gps_data(**self.gps_data)

    # 刷新顶部状态区，同时驱动 3D 模型和罗盘。
    def set_status_data(self, flight_mode="未知", lock_state="锁定", gps_state="NO", altitude=0.0, h_speed=0.0, v_speed=0.0, roll=0.0, pitch=0.0, yaw=0.0):
        self.ui.lab_flight_mode_value.setText(str(flight_mode))
        self.ui.lab_lock_state_value.setText(str(lock_state))
        self.ui.lab_gps_state_value.setText(str(gps_state))
        self.ui.lab_altitude_value.setText(f"{altitude:.1f}")
        self.ui.lab_h_speed_value.setText(f"{h_speed:.1f}")
        self.ui.lab_v_speed_value.setText(f"{v_speed:.1f}")
        self.ui.lab_roll_value.setText(f"{roll:.1f}")
        self.ui.lab_pitch_value.setText(f"{pitch:.1f}")
        self.ui.lab_yaw_value.setText(f"{yaw:.1f}")
        self.attitude_widget.set_attitude(roll, pitch, yaw)
        self.compass_widget.set_pose(roll, pitch, yaw)

    # 刷新接收机通道显示。
    def set_receiver_data(self, thr=0, yaw=0, roll=0, pitch=0, aux1=0, aux2=0, aux3=0, aux4=0, aux5=0, aux6=0):
        mapping = [
            (self.ui.bar_thr, self.ui.lab_thr_value, thr),
            (self.ui.bar_yaw, self.ui.lab_yaw_rc_value, yaw),
            (self.ui.bar_roll, self.ui.lab_roll_rc_value, roll),
            (self.ui.bar_pitch, self.ui.lab_pitch_rc_value, pitch),
            (self.ui.bar_aux1, self.ui.lab_aux1_value, aux1),
            (self.ui.bar_aux2, self.ui.lab_aux2_value, aux2),
            (self.ui.bar_aux3, self.ui.lab_aux3_value, aux3),
            (self.ui.bar_aux4, self.ui.lab_aux4_value, aux4),
            (self.ui.bar_aux5, self.ui.lab_aux5_value, aux5),
            (self.ui.bar_aux6, self.ui.lab_aux6_value, aux6),
        ]

        for bar, label, value in mapping:
            value = int(value)
            bar.setValue(value)
            label.setText(str(value))

    # 刷新传感器数据显示区。
    def set_sensor_data(self, acc_x=0, acc_y=0, acc_z=0, gyr_x=0, gyr_y=0, gyr_z=0, mag_x=0, mag_y=0, mag_z=0, baro=0, ultra=0, speed_rol=0, speed_pit=0, speed_z=0, voltage=0.0, current=0.0):
        self.ui.lab_acc_x_value.setText(str(acc_x))
        self.ui.lab_acc_y_value.setText(str(acc_y))
        self.ui.lab_acc_z_value.setText(str(acc_z))
        self.ui.lab_gyr_x_value.setText(str(gyr_x))
        self.ui.lab_gyr_y_value.setText(str(gyr_y))
        self.ui.lab_gyr_z_value.setText(str(gyr_z))
        self.ui.lab_mag_x_value.setText(str(mag_x))
        self.ui.lab_mag_y_value.setText(str(mag_y))
        self.ui.lab_mag_z_value.setText(str(mag_z))
        self.ui.lab_baro_value.setText(str(baro))
        self.ui.lab_ultra_value.setText(str(ultra))
        self.ui.lab_speed_x_value.setText(str(speed_rol))
        self.ui.lab_speed_y_value.setText(str(speed_pit))
        self.ui.lab_speed_z_value.setText(str(speed_z))
        self.ui.lab_voltage_value.setText(f"{voltage:.2f}")
        self.ui.lab_current_value.setText(f"{current:.2f}")

    # 刷新 GPS 信息区。
    def set_gps_data(self, longitude=0.0, latitude=0.0, position_state="未知", satellite_count=0, home_yaw=0.0):
        self.ui.lab_longitude_value.setText(f"{longitude:.12f}")
        self.ui.lab_latitude_value.setText(f"{latitude:.12f}")
        self.ui.lab_position_state_value.setText(str(position_state))
        self.ui.lab_satellite_value.setText(str(satellite_count))
        self.ui.lab_home_yaw_value.setText(f"{home_yaw:.2f}")

    # 状态页接收协议数据后的统一入口。
    # 不同 type 会被分发到不同显示区域：
    # status -> 3D/罗盘/状态值
    # rcdata -> 接收机
    # sensor/power/sensor2/speed -> 传感器
    # gps -> GPS 信息
    # version/msg/check -> 提示文字
    def update_protocol_data(self, data: dict):
        data_type = data.get("type")

        if data_type == "status":
            self.status_data["roll"] = data.get("roll", self.status_data["roll"])
            self.status_data["pitch"] = data.get("pitch", self.status_data["pitch"])
            self.status_data["yaw"] = data.get("yaw", self.status_data["yaw"])
            self.status_data["altitude"] = data.get("altitude", self.status_data["altitude"])
            self.status_data["flight_mode"] = data.get(
                "fly_mode_name",
                utils.get_fly_mode_name(data.get("fly_mode", 0)),
            )
            self.status_data["lock_state"] = data.get("armed_text", self.status_data["lock_state"])
            self.set_status_data(**self.status_data)
            self.wave_widget.append_sample(
                roll=self.status_data["roll"],
                pitch=self.status_data["pitch"],
                yaw=self.status_data["yaw"],
                altitude=self.status_data["altitude"],
            )
            return

        if data_type == "rcdata":
            for key in self.receiver_data:
                if key in data:
                    self.receiver_data[key] = data[key]
            self.set_receiver_data(**self.receiver_data)
            return

        if data_type == "sensor":
            for key in ("acc_x", "acc_y", "acc_z", "gyr_x", "gyr_y", "gyr_z", "mag_x", "mag_y", "mag_z"):
                if key in data:
                    self.sensor_data[key] = data[key]
            self.set_sensor_data(**self.sensor_data)
            return

        if data_type == "power":
            self.sensor_data["voltage"] = data.get("voltage", self.sensor_data["voltage"])
            self.sensor_data["current"] = data.get("current", self.sensor_data["current"])
            self.set_sensor_data(**self.sensor_data)
            return

        if data_type == "speed":
            self.sensor_data["speed_rol"] = data.get("speed_rol", self.sensor_data["speed_rol"])
            self.sensor_data["speed_pit"] = data.get("speed_pit", self.sensor_data["speed_pit"])
            self.sensor_data["speed_z"] = data.get("speed_z", self.sensor_data["speed_z"])
            self.set_sensor_data(**self.sensor_data)
            # 顶部状态区显示“水平速度 / 垂直速度”，这里按 X/Y 合速度与 Z 速度同步刷新。
            self.status_data["h_speed"] = math.hypot(self.sensor_data["speed_rol"], self.sensor_data["speed_pit"])
            self.status_data["v_speed"] = float(self.sensor_data["speed_z"])
            self.set_status_data(**self.status_data)
            return

        if data_type == "sensor2":
            self.sensor_data["baro"] = data.get("baro", self.sensor_data["baro"])
            self.sensor_data["ultra"] = data.get("ultra", self.sensor_data["ultra"])
            self.set_sensor_data(**self.sensor_data)
            return

        if data_type == "gps":
            position_state_name = data.get("position_state_name", self.gps_data["position_state"])
            self.gps_data["longitude"] = data.get("longitude", self.gps_data["longitude"])
            self.gps_data["latitude"] = data.get("latitude", self.gps_data["latitude"])
            self.gps_data["position_state"] = position_state_name
            self.gps_data["satellite_count"] = data.get("satellite_count", self.gps_data["satellite_count"])
            self.gps_data["home_yaw"] = data.get("home_yaw", self.gps_data["home_yaw"])
            self.status_data["gps_state"] = position_state_name
            self.set_gps_data(**self.gps_data)
            self.set_status_data(**self.status_data)
            return

        if data_type == "version":
            self.set_version_info(
                hardware_type=data.get("hardware_type", 0),
                hardware_ver=data.get("hardware_ver", 0),
                software_ver=data.get("software_ver", 0),
                protocol_ver=data.get("protocol_ver", 0),
                bootloader_ver=data.get("bootloader_ver", 0),
            )
            self.set_wave_message(data.get("message", ""))
            return

        if data_type in ("msg", "check", "invalid"):
            self.set_wave_message(data.get("message", ""))


if __name__ == '__main__':
    app = QApplication(sys.argv)

    window = FlightStatusWidget()
    window.show()

    sys.exit(app.exec_())
