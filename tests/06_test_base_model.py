# 错误示范
from pydantic import BaseModel


class A(BaseModel):
    lst:list = []

a1 = A()
a2 = A()
a1.lst.append(1)

print(a2.lst)  # 输出 [1] ！！！ 被污染了