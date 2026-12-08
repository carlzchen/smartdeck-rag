from pathlib import Path



def get_root_path() -> Path:

    return Path(__file__).resolve().parent.parent

if __name__ == '__main__':
    # 当前文件所在目录
    base = get_root_path()

    # 假设脚本在项目根目录下，直接拼 output
    p = base / 'output' / 'helloworld.txt'

    print(p)
    print(type(p))

