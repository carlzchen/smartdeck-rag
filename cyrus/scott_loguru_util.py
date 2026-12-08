
from scott.path_util import get_root_path
from scott.scott_logger import logger

# 1、拿到项目的根路径  @node_log


# 2、自己模仿写1个记录日志的方法 @scott_node_log   模仿  复制粘贴改

from functools import wraps
import time
def  scott_node_log(node_name):
    print('enter  scott_node_log ...')
    def deco(func):
        @wraps(func)
        def wrapper(state, *args, **kwargs):
            logger.info(f"进入[{node_name}] 节点...")
            try:
                # 这1行代码是真正执行 具体方法的逻辑 而且
                # *args     用来接收所有的位置参数
                # **kwargs  用来接收所有的关键字参数
                result = func(state, *args, **kwargs)


                logger.info(f"执行[{node_name}] 节点成功...")
                return result
            except Exception:
                logger.exception(f"执行[{node_name}] 节点失败...")
                # 抛异常
                raise
        return wrapper
    return deco

    root_path = get_root_path()
    print(node_name)

    pass


# 3、再写1个做权限控制的方法  @permission_control 超越  复制粘贴改


# 4、写1个限流的方法  @rate_limiting             超越  复制粘贴改


def  scott_node_log2(node_name):
    print(node_name)
    pass

if __name__ == '__main__':
    scott_node_log2("node_entry")