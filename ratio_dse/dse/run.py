"""命令行简写，与 run_operator_dse.py 使用同一个评估入口。"""
if __package__:
    from .run_operator_dse import main
else:
    from run_operator_dse import main

if __name__ == '__main__':
    main()
