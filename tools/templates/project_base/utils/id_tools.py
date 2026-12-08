def ID2I(arg: str):
    """int to ascii"""
    result = 0
    for index, char in enumerate(arg[::-1]):
        result += pow(256, index) * ord(char)
    return result

def I2ID(arg: int, x=256):
    """ascii to int"""
    # arg为待转换的十进制数, x为进制
    tmp_list = []
    while True:
        s = arg // x   # 商
        y = arg % x    # 余数
        tmp_list.append(y)
        if s == 0:
            break
        arg = s
    tmp_list.reverse()  # 翻转列表
    return "".join([chr(int(i)) for i in tmp_list])