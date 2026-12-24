# __init__.pyi
from jass_type import *


def enable_console(is_enable: bool) -> None:
    """
    启用或禁用控制台。

    :param enable: 布尔值, True 表示启用, False 表示禁用。
    """

def extract_file(src: str, dst: str) -> bool:
    """
    导出地图MPQ内的文件至本地目录。

    :param src: MPQ内文件路径。
    :param dst: 系统的文件路径。
    """

def file_exists(path: str) -> bool:
    """
    检查给定路径在自定义存储中是否存在。
    返回 True 或 False。
    """

def read_file_str(path: str) -> str:
    """
    从自定义存储中读取文本文件内容并返回字符串。
    """

def read_file_bin(path: str) -> bytes:
    """
    从自定义存储中读取二进制文件内容并返回字节串。
    """