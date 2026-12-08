from pathlib import Path



def get_root_path() -> Path:
    # 你在哪
    # 你老爸在哪 project_root_path = Path(__file__).resolve().parent
    # 你爷爷在哪 project_root_path = Path(__file__).resolve().parent.parent
    project_root_path = Path(__file__).resolve().parent.parent
    return project_root_path


if __name__ == '__main__':


    # PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent.parent

    # D:\huanghoulin\teacher-rag-20260910 写死?  --
    # 写活
    # project_root = r'D:\huanghoulin\teacher-rag-20260910'
    # Demo
    project_root = get_root_path()
    base = Path(project_root)
    print(base)
    p = base / 'output' / 'hello.txt'
    print(p)
    print(type(p))
