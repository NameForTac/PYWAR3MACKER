from jass import common as cj


class Camera:
    """
    相机类，封装相机相关的操作。
    """

    @staticmethod
    def set_position(x: float, y: float):
        """
        设置相机位置。

        :param x: X 坐标
        :param y: Y 坐标
        """
        cj.SetCameraPosition(x, y)

    @staticmethod
    def pan_to(x: float, y: float, duration: float = 0.0):
        """
        平移相机到指定位置。

        :param x: X 坐标
        :param y: Y 坐标
        :param duration: 平移时间（秒）
        """
        if duration > 0.0:
            cj.PanCameraToTimed(x, y, duration)
        else:
            cj.PanCameraTo(x, y)

    @staticmethod
    def set_field(field, value: float, duration: float):
        """
        设置相机属性。

        :param field: 相机属性字段
        :param value: 属性值
        :param duration: 过渡时间
        """
        cj.SetCameraField(field, value, duration)

    @staticmethod
    def stop():
        """
        停止相机移动。
        """
        cj.StopCamera()

    @staticmethod
    def reset(duration: float):
        """
        重置相机到游戏默认状态。

        :param duration: 过渡时间
        """
        cj.ResetToGameCamera(duration)

    # 添加其他相机相关的方法，基于您提供的函数
