from jass import common as cj
from game_object import GameObject
from unit import Unit


class Order:
    """
    指令类，封装单位指令相关的操作。
    """

    @staticmethod
    def issue_immediate_order(unit: Unit, order: str) -> bool:
        """
        向单位发出立即指令。

        :param unit: 目标单位
        :param order: 指令字符串
        :return: 是否成功
        """
        return cj.IssueImmediateOrder(unit.game_ref, order)

    @staticmethod
    def issue_immediate_order_by_id(unit: Unit, order_id: int) -> bool:
        """
        向单位发出立即指令（通过指令 ID）。

        :param unit: 目标单位
        :param order_id: 指令 ID
        :return: 是否成功
        """
        return cj.IssueImmediateOrderById(unit.game_ref, order_id)

    @staticmethod
    def issue_point_order(unit: Unit, order: str, x: float, y: float) -> bool:
        """
        向单位发出点指令。

        :param unit: 目标单位
        :param order: 指令字符串
        :param x: X 坐标
        :param y: Y 坐标
        :return: 是否成功
        """
        return cj.IssuePointOrder(unit.game_ref, order, x, y)

    @staticmethod
    def issue_point_order_by_id(unit: Unit, order_id: int, x: float, y: float) -> bool:
        """
        向单位发出点指令（通过指令 ID）。

        :param unit: 目标单位
        :param order_id: 指令 ID
        :param x: X 坐标
        :param y: Y 坐标
        :return: 是否成功
        """
        return cj.IssuePointOrderById(unit.game_ref, order_id, x, y)

    @staticmethod
    def issue_target_order(unit: Unit, order: str, target: GameObject) -> bool:
        """
        向单位发出目标指令。

        :param unit: 目标单位
        :param order: 指令字符串
        :param target: 目标对象
        :return: 是否成功
        """
        return cj.IssueTargetOrder(unit.game_ref, order, target.game_ref)

    @staticmethod
    def issue_target_order_by_id(unit: Unit, order_id: int, target: GameObject) -> bool:
        """
        向单位发出目标指令（通过指令 ID）。

        :param unit: 目标单位
        :param order_id: 指令 ID
        :param target: 目标对象
        :return: 是否成功
        """
        return cj.IssueTargetOrderById(unit.game_ref, order_id, target.game_ref)

    # 添加其他指令相关的方法，基于您提供的函数
